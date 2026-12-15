import { resolveWebSessionTextAvailability } from "../web-session/webSessionOutboundService.js";
import { resolveTenantOutboundCredentials } from "./tenantCredentials.js";
import { Prisma, type PrismaClient } from "@prisma/client";
import { resolveEffectiveWhatsappOutboundTransport, type ReactiveWhatsappIntent } from "../crm/crmConversationStart.js";
import { runtimeWriteTokenSelect, type RuntimeWriteToken } from "../conversation/runtimeWriteFence.js";

// Safe decision metadata only: no account identifiers, credentials or message content.
export function reactiveRoutingDecision(intent: ReactiveWhatsappIntent,
  transport: Extract<Awaited<ReturnType<typeof resolveEffectiveWhatsappOutboundTransport>>, { status: "ready" }>) {
  return { intent, provider: transport.provider, configuredMode: transport.configuredMode,
    reason: transport.source };
}
export type ReactiveRoutingDecision = ReturnType<typeof reactiveRoutingDecision>;

export type ReactiveSubmission = {
  prisma: PrismaClient; clientId: string; clientKey: string; waId: string;
  requestId: string;
  intent: ReactiveWhatsappIntent; provider: "meta" | "web_session";
  runtimeWriteToken?: RuntimeWriteToken;
  expectedWebAccountId?: string;
  expectedMetaCredentials?: { phoneNumberId: string; accessToken: string };
};

// Recheck after credentials/signatures/media preparation, immediately before I/O.
// This is an observation, not a lock across the provider call. A changed decision
// denies this attempt; it never invokes a second sender.
export async function revalidateReactiveSubmission(params: ReactiveSubmission): Promise<string | null> {
  const client = await params.prisma.client.findFirst({
    where: { id: params.clientId, clientKey: params.clientKey, status: "ACTIVE" },
    select: { status: true },
  });
  if (!client) return "reactive_client_unavailable";
  const priorAttempt = await params.prisma.outboundMessage.findFirst({
    where: {
      clientId: params.clientId,
      requestId: params.requestId,
      status: "FAILED",
      OR: [
        { errorBody: null },
        { errorBody: { in: ["web_session_send_timeout", "web_session_worker_unavailable"] } },
      ],
    },
    select: { id: true },
  });
  if (priorAttempt) return "reactive_attempt_already_recorded";
  const transport = await resolveEffectiveWhatsappOutboundTransport({ ...params, clientStatus: client.status });
  if (transport.status !== "ready" || transport.provider !== params.provider) return "reactive_transport_changed";
  if (params.provider === "web_session" && params.expectedWebAccountId &&
    (await resolveWebSessionTextAvailability({ ...params, channelAccountId: params.expectedWebAccountId, requireExactAccount: true })).state !== "ready") return "reactive_account_changed";
  if (params.provider === "meta" && params.expectedMetaCredentials) {
    const current = await resolveTenantOutboundCredentials(params);
    if (!current || current.phoneNumberId !== params.expectedMetaCredentials.phoneNumberId ||
      current.accessToken !== params.expectedMetaCredentials.accessToken) return "reactive_account_changed";
  }
  const runtime = await params.prisma.conversationRuntimeState.findUnique({
    where: { clientId_waId: { clientId: params.clientId, waId: params.waId } },
    select: { ...runtimeWriteTokenSelect, windowIsOpen: true, windowExpiresAt: true },
  });
  const now = Date.now();
  if (!runtime || runtime.channel !== "whatsapp" || !runtime.windowIsOpen ||
    !runtime.lastInboundAt || runtime.lastInboundAt.getTime() > now ||
    !runtime.windowExpiresAt || runtime.windowExpiresAt.getTime() <= now ||
    runtime.lastInboundAt.getTime() + 24 * 60 * 60 * 1000 <= now) return "window_closed";
  const expected = params.runtimeWriteToken;
  if (expected && Object.keys(runtimeWriteTokenSelect).some(key => {
    const a = runtime[key as keyof RuntimeWriteToken];
    const b = expected[key as keyof RuntimeWriteToken];
    return JSON.stringify(a) !== JSON.stringify(b);
  })) return "late_reply_dropped";
  return null;
}

// A durable, tenant-scoped admission closes the race between the final read and
// provider I/O. A process loss after admission is intentionally treated as an
// ambiguous attempt: replay is denied instead of risking a duplicate message.
export async function admitReactiveSubmission(params: ReactiveSubmission): Promise<string | null> {
  const blocked = await revalidateReactiveSubmission(params);
  if (blocked) return blocked;
  try {
    await params.prisma.event.create({
      data: {
        clientId: params.clientId,
        requestId: params.requestId,
        eventName: "whatsapp.reactive_submission.admitted",
        payloadJson: { intent: params.intent, provider: params.provider },
      },
      select: { id: true },
    });
    return null;
  } catch (error) {
    if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === "P2002") {
      return "reactive_attempt_already_recorded";
    }
    throw error;
  }
}
