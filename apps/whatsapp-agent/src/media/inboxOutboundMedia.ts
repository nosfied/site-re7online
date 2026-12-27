import { detectImageMimeType, validateWebSessionMedia } from "./webSessionMedia.js";
import type { WebSessionMediaKind } from "./webSessionMedia.js";

const OFFICE = {
  "application/msword": { extension: "doc", entry: "WordDocument" },
  "application/vnd.ms-excel": { extension: "xls", entry: "Workbook" },
  "application/vnd.ms-powerpoint": { extension: "ppt", entry: "PowerPoint Document" },
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": { extension: "docx", entry: "word/document.xml" },
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": { extension: "xlsx", entry: "xl/workbook.xml" },
  "application/vnd.openxmlformats-officedocument.presentationml.presentation": { extension: "pptx", entry: "ppt/presentation.xml" },
} as const;

const MIME_ALIASES: Readonly<Record<string, string>> = {
  "image/jpg": "image/jpeg",
  "image/pjpeg": "image/jpeg",
  "image/x-png": "image/png",
  "audio/x-wav": "audio/wav",
  "audio/mp3": "audio/mpeg",
  "audio/x-m4a": "audio/mp4",
  "application/x-pdf": "application/pdf",
  "application/csv": "text/csv",
  "text/x-csv": "text/csv",
};
const META_IMAGES = new Set(["image/jpeg", "image/png", "image/webp"]);
const META_VIDEOS = new Set(["video/mp4", "video/3gpp"]);
const PDF_SIGNATURE = Buffer.from("%PDF-");
const OLE_SIGNATURE = Buffer.from("d0cf11e0a1b11ae1", "hex");

type MediaError = "unsupported_media_type" | "media_mime_mismatch" | "media_invalid_content" | "file_too_large";

function readOfficeZipNames(content: Buffer) {
  if (content.length < 22 || content.readUInt32LE(0) !== 0x04034b50) return null;
  // End record may carry a ZIP comment. Walk the bounded trailer and use the
  // central directory only; there is no decompression or archive extraction.
  for (let end = content.length - 22; end >= Math.max(0, content.length - 65_557); end--) {
    if (content.readUInt32LE(end) !== 0x06054b50 || end + 22 + content.readUInt16LE(end + 20) !== content.length) continue;
    const count = content.readUInt16LE(end + 10);
    let offset = content.readUInt32LE(end + 16);
    if (content.readUInt32LE(end + 4) !== 0 || count !== content.readUInt16LE(end + 8)
      || count > 10_000 || offset + content.readUInt32LE(end + 12) !== end) return null;
    const names = new Set<string>();
    for (let index = 0; index < count; index++) {
      if (offset + 46 > end || content.readUInt32LE(offset) !== 0x02014b50) return null;
      const nameLength = content.readUInt16LE(offset + 28);
      const next = offset + 46 + nameLength + content.readUInt16LE(offset + 30) + content.readUInt16LE(offset + 32);
      if (!nameLength || next > end || (content.readUInt16LE(offset + 8) & 1)) return null;
      const name = content.toString("utf8", offset + 46, offset + 46 + nameLength);
      if (name.startsWith("/") || name.includes("\\") || name.split("/").includes("..") || /(^|\/)vbaProject\.bin$/i.test(name)) return null;
      const local = content.readUInt32LE(offset + 42);
      if (local + 30 > end || content.readUInt32LE(local) !== 0x04034b50) return null;
      const dataStart = local + 30 + content.readUInt16LE(local + 26) + content.readUInt16LE(local + 28);
      if (dataStart + content.readUInt32LE(offset + 20) > end ||
        content.toString("utf8", local + 30, local + 30 + content.readUInt16LE(local + 26)) !== name) return null;
      names.add(name);
      offset = next;
    }
    return offset === end ? names : null;
  }
  return null;
}

function isSafeText(content: Buffer, declaredType?: "text/plain" | "text/csv") {
  const bom = content.length >= 2 ? content.readUInt16BE(0) : 0;
  const encoding = bom === 0xfffe ? "utf-16le" : bom === 0xfeff ? "utf-16be" : "utf-8";
  let value: string;
  try {
    value = new TextDecoder(encoding, { fatal: true }).decode(content);
  } catch {
    if (encoding !== "utf-8" || !declaredType) return false;
    value = new TextDecoder("windows-1252").decode(content);
    // With no Unicode signature, CSV needs both an explicit type and evidence
    // of a delimited export. A generic unnamed binary cannot qualify.
    if (declaredType === "text/csv" && !/^[^\r\n]*[,;\t][^\r\n]*(?:\r?\n|\r)/.test(value)) return false;
  }
  for (const character of value) {
    const code = character.charCodeAt(0);
    if ((code < 32 && code !== 9 && code !== 10 && code !== 13) || (code >= 127 && code <= 159)) return false;
  }
  return !/^\s*<(?:!doctype|html|script|svg|\?xml)\b/i.test(value);
}

