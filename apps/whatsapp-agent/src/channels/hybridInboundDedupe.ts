import crypto from "node:crypto";
import { Prisma, type PrismaClient } from "@prisma/client";

export const HYBRID_INBOUND_CLAIM_EVENT = "whatsapp.hybrid.inbound.logical_message.claimed";
export const HYBRID_INBOUND_TAKEOVER_EVENT = "whatsapp.hybrid.inbound.logical_message.takeover";
export const HYBRID_INBOUND_INELIGIBLE_EVENT = "whatsapp.hybrid.inbound.automation_ineligible";
export const HYBRID_INBOUND_RUNTIME_EFFECT_EVENT = "whatsapp.hybrid.inbound.runtime_effect_started";
export const HYBRID_INBOUND_PROVIDER_IO_EVENT = "whatsapp.hybrid.inbound.provider_io_started";
export const HYBRID_INBOUND_DEDUPED_EVENT = "whatsapp.hybrid.inbound.cross_provider_deduped";
export const HYBRID_INBOUND_COMPLETED_EVENT = "whatsapp.hybrid.inbound.logical_message.completed";
export const HYBRID_INBOUND_FAILED_RETRYABLE_EVENT = "whatsapp.hybrid.inbound.logical_message.failed_retryable";

export type WhatsappInboundProvider = "meta" | "web_session";

export type HybridInboundAutomationEligibility =
  | { eligible: true; reason: "eligible" }
  | {
      eligible: false;
      reason:
        | "tenant_inactive"
        | "channel_account_missing"
        | "channel_disabled"
        | "runtime_disabled"
        | "automation_disabled"
        | "outbound_disabled"
        | "provider_not_ready"
        | "identity_unproven";
    };

export function evaluateHybridInboundAutomationEligibility(input: {
  tenantActive: boolean;
  channelAccountPresent: boolean;
  channelEnabled: boolean;
  runtimeEnabled: boolean;
  automationEnabled: boolean;
  outboundEnabled: boolean;
  providerReady: boolean;
  identityCompatible: boolean;
  requiresOutbound?: boolean;
}): HybridInboundAutomationEligibility {
  if (!input.tenantActive) return { eligible: false, reason: "tenant_inactive" };
  if (!input.channelAccountPresent) return { eligible: false, reason: "channel_account_missing" };
  if (!input.channelEnabled) return { eligible: false, reason: "channel_disabled" };
  if (!input.runtimeEnabled) return { eligible: false, reason: "runtime_disabled" };
  if (!input.automationEnabled) return { eligible: false, reason: "automation_disabled" };
  if ((input.requiresOutbound ?? true) && !input.outboundEnabled) {
    return { eligible: false, reason: "outbound_disabled" };
  }
  if (!input.providerReady) return { eligible: false, reason: "provider_not_ready" };
  if (!input.identityCompatible) return { eligible: false, reason: "identity_unproven" };
  return { eligible: true, reason: "eligible" };
}

type LogicalInboundKeyInput = {
  clientId: string;
  senderWaIdCanonical?: string | null;
  provider: WhatsappInboundProvider;
  providerMessageId: string;
};

type ClaimInput = LogicalInboundKeyInput & {
  prisma: PrismaClient;
  requestId?: string | null;
  eligibility?: HybridInboundAutomationEligibility;
};

type LogicalInboundProcessingInput = LogicalInboundKeyInput & {
  prisma: PrismaClient;
  requestId?: string | null;
  reason?: string | null;
};

type FailureInput = LogicalInboundProcessingInput & {
  phase?: "pre_effect" | "runtime_effect" | "provider_io";
};

type EventDb = Pick<Prisma.TransactionClient, "event">;

function sha256(value: string) {
  return crypto.createHash("sha256").update(value).digest("hex");
}

function base64Decode(value: string) {
  try {
    return Buffer.from(value, "base64").toString("utf8");
  } catch {
    return null;
  }
}

function normalizeProviderMessageId(value: string) {
  return value.trim().replace(/\s+/g, "");
}

