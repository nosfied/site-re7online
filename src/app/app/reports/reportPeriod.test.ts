import assert from "node:assert/strict";
import test from "node:test";
import { parseConversationReportPeriod } from "../../../../apps/whatsapp-agent/src/reports/conversationReportPeriod.js";
import { getReportPeriodIsoBounds, reportRangeToIsoBounds } from "./reportPeriod.js";

test("frontend freezes 1d, 7d and 30d on the same authority consumed by the backend", () => {
  const now = new Date("2026-12-06T13:45:30.000Z");
  for (const [range, days] of [["1d", 1], ["7d", 7], ["30d", 30]] as const) {
    const bounds = reportRangeToIsoBounds(range, now);
    assert.equal(bounds.from, new Date(now.getTime() - days * 86_400_000).toISOString());
    assert.equal(bounds.to, now.toISOString());

    const before = parseConversationReportPeriod(bounds, now);
    const after = parseConversationReportPeriod(bounds, new Date(now.getTime() + 60_000));
    assert.equal(before?.key, "custom");
    assert.equal(before?.since.toISOString(), bounds.from);
    assert.equal(before?.until?.toISOString(), bounds.to);
    assert.deepEqual(after, before);
  }
});

test("frontend previous-month bounds match the backend UTC closed-month authority", () => {
  const bounds = reportRangeToIsoBounds("month", new Date("2026-01-05T03:00:00.000Z"));
  assert.deepEqual(bounds, {
    from: "2025-12-01T00:00:00.000Z",
    to: "2025-12-31T23:59:59.999Z",
  });
  const parsed = parseConversationReportPeriod(bounds, new Date("2030-08-09T10:00:00.000Z"));
  assert.equal(parsed?.since.toISOString(), bounds.from);
  assert.equal(parsed?.until?.toISOString(), bounds.to);
});

test("custom local bounds are frozen once and preserved by the backend parser", () => {
  const bounds = getReportPeriodIsoBounds({
    periodMode: "custom",
    range: "7d",
    customFrom: "2026-12-01T08:00",
    customTo: "2026-12-05T18:30",
  });
  assert.ok(bounds.from);
  assert.ok(bounds.to);
  const parsed = parseConversationReportPeriod({ from: bounds.from, to: bounds.to }, new Date("2030-01-01T00:00:00.000Z"));
  assert.equal(parsed?.since.toISOString(), bounds.from);
  assert.equal(parsed?.until?.toISOString(), bounds.to);
});
