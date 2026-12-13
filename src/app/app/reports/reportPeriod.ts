import type { ConversationReportRange } from "@/lib/whatsappAdminApi";

const DAY_MS = 24 * 60 * 60 * 1000;
const CONTRACTUAL_TIME_ZONE = "America/Fortaleza";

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
}) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(params.competence) || params.authorityMonth !== params.competence) return null;
  const fromMs = Date.parse(params.fromInclusive);
  const toExclusiveMs = Date.parse(params.toExclusive);
  if (!Number.isFinite(fromMs) || !Number.isFinite(toExclusiveMs) || toExclusiveMs <= fromMs) return null;
  const fromParts = dateTimeParts(new Date(fromMs), CONTRACTUAL_TIME_ZONE);
  const toParts = dateTimeParts(new Date(toExclusiveMs), CONTRACTUAL_TIME_ZONE);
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