function payloadRecord(value: Prisma.JsonValue | null | undefined) {
  return value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function payloadProvider(value: Prisma.JsonValue | null | undefined, field = "winningProvider") {
  const provider = payloadRecord(value)[field];
  return provider === "meta" || provider === "web_session" ? provider : null;
}

export function extractUnderlyingWhatsAppStanzaId(params: {
  provider: WhatsappInboundProvider;
  providerMessageId: string;
  senderWaIdCanonical?: string | null;
}) {
  const providerMessageId = normalizeProviderMessageId(params.providerMessageId);
  if (!providerMessageId) return null;
  if (params.provider === "web_session") return providerMessageId;

  if (!providerMessageId.startsWith("wamid.")) return null;
  const encoded = providerMessageId.slice("wamid.".length);
  const decoded = base64Decode(encoded);
  if (!decoded) return null;

  const sender = String(params.senderWaIdCanonical ?? "").replace(/\D/g, "");
  if (sender && !decoded.includes(sender)) return null;

  const candidates = decoded.match(/[A-F0-9]{16,80}/g) ?? [];
  return candidates.length > 0 ? candidates[candidates.length - 1] ?? null : null;
}

export function buildHybridInboundLogicalKey(input: LogicalInboundKeyInput) {
  const sender = String(input.senderWaIdCanonical ?? "").replace(/\D/g, "");
  if (!input.clientId || !sender) return null;

  const stanzaId = extractUnderlyingWhatsAppStanzaId({
    provider: input.provider,
    providerMessageId: input.providerMessageId,
    senderWaIdCanonical: sender,
  });
  if (!stanzaId) return null;

  const keyMaterial = [
    "whatsapp.logical-inbound.v1",
    `client:${input.clientId}`,
    `sender:${sender}`,
    `stanza:${stanzaId}`,
  ].join("|");
  const hash = sha256(keyMaterial);
  return {
    hash,
    requestId: `hybrid-inbound:${hash}`,
    stanzaIdHash: sha256(stanzaId),
    senderHash: sha256(sender),
  };
}

async function withLogicalInboundDecisionLock<T>(input: ClaimInput | LogicalInboundProcessingInput, work: (db: EventDb) => Promise<T>) {
  const key = buildHybridInboundLogicalKey(input);
  if (!key) return work(input.prisma);
  const prisma = input.prisma;
  if (typeof prisma.$transaction !== "function") return work(prisma);
  return prisma.$transaction(async (tx) => {
    await tx.$executeRaw(Prisma.sql`SELECT pg_advisory_xact_lock(hashtextextended(${key.requestId}, 0))`);
    return work(tx);
  }, { maxWait: 15000, timeout: 15000 });
}

async function currentWinner(db: EventDb, input: LogicalInboundKeyInput) {
  const key = buildHybridInboundLogicalKey(input);
  if (!key) return null;
  const [claim, takeover] = await Promise.all([
    db.event.findFirst({
      where: { clientId: input.clientId, eventName: HYBRID_INBOUND_CLAIM_EVENT, requestId: key.requestId },
      select: { payloadJson: true },
    }),
    db.event.findFirst({
      where: { clientId: input.clientId, eventName: HYBRID_INBOUND_TAKEOVER_EVENT, requestId: `${key.requestId}:takeover` },
      select: { payloadJson: true },
    }),
  ]);
  return payloadProvider(takeover?.payloadJson) ?? payloadProvider(claim?.payloadJson);
}

async function recordIneligible(input: ClaimInput, key: NonNullable<ReturnType<typeof buildHybridInboundLogicalKey>>) {
  try {
    await input.prisma.event.create({
      data: {
        clientId: input.clientId,
        eventName: HYBRID_INBOUND_INELIGIBLE_EVENT,
        requestId: `${key.requestId}:ineligible:${input.provider}`,
        messageId: key.hash,
        payloadJson: {
          logicalInboundKeyHash: key.hash,
          senderHash: key.senderHash,
          stanzaIdHash: key.stanzaIdHash,
          provider: input.provider,
          reason: input.eligibility?.reason ?? "provider_not_ready",
          sourceRequestId: input.requestId ?? null,
        },
      },
    });
  } catch (error) {
    if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === "P2002") return;
    throw error;
  }
}

