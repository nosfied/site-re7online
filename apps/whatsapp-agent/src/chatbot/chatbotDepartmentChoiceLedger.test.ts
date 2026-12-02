import assert from "node:assert/strict";
import test from "node:test";
import { persistAcceptedDepartmentChoice } from "./chatbotDepartmentChoiceLedger.js";

test("department choice ledger is tenant scoped and idempotent", async () => {
  const records = new Map<string, { id: string; data: Record<string, unknown> }>();
  const delegate = {
    findUnique: async (args: any) => records.get(args.where.clientId_eventName_requestId.requestId) ?? null,
    create: async (args: any) => {
      const id = `event-${records.size + 1}`;
      records.set(args.data.requestId, { id, data: args.data });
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
  assert.equal((records.values().next().value?.data.payloadJson as any).cycleId, "cycle-a");
});
