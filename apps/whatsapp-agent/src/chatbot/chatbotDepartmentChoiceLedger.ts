import { Prisma } from "@prisma/client";
import type { ChatbotExecutionEvent } from "./chatbotFlow.js";

export const CHATBOT_DEPARTMENT_CHOICE_EVENT = "chatbot.department_choice.accepted.v1";

type DepartmentChoiceEvent = Extract<
  ChatbotExecutionEvent,
  { event: "flow.department_option.accepted" }
>;

type EventDelegate = {
  create(args: unknown): Promise<{ id: string }>;
  findUnique(args: unknown): Promise<{ id: string } | null>;
};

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
    if (!(error instanceof Prisma.PrismaClientKnownRequestError) || error.code !== "P2002") {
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
