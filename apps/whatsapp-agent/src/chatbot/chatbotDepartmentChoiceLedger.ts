import { Prisma } from "@prisma/client";
import type { ChatbotExecutionEvent } from "./chatbotFlow.js";

export const CHATBOT_DEPARTMENT_CHOICE_EVENT = "chatbot.department_choice.accepted.v1";
export const CHATBOT_OPERATIONAL_CHOICE_EVENT = "chatbot.operational_choice.accepted.v1";
export const CHATBOT_AUTOMATION_PARTICIPATION_EVENT = "chatbot.automation_participated.v1";

type DepartmentChoiceEvent = Extract<
  ChatbotExecutionEvent,
  { event: "flow.department_option.accepted" }
>;
type OperationalChoiceEvent = Extract<
  ChatbotExecutionEvent,
  { event: "flow.operational_option.accepted" }
>;

type EventDelegate = {
  create(args: unknown): Promise<{ id: string }>;
  findUnique(args: unknown): Promise<{ id: string } | null>;
};

function isUniqueConstraintError(error: unknown): error is { code: "P2002" } {
  return typeof error === "object" && error !== null && "code" in error && error.code === "P2002";
}

export async function persistAcceptedDepartmentChoice(params: {
  eventDelegate: EventDelegate;
  clientId: string;
  conversationId: string | null;
  waId: string;
  waIdCanonical: string;
  messageId: string;
  inboundRequestId: string;
  cycle: { cycleId: string; protocol: string };
  choice: DepartmentChoiceEvent;
}) {
  const requestId = [
    "chatbot-department-choice-v1",
    params.clientId,
    params.conversationId ?? "conversation-unavailable",
    params.cycle.cycleId,
    params.messageId,
    params.choice.optionIdentity,
  ].join(":");
  const unique = {
    clientId_eventName_requestId: {
      clientId: params.clientId,
      eventName: CHATBOT_DEPARTMENT_CHOICE_EVENT,
      requestId,
    },
  };
  const existing = await params.eventDelegate.findUnique({
    where: unique,
    select: { id: true },
  });
  if (existing) return { id: existing.id, created: false as const, requestId };

  try {
    const created = await params.eventDelegate.create({
      data: {
        clientId: params.clientId,
        conversationId: params.conversationId,
        waId: params.waId,
        waIdCanonical: params.waIdCanonical,
        messageId: params.messageId,
        requestId,
        eventName: CHATBOT_DEPARTMENT_CHOICE_EVENT,
        payloadJson: {
          schemaVersion: 1,
          flowId: params.choice.flowId,
          nodeId: params.choice.nodeId,
          optionIndex: params.choice.optionIndex,
          optionIdentity: params.choice.optionIdentity,
          optionLabel: params.choice.optionLabel,
          departmentId: params.choice.departmentId,
          queueId: params.choice.queueId,
          selectedAt: params.choice.selectedAt,
          inboundRequestId: params.inboundRequestId,
          cycleId: params.cycle.cycleId,
          protocol: params.cycle.protocol,
        } satisfies Prisma.InputJsonObject,
      },
      select: { id: true },
    });
    return { id: created.id, created: true as const, requestId };
  } catch (error) {
    if (!isUniqueConstraintError(error)) {
      throw error;
    }
    const raced = await params.eventDelegate.findUnique({
      where: unique,
      select: { id: true },
    });
    if (!raced) throw error;
    return { id: raced.id, created: false as const, requestId };
  }
}

/**
 * Persists the first explicit operational choice of a service cycle.
 *
 * requestId intentionally excludes the inbound message and option identity: the
 * Event unique constraint is the cycle-scoped CAS. Two different messages racing
 * to become the first choice therefore converge on the event that committed
 * first, while a successor cycle receives an independent authority.
 */
