import assert from "node:assert/strict";
import test from "node:test";
import { parseConversationReportPeriod } from "../../../../apps/whatsapp-agent/src/reports/conversationReportPeriod.js";
import {
  assignedConversationTotal,
  contractualMonthToOperationalBounds,
  countUniqueConversationIds,
  currentCompetenceMonth,
  getReportPeriodIsoBounds,
  measurementSnapshotKey,
  operationalPeriodMatchesMonthlyBounds,
  operationalPeriodCandidateCompetence,
  reportRangeToIsoBounds,
} from "./reportPeriod.js";

test("measurement month follows the contractual timezone instead of browser UTC", () => {
  assert.equal(currentCompetenceMonth(new Date("2027-01-01T01:30:00.000Z")), "2026-12");
  assert.equal(currentCompetenceMonth(new Date("2027-01-01T03:30:00.000Z")), "2027-01");
});

test("contractual exclusive month bounds adapt to the existing inclusive operational consumer", () => {
  assert.deepEqual(contractualMonthToOperationalBounds({
    competence: "2026-11",
    authorityMonth: "2026-11",
    fromInclusive: "2026-11-01T03:00:00.000Z",
    toExclusive: "2026-12-01T03:00:00.000Z",
    quantityEvidence: "contractual_read_model",
  }), {
    from: "2026-11-01T03:00:00.000Z",
    to: "2026-12-01T02:59:59.999Z",
  });
  assert.equal(contractualMonthToOperationalBounds({
    competence: "2026-11",
    authorityMonth: "2026-10",
    fromInclusive: "2026-11-01T03:00:00.000Z",
    toExclusive: "2026-12-01T03:00:00.000Z",
    quantityEvidence: "contractual_read_model",
  }), null);
  assert.equal(contractualMonthToOperationalBounds({
    competence: "2026-11",
    authorityMonth: "2026-11",
    fromInclusive: "2026-11-01T03:00:00.000Z",
    toExclusive: "2027-01-01T03:00:00.000Z",
    quantityEvidence: "contractual_read_model",
  }), null);
  assert.equal(contractualMonthToOperationalBounds({
    competence: "2026-11",
    authorityMonth: "2026-11",
    fromInclusive: "2026-11-02T03:00:00.000Z",
    toExclusive: "2026-12-01T03:00:00.000Z",
    quantityEvidence: "contractual_read_model",
  }), null);
});

test("legacy technical months retain their UTC authority without tenant heuristics", () => {
  assert.deepEqual(contractualMonthToOperationalBounds({
    competence: "2026-11",
    authorityMonth: "2026-11",
    fromInclusive: "2026-11-01T00:00:00.000Z",
    toExclusive: "2026-12-01T00:00:00.000Z",
    quantityEvidence: "technical_ledger",
  }), {
    from: "2026-11-01T00:00:00.000Z",
    to: "2026-11-30T23:59:59.999Z",
  });
});

test("consolidated measurement requires the exact complete monthly range", () => {
  const bounds = { from: "2026-11-01T03:00:00.000Z", to: "2026-12-01T02:59:59.999Z" };
  assert.equal(operationalPeriodMatchesMonthlyBounds(bounds.from, bounds.to, bounds), true);
  assert.equal(operationalPeriodMatchesMonthlyBounds("2026-11-10T03:00:00.000Z", bounds.to, bounds), false);
  assert.equal(operationalPeriodMatchesMonthlyBounds(bounds.from, "2027-01-01T02:59:59.999Z", bounds), false);
});

test("consolidated derives its candidate competence from the explicit operational interval", () => {
  assert.equal(operationalPeriodCandidateCompetence(
    "2026-11-01T03:00:00.000Z", "2026-12-01T02:59:59.999Z"), "2026-11");
  assert.equal(operationalPeriodCandidateCompetence(
    "2026-11-01T00:00:00.000Z", "2026-11-30T23:59:59.999Z"), "2026-11");
  assert.equal(operationalPeriodCandidateCompetence(
    "2026-11-02T03:00:00.000Z", "2026-12-01T02:59:59.999Z"), null);
  assert.equal(operationalPeriodCandidateCompetence(
    "2026-10-01T03:00:00.000Z", "2026-12-01T02:59:59.999Z"), null);
});

test("measurement export rejects a readback changed after the displayed snapshot", () => {
  const displayed = measurementSnapshotKey(
    { month: "2026-11", generatedAt: "2026-12-01T10:00:00.000Z", summary: { sessionCount: 15 } },
    { month: "2026-11", generatedAt: "2026-12-01T10:00:00.000Z", summary: { processed: 256 } },
  );
  assert.equal(measurementSnapshotKey(
    { month: "2026-11", generatedAt: "2026-12-01T10:01:00.000Z", summary: { sessionCount: 15 } },
    { month: "2026-11", generatedAt: "2026-12-01T10:01:00.000Z", summary: { processed: 256 } },
  ), displayed);
  assert.notEqual(measurementSnapshotKey(
    { month: "2026-11", generatedAt: "2026-12-01T10:01:00.000Z", summary: { sessionCount: 15 } },
    { month: "2026-11", generatedAt: "2026-12-01T10:01:00.000Z", summary: { processed: 257 } },
  ), displayed);
});

test("assigned totals deduplicate conversations without relabeling their cycles", () => {
  const cycles = [
    { conversationId: "conversation-a", cycleId: "cycle-1", assignedUserIds: ["agent-a"] },
    { conversationId: "conversation-a", cycleId: "cycle-2", assignedUserIds: ["agent-a", "agent-b"] },
    { conversationId: "conversation-b", cycleId: "cycle-3", assignedUserIds: ["agent-b"] },
  ];
  assert.equal(cycles.length, 3);
  assert.equal(countUniqueConversationIds(cycles), 2);
  assert.equal(countUniqueConversationIds(cycles.filter((item) => item.assignedUserIds.includes("agent-a"))), 1);
  assert.equal(countUniqueConversationIds(cycles.filter((item) => item.assignedUserIds.includes("agent-b"))), 2);
  assert.deepEqual(assignedConversationTotal({
    loadedItems: cycles,
    loadedCycleCount: cycles.length,
    totalCycleCount: cycles.length,
  }), { value: 2, scope: "integral" });
  assert.deepEqual(assignedConversationTotal({
    loadedItems: cycles.slice(0, 2),
    loadedCycleCount: 2,
    totalCycleCount: 3,
    selectedAuthorityTotal: 7,
  }), { value: 7, scope: "selected_authority" });
  assert.deepEqual(assignedConversationTotal({
    loadedItems: cycles.slice(0, 2),
    loadedCycleCount: 2,
    totalCycleCount: 3,
  }), { value: 1, scope: "displayed_rows" });
});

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