export async function claimHybridInboundLogicalMessage(input: ClaimInput) {
  const key = buildHybridInboundLogicalKey(input);
  if (input.eligibility?.eligible === false) {
    if (key) await recordIneligible(input, key);
    return { claimed: false as const, key, reason: "provider_ineligible" as const, winningProvider: null };
  }
  if (!key) return { claimed: true as const, key: null, reason: "logical_key_unavailable" as const };

  return withLogicalInboundDecisionLock(input, async (db) => {
    const existingClaim = await db.event.findFirst({
      where: { clientId: input.clientId, eventName: HYBRID_INBOUND_CLAIM_EVENT, requestId: key.requestId },
      select: { id: true },
    });
    if (!existingClaim) {
      await db.event.create({
        data: {
          clientId: input.clientId,
          eventName: HYBRID_INBOUND_CLAIM_EVENT,
          requestId: key.requestId,
          messageId: key.hash,
          payloadJson: {
            logicalInboundKeyHash: key.hash,
            senderHash: key.senderHash,
            stanzaIdHash: key.stanzaIdHash,
            winningProvider: input.provider,
            duplicateSuppression: "client_sender_stanza",
            sourceRequestId: input.requestId ?? null,
          },
        },
      });
      return { claimed: true as const, key, reason: "claimed" as const };
    }

    const winner = await currentWinner(db, input);
    const [completed, retryableFailure, legacyRetryableFailure, runtimeEffect, providerIo, takeover] = await Promise.all([
      db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_COMPLETED_EVENT, requestId: `${key.requestId}:completed` }, select: { id: true } }),
      winner ? db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_FAILED_RETRYABLE_EVENT, requestId: `${key.requestId}:failed_retryable:${winner}` }, select: { payloadJson: true } }) : null,
      db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_FAILED_RETRYABLE_EVENT, requestId: `${key.requestId}:failed_retryable` }, select: { payloadJson: true } }),
      winner ? db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_RUNTIME_EFFECT_EVENT, requestId: `${key.requestId}:runtime_effect:${winner}` }, select: { id: true } }) : null,
      winner ? db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_PROVIDER_IO_EVENT, requestId: `${key.requestId}:provider_io:${winner}` }, select: { id: true } }) : null,
      db.event.findFirst({ where: { clientId: input.clientId, eventName: HYBRID_INBOUND_TAKEOVER_EVENT, requestId: `${key.requestId}:takeover` }, select: { id: true } }),
    ]);
    const failure = retryableFailure ?? legacyRetryableFailure;
    const failurePayload = payloadRecord(failure?.payloadJson);
    const takeoverAllowed = failurePayload.takeoverAllowed === true || failurePayload.phase === "pre_effect";

    const legacySameWinnerRetry = Boolean(legacyRetryableFailure && !retryableFailure);
    if (!completed && failure && winner === input.provider && (takeoverAllowed || legacySameWinnerRetry) && !runtimeEffect && !providerIo) {
      return { claimed: true as const, key, reason: "retry_same_winner" as const };
    }
    if (!completed && failure && winner && winner !== input.provider && takeoverAllowed && !runtimeEffect && !providerIo && !takeover) {
      await db.event.create({
        data: {
          clientId: input.clientId,
          eventName: HYBRID_INBOUND_TAKEOVER_EVENT,
          requestId: `${key.requestId}:takeover`,
          messageId: key.hash,
          payloadJson: {
            logicalInboundKeyHash: key.hash,
            previousProvider: winner,
            winningProvider: input.provider,
            reason: "failed_pre_effect",
            sourceRequestId: input.requestId ?? null,
          },
        },
      });
      return { claimed: true as const, key, reason: "takeover_pre_effect" as const };
    }
    await recordHybridInboundDuplicateSuppressed({
      prisma: db,
      clientId: input.clientId,
      provider: input.provider,
      logicalInboundKeyHash: key.hash,
      senderHash: key.senderHash,
      stanzaIdHash: key.stanzaIdHash,
      winningProvider: winner,
      requestId: input.requestId ?? null,
    });
    return { claimed: false as const, key, reason: "duplicate_logical_message" as const, winningProvider: winner };
  });
}

async function markWinnerPhase(input: LogicalInboundProcessingInput, eventName: string, suffix: string) {
  const key = buildHybridInboundLogicalKey(input);
  if (!key) return { marked: false as const, key: null, reason: "logical_key_unavailable" as const };
  return withLogicalInboundDecisionLock(input, async (db) => {
    const winner = await currentWinner(db, input);
    if (winner !== input.provider) return { marked: false as const, key, reason: "not_current_winner" as const };
    const requestId = `${key.requestId}:${suffix}:${input.provider}`;
    const existing = await db.event.findFirst({
      where: { clientId: input.clientId, eventName, requestId },
      select: { id: true },
    });
    if (existing) return { marked: false as const, key, reason: "already_marked" as const };
    await db.event.create({
      data: {
        clientId: input.clientId,
        eventName,
        requestId,
        messageId: key.hash,
        payloadJson: { logicalInboundKeyHash: key.hash, winningProvider: input.provider, sourceRequestId: input.requestId ?? null },
      },
    });
    return { marked: true as const, key, reason: "marked" as const };
  });
}