export async function persistFirstOperationalChoice(params: {
  eventDelegate: EventDelegate;
  clientId: string;
  conversationId: string | null;
  waId: string;
  waIdCanonical: string;
  messageId: string;
  inboundRequestId: string;
  cycle: { cycleId: string; protocol: string };
  choice: OperationalChoiceEvent;
}) {
  const requestId = [
    "chatbot-operational-choice-v1",
    params.clientId,
    params.conversationId ?? "conversation-unavailable",
    params.cycle.cycleId,
  ].join(":");
  const unique = {
    clientId_eventName_requestId: {
      clientId: params.clientId,
      eventName: CHATBOT_OPERATIONAL_CHOICE_EVENT,
      requestId,
    },
  };
  const existing = await params.eventDelegate.findUnique({ where: unique, select: { id: true } });
  if (existing) return { id: existing.id, created: false as const, requestId };

  try {
    const created = await params.eventDelegate.create({
      data: {
        clientId: params.clientId,
        conversationId: params.conversationId,
        waId: params.waId,
        waIdCanonical: params.waIdCanonical,
        messageId: params.messageId,
        requestId,
        eventName: CHATBOT_OPERATIONAL_CHOICE_EVENT,
        payloadJson: {
          schemaVersion: 1,
          flowId: params.choice.flowId,
          nodeId: params.choice.nodeId,
          optionIdentity: params.choice.optionIdentity,
          optionIdentityAuthority: params.choice.optionIdentityAuthority ?? "legacy_definition",
          optionLabel: params.choice.optionLabel,
          selectedAt: params.choice.selectedAt,
          inboundRequestId: params.inboundRequestId,
          cycleId: params.cycle.cycleId,
          protocol: params.cycle.protocol,
        } satisfies Prisma.InputJsonObject,
      },
      select: { id: true },
    });
    return { id: created.id, created: true as const, requestId };
  } catch (error) {
    if (!isUniqueConstraintError(error)) throw error;
    const raced = await params.eventDelegate.findUnique({ where: unique, select: { id: true } });
    if (!raced) throw error;
    return { id: raced.id, created: false as const, requestId };
  }
}

/** Records proven chatbot participation once per tenant/conversation/cycle. */
export async function persistAutomationParticipation(params: {
  eventDelegate: EventDelegate;
  clientId: string;
  conversationId: string | null;
  waId: string;
  waIdCanonical: string;
  messageId: string;
  inboundRequestId: string;
  cycle: { cycleId: string; protocol: string };
  flowId: string | null;
  automationProfile: "AI_ORCHESTRATOR" | "VISUAL_FLOW";
  effectAuthority?: "outbound_text_sent" | "orchestrator_state_committed" | "visual_flow_committed";
  observedAt: string;
}) {
  const requestId = [
    "chatbot-automation-participation-v1",
    params.clientId,
    params.conversationId ?? "conversation-unavailable",
    params.cycle.cycleId,
    params.automationProfile,
  ].join(":");
  const unique = { clientId_eventName_requestId: { clientId: params.clientId, eventName: CHATBOT_AUTOMATION_PARTICIPATION_EVENT, requestId } };
  const existing = await params.eventDelegate.findUnique({ where: unique, select: { id: true } });
  if (existing) return { id: existing.id, created: false as const, requestId };
  try {
    const created = await params.eventDelegate.create({
      data: {
        clientId: params.clientId,
        conversationId: params.conversationId,
        waId: params.waId,
        waIdCanonical: params.waIdCanonical,
        messageId: params.messageId,
        requestId,
        eventName: CHATBOT_AUTOMATION_PARTICIPATION_EVENT,
        payloadJson: {
          schemaVersion: 1,
          flowId: params.flowId,
          automationProfile: params.automationProfile,
          effectAuthority: params.effectAuthority ?? (params.automationProfile === "VISUAL_FLOW" ? "visual_flow_committed" : null),
          observedAt: params.observedAt,
          inboundRequestId: params.inboundRequestId,
          cycleId: params.cycle.cycleId,
          protocol: params.cycle.protocol,
        } satisfies Prisma.InputJsonObject,
      },
      select: { id: true },
    });
    return { id: created.id, created: true as const, requestId };
  } catch (error) {
    if (!isUniqueConstraintError(error)) throw error;
    const raced = await params.eventDelegate.findUnique({ where: unique, select: { id: true } });
    if (!raced) throw error;
    return { id: raced.id, created: false as const, requestId };
  }
}
