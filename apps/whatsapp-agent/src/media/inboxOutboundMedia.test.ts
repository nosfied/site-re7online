import assert from "node:assert/strict";
import test from "node:test";
import { qualifyInboxOutboundMedia } from "./inboxOutboundMedia.js";

const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/l2t0XQAAAABJRU5ErkJggg==", "base64");

test("Inbox verifies aliases, generic signatures and channel-specific formats", () => {
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "meta", fileName: null, mimeType: "", content: png }), { mimeType: "image/png" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "a.png", mimeType: "image/x-png; charset=x", content: png }), { mimeType: "image/png" });
  const csv = { fileName: "rows.csv", mimeType: "text/csv", content: Buffer.from("id,total\n1,2\n") };
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", ...csv }), { mimeType: "text/csv" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "meta", ...csv }), { error: "unsupported_media_type" });
  const gif = { fileName: "image.gif", mimeType: "image/gif", content: Buffer.from("R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==", "base64") };
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", ...gif }), { mimeType: "image/gif" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "meta", ...gif }), { error: "unsupported_media_type" });
});

test("Inbox differentiates mismatch, invalid binary, unsupported and size", () => {
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "a.jpg", mimeType: "image/jpeg", content: png }), { error: "media_mime_mismatch" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "a.pdf", mimeType: "application/pdf", content: Buffer.from("Not a PDF") }), { error: "media_invalid_content" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "a.txt", mimeType: "", content: Buffer.from("<svg/>") }), { error: "unsupported_media_type" });
  const image = Buffer.concat([png, Buffer.alloc(5_000_001 - png.length)]);
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "meta", fileName: "a.png", mimeType: "image/png", content: image.subarray(0, 5_000_000) }), { mimeType: "image/png" });
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "meta", fileName: "a.png", mimeType: "image/png", content: image }), { error: "file_too_large" });
});

test("Inbox binds OOXML to matching content and rejects relabelled ZIP archives", () => {
  const docx = Buffer.from(
    "UEsDBBQAAAAAAHFam13HHBc8CAAAAAgAAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbDxUeXBlcy8+UEsDBBQAAAAAAHFam10RXudMBwAAAAcAAAARAAAAd29yZC9kb2N1bWVudC54bWw8cm9vdC8+UEsBAhQDFAAAAAAAcVqbXcccFzwIAAAACAAAABMAAAAAAAAAAAAAAIABAAAAAFtDb250ZW50X1R5cGVzXS54bWxQSwECFAMUAAAAAABxWptdEV7nTAcAAAAHAAAAEQAAAAAAAAAAAAAAgAE5AAAAd29yZC9kb2N1bWVudC54bWxQSwUGAAAAAAIAAgCAAAAAbwAAAAAA", "base64"
  );
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "fixture.docx", mimeType: "", content: docx }),
    { mimeType: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
  const xlsx = Buffer.from(
    "UEsDBBQAAAAAAHFam13HHBc8CAAAAAgAAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbDxUeXBlcy8+UEsDBBQAAAAAAHFam10RXudMBwAAAAcAAAAPAAAAeGwvd29ya2Jvb2sueG1sPHJvb3QvPlBLAQIUAxQAAAAAAHFam13HHBc8CAAAAAgAAAATAAAAAAAAAAAAAACAAQAAAABbQ29udGVudF9UeXBlc10ueG1sUEsBAhQDFAAAAAAAcVqbXRFe50wHAAAABwAAAA8AAAAAAAAAAAAAAIABOQAAAHhsL3dvcmtib29rLnhtbFBLBQYAAAAAAgACAH4AAABtAAAAAAA=", "base64"
  );
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "fixture.xlsx", mimeType: "", content: xlsx }),
    { mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  const pptx = Buffer.from(
    "UEsDBBQAAAAAAHFam13HHBc8CAAAAAgAAAATAAAAW0NvbnRlbnRfVHlwZXNdLnhtbDxUeXBlcy8+UEsDBBQAAAAAAHFam10RXudMBwAAAAcAAAAUAAAAcHB0L3ByZXNlbnRhdGlvbi54bWw8cm9vdC8+UEsBAhQDFAAAAAAAcVqbXcccFzwIAAAACAAAABMAAAAAAAAAAAAAAIABAAAAAFtDb250ZW50X1R5cGVzXS54bWxQSwECFAMUAAAAAABxWptdEV7nTAcAAAAHAAAAFAAAAAAAAAAAAAAAgAE5AAAAcHB0L3ByZXNlbnRhdGlvbi54bWxQSwUGAAAAAAIAAgCDAAAAcgAAAAAA", "base64"
  );
  assert.deepEqual(qualifyInboxOutboundMedia({ provider: "web_session", fileName: "fixture.pptx", mimeType: "", content: pptx }),
    { mimeType: "application/vnd.openxmlformats-officedocument.presentationml.presentation" });
  assert.deepEqual(qualifyInboxOutboundMedia({
    provider: "meta", fileName: "fixture.xlsx", content: docx,
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  }), { error: "media_invalid_content" });
});

test("qualifies Excel and administrative text encodings with evidence", () => {
  const input = { provider: "web_session" as const, fileName: "agenda.csv", mimeType: "text/csv" };
  const windowsCsv = Buffer.from("Nome;Cidade\r\nJoão;São Luís\r\n", "latin1");
  assert.deepEqual(qualifyInboxOutboundMedia({ ...input, content: windowsCsv }), { mimeType: "text/csv" });
  const utf16Txt = Buffer.from("\uFEFFAtendimento de João\r\n", "utf16le");
  assert.deepEqual(qualifyInboxOutboundMedia({
    ...input, fileName: "agenda.txt", mimeType: "text/plain", content: utf16Txt,
  }), { mimeType: "text/plain" });
  assert.deepEqual(qualifyInboxOutboundMedia({
    ...input, content: Buffer.from("\uFEFF<svg xmlns='http://www.w3.org/2000/svg'/>", "utf16le"),
  }), { error: "media_invalid_content" });
});