export function markHybridInboundRuntimeEffectStarted(input: LogicalInboundProcessingInput) {
  return markWinnerPhase(input, HYBRID_INBOUND_RUNTIME_EFFECT_EVENT, "runtime_effect");
}

export function markHybridInboundProviderIoStarted(input: LogicalInboundProcessingInput) {
  return markWinnerPhase(input, HYBRID_INBOUND_PROVIDER_IO_EVENT, "provider_io");
}

export async function markHybridInboundLogicalMessageCompleted(input: LogicalInboundProcessingInput) {
  const key = buildHybridInboundLogicalKey(input);
  if (!key) return { marked: false as const, key: null, reason: "logical_key_unavailable" as const };
  return withLogicalInboundDecisionLock(input, async (db) => {
    const winner = await currentWinner(db, input);
    if (winner !== input.provider) return { marked: false as const, key, reason: "not_current_winner" as const };
    const requestId = `${key.requestId}:completed`;
    const existing = await db.event.findFirst({
      where: { clientId: input.clientId, eventName: HYBRID_INBOUND_COMPLETED_EVENT, requestId },
      select: { id: true },
    });
    if (existing) return { marked: false as const, key, reason: "already_completed" as const };
    await db.event.create({
        data: {
          clientId: input.clientId,
          eventName: HYBRID_INBOUND_COMPLETED_EVENT,
          requestId,
          messageId: key.hash,
          payloadJson: {
            logicalInboundKeyHash: key.hash,
            senderHash: key.senderHash,
            stanzaIdHash: key.stanzaIdHash,
            winningProvider: input.provider,
            sourceRequestId: input.requestId ?? null,
            outcome: input.reason ?? "completed",
          },
        },
    });
    return { marked: true as const, key, reason: "completed" as const };
  });
}

export async function markHybridInboundLogicalMessageFailedRetryable(input: FailureInput) {
  const key = buildHybridInboundLogicalKey(input);
  if (!key) return { marked: false as const, key: null, reason: "logical_key_unavailable" as const };
  const phase = input.phase ?? "runtime_effect";
  return withLogicalInboundDecisionLock(input, async (db) => {
    const winner = await currentWinner(db, input);
    if (winner !== input.provider) return { marked: false as const, key, reason: "not_current_winner" as const };
    const requestId = `${key.requestId}:failed_retryable:${input.provider}`;
    const existing = await db.event.findFirst({
      where: { clientId: input.clientId, eventName: HYBRID_INBOUND_FAILED_RETRYABLE_EVENT, requestId },
      select: { id: true },
    });
    if (existing) return { marked: false as const, key, reason: "already_failed_retryable" as const };
    await db.event.create({
        data: {
          clientId: input.clientId,
          eventName: HYBRID_INBOUND_FAILED_RETRYABLE_EVENT,
          requestId,
          messageId: key.hash,
          payloadJson: {
            logicalInboundKeyHash: key.hash,
            senderHash: key.senderHash,
            stanzaIdHash: key.stanzaIdHash,
            winningProvider: input.provider,
            sourceRequestId: input.requestId ?? null,
            reason: input.reason ?? null,
            phase,
            takeoverAllowed: phase === "pre_effect",
          },
        },
    });
    return { marked: true as const, key, reason: "failed_retryable" as const };
  });
}

async function recordHybridInboundDuplicateSuppressed(params: {
  prisma: EventDb;
  clientId: string;
  provider: WhatsappInboundProvider;
  logicalInboundKeyHash: string;
  senderHash: string;
  stanzaIdHash: string;
  winningProvider: string | null;
  requestId: string | null;
}) {
  const requestId = `${HYBRID_INBOUND_DEDUPED_EVENT}:${params.logicalInboundKeyHash}:${params.provider}`;
  const existing = await params.prisma.event.findFirst({
    where: { clientId: params.clientId, eventName: HYBRID_INBOUND_DEDUPED_EVENT, requestId },
    select: { id: true },
  });
  if (existing) return;
  try {
    await params.prisma.event.create({
      data: {
        clientId: params.clientId,
        eventName: HYBRID_INBOUND_DEDUPED_EVENT,
        requestId,
        messageId: params.logicalInboundKeyHash,
        payloadJson: {
          logicalInboundKeyHash: params.logicalInboundKeyHash,
          senderHash: params.senderHash,
          stanzaIdHash: params.stanzaIdHash,
          duplicateProvider: params.provider,
          winningProvider: params.winningProvider,
          sourceRequestId: params.requestId,
        },
      },
    });
  } catch (error) {
    if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === "P2002") return;
    throw error;
  }
}
