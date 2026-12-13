import type { ConversationReportRange } from "@/lib/whatsappAdminApi";

const DAY_MS = 24 * 60 * 60 * 1000;
const CONTRACTUAL_TIME_ZONE = "America/Fortaleza";
const LEGACY_TECHNICAL_TIME_ZONE = "UTC";

function dateTimeParts(value: Date, timeZone: string) {
  return Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  }).formatToParts(value).filter((part) => part.type !== "literal").map((part) => [part.type, part.value]));
}

function nextMonth(month: string) {
  const [year, monthNumber] = month.split("-").map(Number);
  return `${year + (monthNumber === 12 ? 1 : 0)}-${String(monthNumber === 12 ? 1 : monthNumber + 1).padStart(2, "0")}`;
}

export function currentCompetenceMonth(now = new Date(), timeZone = CONTRACTUAL_TIME_ZONE) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
  }).formatToParts(now);
  const year = parts.find((part) => part.type === "year")?.value;
  const month = parts.find((part) => part.type === "month")?.value;
  return year && month ? `${year}-${month}` : "";
}

export function contractualMonthToOperationalBounds(params: {
  competence: string;
  authorityMonth: string | null;
  fromInclusive: string;
  toExclusive: string;
  quantityEvidence: "technical_ledger" | "contractual_read_model";
}) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(params.competence) || params.authorityMonth !== params.competence) return null;
  const fromMs = Date.parse(params.fromInclusive);
  const toExclusiveMs = Date.parse(params.toExclusive);
  if (!Number.isFinite(fromMs) || !Number.isFinite(toExclusiveMs) || toExclusiveMs <= fromMs) return null;
  const authorityTimeZone = params.quantityEvidence === "contractual_read_model"
    ? CONTRACTUAL_TIME_ZONE
    : LEGACY_TECHNICAL_TIME_ZONE;
  const fromParts = dateTimeParts(new Date(fromMs), authorityTimeZone);
  const toParts = dateTimeParts(new Date(toExclusiveMs), authorityTimeZone);
  const startsAtMonthBoundary = `${fromParts.year}-${fromParts.month}` === params.competence &&
    fromParts.day === "01" && fromParts.hour === "00" && fromParts.minute === "00" && fromParts.second === "00";
  const endsAtNextMonthBoundary = `${toParts.year}-${toParts.month}` === nextMonth(params.competence) &&
    toParts.day === "01" && toParts.hour === "00" && toParts.minute === "00" && toParts.second === "00";
  if (!startsAtMonthBoundary || !endsAtNextMonthBoundary) return null;
  return {
    from: new Date(fromMs).toISOString(),
    to: new Date(toExclusiveMs - 1).toISOString(),
  };
}

export function operationalPeriodMatchesMonthlyBounds(
  periodFrom: string | null | undefined,
  periodTo: string | null | undefined,
  bounds: { from: string; to: string } | null,
) {
  if (!periodFrom || !periodTo || !bounds) return false;
  return Date.parse(periodFrom) === Date.parse(bounds.from) && Date.parse(periodTo) === Date.parse(bounds.to);
}

export function operationalPeriodCandidateCompetence(
  periodFrom: string | null | undefined,
  periodTo: string | null | undefined,
) {
  if (!periodFrom || !periodTo) return null;
  const fromMs = Date.parse(periodFrom);
  const toInclusiveMs = Date.parse(periodTo);
  if (!Number.isFinite(fromMs) || !Number.isFinite(toInclusiveMs) || toInclusiveMs < fromMs) return null;
  const toExclusive = new Date(toInclusiveMs + 1);
  const candidates = [CONTRACTUAL_TIME_ZONE, LEGACY_TECHNICAL_TIME_ZONE].flatMap((timeZone) => {
    const fromParts = dateTimeParts(new Date(fromMs), timeZone);
    const toParts = dateTimeParts(toExclusive, timeZone);
    const competence = `${fromParts.year}-${fromParts.month}`;
    const fullMonth = fromParts.day === "01" && fromParts.hour === "00" && fromParts.minute === "00" && fromParts.second === "00" &&
      `${toParts.year}-${toParts.month}` === nextMonth(competence) &&
      toParts.day === "01" && toParts.hour === "00" && toParts.minute === "00" && toParts.second === "00";
    return fullMonth ? [competence] : [];
  });
  const uniqueCandidates = [...new Set(candidates)];
  return uniqueCandidates.length === 1 ? uniqueCandidates[0] : null;
}

export function measurementSnapshotKey(
  receptive: { generatedAt?: string | null; [key: string]: unknown },
  active: { generatedAt?: string | null; [key: string]: unknown },
) {
  const stableReceptive = { ...receptive };
  const stableActive = { ...active };
  delete stableReceptive.generatedAt;
  delete stableActive.generatedAt;
  return JSON.stringify({ receptive: stableReceptive, active: stableActive });
}

export function countUniqueConversationIds(items: Array<{ conversationId: string }>) {
  return new Set(items.map((item) => item.conversationId)).size;
}

export function assignedConversationTotal(params: {
  loadedItems: Array<{ conversationId: string }>;
  loadedCycleCount: number;
  totalCycleCount: number | null | undefined;
  selectedAuthorityTotal?: number | null;
}) {
  const loadedUnique = countUniqueConversationIds(params.loadedItems);
  const detailsComplete = params.totalCycleCount === null || params.totalCycleCount === undefined ||
    params.loadedCycleCount >= params.totalCycleCount;
  if (detailsComplete) return { value: loadedUnique, scope: "integral" as const };
  if (typeof params.selectedAuthorityTotal === "number" && Number.isFinite(params.selectedAuthorityTotal)) {
    return { value: params.selectedAuthorityTotal, scope: "selected_authority" as const };
  }
  return { value: loadedUnique, scope: "displayed_rows" as const };
}

export function dateTimeLocalToIso(value: string) {
  if (!value.trim()) return null;
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toISOString() : null;
}

export function reportRangeToIsoBounds(range: ConversationReportRange, now = new Date()) {
  if (range === "month") {
    const currentMonthStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
    const previousMonthStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
    return {
      from: previousMonthStart.toISOString(),
      to: new Date(currentMonthStart.getTime() - 1).toISOString(),
    };
  }
  const days = range === "1d" ? 1 : range === "7d" ? 7 : 30;
  return {
    from: new Date(now.getTime() - days * DAY_MS).toISOString(),
    to: now.toISOString(),
  };
}

export function getReportPeriodIsoBounds(params: {
  periodMode: "preset" | "custom";
  range: ConversationReportRange;
  customFrom: string;
  customTo: string;
  now?: Date;
}) {
  if (params.periodMode === "custom") {
    return {
      from: dateTimeLocalToIso(params.customFrom),
      to: dateTimeLocalToIso(params.customTo),
    };
  }
  return reportRangeToIsoBounds(params.range, params.now);
}
