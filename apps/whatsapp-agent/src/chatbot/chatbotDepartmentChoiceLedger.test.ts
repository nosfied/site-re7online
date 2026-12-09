import assert from "node:assert/strict";
import test from "node:test";
import { Prisma } from "@prisma/client";
import {
  persistAcceptedDepartmentChoice,
  persistAutomationParticipation,
  persistFirstOperationalChoice,
} from "./chatbotDepartmentChoiceLedger.js";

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

test("first operational choice is cycle scoped and later accepted choices cannot replace it", async () => {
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
    inboundRequestId: "attempt-1",
    cycle: { cycleId: "cycle-a", protocol: "CVT-A" },
  };
  const first = await persistFirstOperationalChoice({
    ...base,
    messageId: "message-1",
    choice: { event: "flow.operational_option.accepted", flowId: "flow", nodeId: "root", optionIdentity: "a".repeat(64), optionLabel: "Atendimento", selectedAt: "2032-01-01T10:00:00.000Z" },
  });
  const later = await persistFirstOperationalChoice({
    ...base,
    messageId: "message-2",
    choice: { event: "flow.operational_option.accepted", flowId: "flow", nodeId: "submenu", optionIdentity: "b".repeat(64), optionLabel: "Financeiro", selectedAt: "2032-01-01T10:01:00.000Z" },
  });
  assert.equal(first.created, true);
  assert.equal(later.created, false);
  assert.equal(first.id, later.id);
  const payload = records.values().next().value?.data.payloadJson as Record<string, unknown>;
  assert.equal(payload.optionLabel, "Atendimento");

  const successor = await persistFirstOperationalChoice({
    ...base,
    cycle: { cycleId: "cycle-b", protocol: "CVT-B" },
    messageId: "message-3",
    choice: { event: "flow.operational_option.accepted", flowId: "flow", nodeId: "root", optionIdentity: "c".repeat(64), optionLabel: "Suporte", selectedAt: "2032-01-02T10:00:00.000Z" },
  });
  assert.equal(successor.created, true);
  assert.equal(records.size, 2);
});

test("automation participation is durable once per profile and service cycle", async () => {
  const records = new Map<string, { id: string; data: Record<string, unknown> }>();
  const delegate = {
    findUnique: async (args: unknown) => records.get((args as { where: { clientId_eventName_requestId: { requestId: string } } }).where.clientId_eventName_requestId.requestId) ?? null,
    create: async (args: unknown) => {
      const data = (args as { data: Record<string, unknown> & { requestId: string } }).data;
      const row = { id: `event-${records.size + 1}`, data };
      records.set(data.requestId, row);
      return { id: row.id };
    },
  };
  const input = { eventDelegate: delegate, clientId: "tenant-a", conversationId: "conversation-a", waId: "5581999999999", waIdCanonical: "5581999999999", messageId: "message-a", inboundRequestId: "attempt-a", cycle: { cycleId: "cycle-a", protocol: "CVT-A" }, flowId: "flow-a", automationProfile: "VISUAL_FLOW" as const, observedAt: "2032-01-01T10:00:00.000Z" };
  assert.equal((await persistAutomationParticipation(input)).created, true);
  assert.equal((await persistAutomationParticipation({ ...input, messageId: "message-b" })).created, false);
  assert.equal((await persistAutomationParticipation({ ...input, automationProfile: "AI_ORCHESTRATOR", messageId: "message-ai" })).created, true);
  assert.equal((await persistAutomationParticipation({ ...input, cycle: { cycleId: "cycle-b", protocol: "CVT-B" } })).created, true);
  assert.equal(records.size, 3);
  const payload = records.values().next().value?.data.payloadJson as Record<string, unknown>;
  assert.equal(payload.automationProfile, "VISUAL_FLOW");
});

test("two distinct messages racing for the same cycle converge through the unique event authority", async () => {
  const records = new Map<string, { id: string; data: Record<string, unknown> }>();
  const delegate = {
    findUnique: async (args: unknown) => records.get((args as { where: { clientId_eventName_requestId: { requestId: string } } }).where.clientId_eventName_requestId.requestId) ?? null,
    create: async (args: unknown) => {
      const data = (args as { data: Record<string, unknown> & { requestId: string } }).data;
      if (records.has(data.requestId)) throw new Prisma.PrismaClientKnownRequestError("duplicate", { code: "P2002", clientVersion: "test" });
      const row = { id: `event-${records.size + 1}`, data };
      records.set(data.requestId, row);
      await new Promise((resolve) => setTimeout(resolve, 1));
      return { id: row.id };
    },
  };
  const base = { eventDelegate: delegate, clientId: "tenant-a", conversationId: "conversation-a", waId: "5581999999999", waIdCanonical: "5581999999999", inboundRequestId: "attempt", cycle: { cycleId: "cycle-a", protocol: "CVT-A" } };
  const [left, right] = await Promise.all([
    persistFirstOperationalChoice({ ...base, messageId: "message-a", choice: { event: "flow.operational_option.accepted", flowId: "flow", nodeId: "root", optionIdentity: "a".repeat(64), optionLabel: "A", selectedAt: "2032-01-01T10:00:00.000Z" } }),
    persistFirstOperationalChoice({ ...base, messageId: "message-b", choice: { event: "flow.operational_option.accepted", flowId: "flow", nodeId: "root", optionIdentity: "b".repeat(64), optionLabel: "B", selectedAt: "2032-01-01T10:00:00.001Z" } }),
  ]);
  assert.equal(records.size, 1);
  assert.equal([left.created, right.created].filter(Boolean).length, 1);
  assert.equal(left.id, right.id);
});
