import type { ConversationReportRange } from "@/lib/whatsappAdminApi";

const DAY_MS = 24 * 60 * 60 * 1000;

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
