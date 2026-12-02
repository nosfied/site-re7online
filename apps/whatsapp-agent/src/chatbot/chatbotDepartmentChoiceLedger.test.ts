import assert from "node:assert/strict";
import test from "node:test";
import { persistAcceptedDepartmentChoice } from "./chatbotDepartmentChoiceLedger.js";

test("department choice ledger is tenant scoped and idempotent", async () => {
  const records = new Map<string, { id: string; data: Record<string, unknown> }>();
  const delegate = {
    findUnique: async (args: unknown) => {
      const parsed = args as {
        where: { clientId_eventName_requestId: { requestId: string } };
      };
      return records.get(parsed.where.clientId_eventName_requestId.requestId) ?? null;
    },
    create: async (args: unknown) => {
      const parsed = args as { data: Record<string, unknown> & { requestId: string } };
      const id = `event-${records.size + 1}`;
      records.set(parsed.data.requestId, { id, data: parsed.data });
      return { id };
    },
  };
  const input = {
    eventDelegate: delegate,
    clientId: "tenant-a",
    conversationId: "conversation-a",
    waId: "5584999999999",
    waIdCanonical: "5584999999999",
    messageId: "message-a",
    inboundRequestId: "request-a",
    cycle: { cycleId: "cycle-a", protocol: "CVT-A" },
    choice: {
      event: "flow.department_option.accepted" as const,
      flowId: "flow-a",
      nodeId: "departments",
      optionIndex: 1,
      optionIdentity: "a".repeat(64),
      optionLabel: "Atendimento",
      departmentId: "department-a",
      queueId: "queue-a",
      selectedAt: "2032-01-01T10:00:00.000Z",
    },
  };
  const first = await persistAcceptedDepartmentChoice(input);
  const replay = await persistAcceptedDepartmentChoice(input);
  assert.equal(first.created, true);
  assert.equal(replay.created, false);
  assert.equal(first.id, replay.id);
  assert.equal(records.size, 1);
  const payload = records.values().next().value?.data.payloadJson as Record<string, unknown>;
  assert.equal(payload.cycleId, "cycle-a");
  const successorCycle = await persistAcceptedDepartmentChoice({
    ...input,
    cycle: { cycleId: "cycle-b", protocol: "CVT-B" },
  });
  assert.equal(successorCycle.created, true);
  assert.equal(records.size, 2);
});

test("durable inbound message identity deduplicates volatile retry request ids", async () => {
  const records = new Map<string, { id: string; data: Record<string, unknown> }>();
  const delegate = {
    findUnique: async (args: unknown) => {
      const parsed = args as { where: { clientId_eventName_requestId: { requestId: string } } };
      return records.get(parsed.where.clientId_eventName_requestId.requestId) ?? null;
    },
    create: async (args: unknown) => {
      const parsed = args as { data: Record<string, unknown> & { requestId: string } };
      const id = `event-${records.size + 1}`;
      records.set(parsed.data.requestId, { id, data: parsed.data });
      return { id };
    },
  };
  const base = {
    eventDelegate: delegate,
    clientId: "tenant-a",
    conversationId: "conversation-a",
    waId: "5581999999999",
    waIdCanonical: "5581999999999",
    messageId: "wamid.durable-a",
    cycle: { cycleId: "cycle-a", protocol: "CVT-A" },
    choice: {
      event: "flow.department_option.accepted" as const,
      flowId: "flow-a",
      nodeId: "departments",
      optionIndex: 1,
      optionIdentity: "a".repeat(64),
      optionLabel: "Atendimento",
      departmentId: "department-a",
      queueId: "queue-a",
      selectedAt: "2032-01-01T10:00:00.000Z",
    },
  };
  const first = await persistAcceptedDepartmentChoice({ ...base, inboundRequestId: "attempt-1" });
  const retry = await persistAcceptedDepartmentChoice({ ...base, inboundRequestId: "attempt-2" });
  assert.equal(first.created, true);
  assert.equal(retry.created, false);
  assert.equal(first.requestId, retry.requestId);
  assert.equal(records.size, 1);
  const payload = records.values().next().value?.data.payloadJson as Record<string, unknown>;
  assert.equal(payload.inboundRequestId, "attempt-1");
});