export function qualifyInboxOutboundMedia(params: {
  provider: "meta" | "web_session";
  mimeType: string;
  fileName: string | null;
  content: Buffer;
}): { mimeType: string } | { error: MediaError } {
  const { provider, fileName, content } = params;
  const declared = params.mimeType.split(";")[0]?.trim().toLowerCase() || "application/octet-stream";
  let mimeType = Object.prototype.hasOwnProperty.call(MIME_ALIASES, declared) ? MIME_ALIASES[declared]! : declared;
  const image = detectImageMimeType(content);
  const isPdf = content.subarray(0, 5).equals(PDF_SIGNATURE);
  const isOle = content.subarray(0, 8).equals(OLE_SIGNATURE);
  const extension = fileName?.toLowerCase().split(".").pop();
  const officeTypes = Object.entries(OFFICE);
  const officeCandidate = officeTypes.find(([, profile]) => profile.extension === extension);
  const zipNames = officeCandidate && officeCandidate[1].extension.endsWith("x") ? readOfficeZipNames(content) : null;

  if (mimeType === "application/octet-stream") {
    if (image) mimeType = image;
    else if (isPdf) mimeType = "application/pdf";
    else if (officeCandidate && zipNames?.has("[Content_Types].xml") && zipNames.has(officeCandidate[1].entry)) mimeType = officeCandidate[0];
    else if ((extension === "txt" || extension === "csv") && isSafeText(content)) mimeType = extension === "csv" ? "text/csv" : "text/plain";
    else return { error: "unsupported_media_type" };
  }
  if ((image && image !== mimeType) || (isPdf && mimeType !== "application/pdf")) return { error: "media_mime_mismatch" };
  const office = Object.prototype.hasOwnProperty.call(OFFICE, mimeType) ? OFFICE[mimeType as keyof typeof OFFICE] : null;
  let kind: WebSessionMediaKind;
  if (mimeType.startsWith("image/")) {
    if (mimeType === "image/svg+xml" || mimeType === "image/heic" || mimeType === "image/heif") return { error: "unsupported_media_type" };
    if (!image) return { error: "media_invalid_content" };
    if (provider === "meta" && (!META_IMAGES.has(mimeType) || mimeType === "image/webp" &&
      content.toString("ascii", 12, 16) === "VP8X" && Boolean((content[20] ?? 0) & 2))) return { error: "unsupported_media_type" };
    if (provider === "meta" && content.length > 5_000_000) return { error: "file_too_large" };
    kind = "image";
  } else if (mimeType.startsWith("video/")) {
    if (provider === "meta" && !META_VIDEOS.has(mimeType)) return { error: "unsupported_media_type" };
    if (mimeType !== "video/webm" && content.toString("ascii", 4, 8) !== "ftyp"
      && !(mimeType === "video/quicktime" && ["moov", "mdat", "wide"].includes(content.toString("ascii", 4, 8)))) return { error: "media_invalid_content" };
    if (mimeType === "video/webm" && !content.subarray(0, 4).equals(Buffer.from("1a45dfa3", "hex"))) return { error: "media_invalid_content" };
    kind = "video";
  } else if (mimeType.startsWith("audio/")) {
    // The existing ffmpeg conversion authenticates actual audio before I/O.
    kind = "audio";
  } else if (mimeType === "application/pdf") {
    if (!isPdf) return { error: "media_invalid_content" };
    kind = "document";
  } else if (mimeType === "text/plain" || mimeType === "text/csv") {
    if (provider === "meta" && mimeType === "text/csv") return { error: "unsupported_media_type" };
    const isZip = content.length >= 4 && content.readUInt32LE(0) === 0x04034b50;
    if (isOle || isZip || !isSafeText(content, mimeType)) return { error: "media_invalid_content" };
    kind = "document";
  } else if (office) {
    if (office.extension !== extension) return { error: "media_mime_mismatch" };
    if (office.extension.endsWith("x")) {
      if (!zipNames?.has("[Content_Types].xml") || !zipNames.has(office.entry) ||
        officeTypes.some(([, alternative]) => alternative !== office && zipNames.has(alternative.entry))) return { error: "media_invalid_content" };
    } else if (!isOle || !content.includes(Buffer.from(office.entry, "utf16le")) &&
      !(office.extension === "xls" && content.includes(Buffer.from("Book\0", "utf16le")))) {
      return { error: "media_invalid_content" };
    }
    kind = "document";
  } else {
    return { error: "unsupported_media_type" };
  }
  if (provider === "web_session") {
    try {
      validateWebSessionMedia({ content, mimeType, fileName, kind });
    } catch {
      return { error: "unsupported_media_type" };
    }
  }
  return { mimeType };
}
