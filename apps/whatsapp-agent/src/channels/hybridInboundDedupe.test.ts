import assert from "node:assert/strict";
import test from "node:test";
import { Prisma } from "@prisma/client";
import {
  buildHybridInboundLogicalKey,
  claimHybridInboundLogicalMessage,
  extractUnderlyingWhatsAppStanzaId,
  HYBRID_INBOUND_CLAIM_EVENT,
  HYBRID_INBOUND_COMPLETED_EVENT,
  HYBRID_INBOUND_DEDUPED_EVENT,
  HYBRID_INBOUND_FAILED_RETRYABLE_EVENT,
  HYBRID_INBOUND_INELIGIBLE_EVENT,
  HYBRID_INBOUND_PROVIDER_IO_EVENT,
  HYBRID_INBOUND_RUNTIME_EFFECT_EVENT,
  HYBRID_INBOUND_TAKEOVER_EVENT,
  evaluateHybridInboundAutomationEligibility,
  markHybridInboundLogicalMessageCompleted,
  markHybridInboundLogicalMessageFailedRetryable,
  markHybridInboundProviderIoStarted,
  markHybridInboundRuntimeEffectStarted,
} from "./hybridInboundDedupe.js";

const INCIDENT_SENDER = "558499049614";
const INCIDENT_STANZA_1 = "AC44D70432A205C6B36D137B98A3C5B5";
const INCIDENT_STANZA_2 = "AC38B75487A556EF797A413A3765EB4A";
const INCIDENT_WAMID_1 =
  "wamid.HBgMNTU4NDk5MDQ5NjE0FQIAEhggQUM0NEQ3MDQzMkEyMDVDNkIzNkQxMzdCOThBM0M1QjUA";
const INCIDENT_WAMID_2 =
  "wamid.HBgMNTU4NDk5MDQ5NjE0FQIAEhggQUMzOEI3NTQ4N0E1NTZFRjc5N0E0MTNBMzc2NUVCNEEA";

function buildEventPrismaDouble(events: Array<Record<string, unknown>>) {
  return {
    event: {
      create: async ({ data }: { data: Record<string, unknown> }) => {
        const duplicate = events.find(
          (event) =>
            event.clientId === data.clientId &&
            event.eventName === data.eventName &&
            event.requestId === data.requestId
        );
        if (duplicate) {
          throw new Prisma.PrismaClientKnownRequestError("duplicate", {
            code: "P2002",
            clientVersion: "test",
          });
        }
        const stored = { id: `event_${events.length + 1}`, ...data };
        events.push(stored);
        return { id: stored.id };
      },
      findFirst: async ({ where }: { where: Record<string, unknown> }) =>
        events.find(
          (event) =>
            event.clientId === where.clientId &&
            event.eventName === where.eventName &&
            event.requestId === where.requestId
        ) ?? null,
    },
  };
}

test("extractUnderlyingWhatsAppStanzaId proves shared ids from real sanitized incident patterns", () => {
  assert.equal(
    extractUnderlyingWhatsAppStanzaId({
      provider: "web_session",
      providerMessageId: INCIDENT_STANZA_1,
      senderWaIdCanonical: INCIDENT_SENDER,
    }),
    INCIDENT_STANZA_1
  );
  assert.equal(
    extractUnderlyingWhatsAppStanzaId({
      provider: "meta",
      providerMessageId: INCIDENT_WAMID_1,
      senderWaIdCanonical: INCIDENT_SENDER,
    }),
    INCIDENT_STANZA_1
  );
  assert.equal(
    extractUnderlyingWhatsAppStanzaId({
      provider: "meta",
      providerMessageId: INCIDENT_WAMID_2,
      senderWaIdCanonical: INCIDENT_SENDER,
    }),
    INCIDENT_STANZA_2
  );
});

test("buildHybridInboundLogicalKey is transport independent, tenant scoped and sender scoped", () => {
  const web = buildHybridInboundLogicalKey({
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
  });
  const meta = buildHybridInboundLogicalKey({
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
  });
  const otherTenant = buildHybridInboundLogicalKey({
    clientId: "tenant_b",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
  });
  const otherSender = buildHybridInboundLogicalKey({
    clientId: "tenant_a",
    senderWaIdCanonical: "558499887787",
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
  });

  assert.equal(web?.hash, meta?.hash);
  assert.notEqual(web?.hash, otherTenant?.hash);
  assert.notEqual(web?.hash, otherSender?.hash);
});

test("buildHybridInboundLogicalKey keeps identical text in distinct WhatsApp messages independent", () => {
  const first = buildHybridInboundLogicalKey({
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
  });
  const second = buildHybridInboundLogicalKey({
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_2,
  });

  assert.notEqual(first?.hash, second?.hash);
});

test("buildHybridInboundLogicalKey declines opaque Meta ids instead of guessing", () => {
  assert.equal(
    buildHybridInboundLogicalKey({
      clientId: "tenant_a",
      senderWaIdCanonical: INCIDENT_SENDER,
      provider: "meta",
      providerMessageId: "wamid.opaque-not-base64",
    }),
    null
  );
});

test("claimHybridInboundLogicalMessage atomically suppresses cross-provider duplicate", async () => {
  const events: Array<Record<string, unknown>> = [];
  const prisma = buildEventPrismaDouble(events);

  const first = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
    requestId: "web-request",
  });
  const second = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-request",
  });

  assert.equal(first.claimed, true);
  assert.equal(second.claimed, false);
  assert.equal(second.winningProvider, "web_session");
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_CLAIM_EVENT).length, 1);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_DEDUPED_EVENT).length, 1);
  assert.equal(JSON.stringify(events).includes(INCIDENT_SENDER), false);
});

test("claimHybridInboundLogicalMessage allows independent tenants with same provider ids", async () => {
  const events: Array<Record<string, unknown>> = [];
  const prisma = buildEventPrismaDouble(events);

  const first = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
  });
  const second = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_b",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
  });

  assert.equal(first.claimed, true);
  assert.equal(second.claimed, true);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_CLAIM_EVENT).length, 2);
});

test("pre-effect failure permits a single cross-provider takeover before completion", async () => {
  const events: Array<Record<string, unknown>> = [];
  const prisma = buildEventPrismaDouble(events);

  const first = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
    requestId: "web-request",
  });
  const failed = await markHybridInboundLogicalMessageFailedRetryable({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
    requestId: "web-request",
    reason: "P2002",
    phase: "pre_effect",
  });
  const sameProviderRetry = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
    requestId: "web-retry",
  });
  const crossProviderTakeover = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-request",
  });

  assert.equal(first.claimed, true);
  assert.equal(failed.marked, true);
  assert.equal(sameProviderRetry.claimed, true);
  assert.equal(sameProviderRetry.reason, "retry_same_winner");
  assert.equal(crossProviderTakeover.claimed, true);
  assert.equal(crossProviderTakeover.reason, "takeover_pre_effect");
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_FAILED_RETRYABLE_EVENT).length, 1);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_TAKEOVER_EVENT).length, 1);
});

test("completed logical claim suppresses same-provider retry after recovery succeeds", async () => {
  const events: Array<Record<string, unknown>> = [];
  const prisma = buildEventPrismaDouble(events);

  const first = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-request",
  });
  await markHybridInboundLogicalMessageFailedRetryable({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-request",
    reason: "runtime_error",
    phase: "pre_effect",
  });
  const retryBeforeCompleted = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-retry-before-completed",
  });
  const completed = await markHybridInboundLogicalMessageCompleted({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-request",
  });
  const retryAfterCompleted = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "tenant_a",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    requestId: "meta-retry-after-completed",
  });

  assert.equal(first.claimed, true);
  assert.equal(retryBeforeCompleted.claimed, true);
  assert.equal(retryBeforeCompleted.reason, "retry_same_winner");
  assert.equal(completed.marked, true);
  assert.equal(retryAfterCompleted.claimed, false);
  assert.equal(retryAfterCompleted.winningProvider, "meta");
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_COMPLETED_EVENT).length, 1);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_DEDUPED_EVENT).length, 1);
});

test("eligibility is fail-closed and an ineligible provider never consumes ownership", async () => {
  assert.deepEqual(evaluateHybridInboundAutomationEligibility({
    tenantActive: true,
    channelAccountPresent: true,
    channelEnabled: false,
    runtimeEnabled: false,
    automationEnabled: false,
    outboundEnabled: false,
    providerReady: false,
    identityCompatible: true,
  }), { eligible: false, reason: "channel_disabled" });

  const events: Array<Record<string, unknown>> = [];
  const prisma = buildEventPrismaDouble(events);
  const meta = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "demo",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "meta",
    providerMessageId: INCIDENT_WAMID_1,
    eligibility: { eligible: false, reason: "channel_disabled" },
  });
  const web = await claimHybridInboundLogicalMessage({
    prisma: prisma as never,
    clientId: "demo",
    senderWaIdCanonical: INCIDENT_SENDER,
    provider: "web_session",
    providerMessageId: INCIDENT_STANZA_1,
    eligibility: { eligible: true, reason: "eligible" },
  });

  assert.equal(meta.claimed, false);
  assert.equal(meta.reason, "provider_ineligible");
  assert.equal(web.claimed, true);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_INELIGIBLE_EVENT).length, 1);
  assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_CLAIM_EVENT).length, 1);
});

for (const phase of ["runtime_effect", "provider_io"] as const) {
  test(`cross-provider takeover is fail-closed after ${phase}`, async () => {
    const events: Array<Record<string, unknown>> = [];
    const prisma = buildEventPrismaDouble(events);
    await claimHybridInboundLogicalMessage({
      prisma: prisma as never,
      clientId: "tenant_a",
      senderWaIdCanonical: INCIDENT_SENDER,
      provider: "meta",
      providerMessageId: INCIDENT_WAMID_1,
    });
    if (phase === "runtime_effect") {
      await markHybridInboundRuntimeEffectStarted({
        prisma: prisma as never,
        clientId: "tenant_a",
        senderWaIdCanonical: INCIDENT_SENDER,
        provider: "meta",
        providerMessageId: INCIDENT_WAMID_1,
      });
    } else {
      await markHybridInboundProviderIoStarted({
        prisma: prisma as never,
        clientId: "tenant_a",
        senderWaIdCanonical: INCIDENT_SENDER,
        provider: "meta",
        providerMessageId: INCIDENT_WAMID_1,
      });
    }
    await markHybridInboundLogicalMessageFailedRetryable({
      prisma: prisma as never,
      clientId: "tenant_a",
      senderWaIdCanonical: INCIDENT_SENDER,
      provider: "meta",
      providerMessageId: INCIDENT_WAMID_1,
      phase,
      reason: "synthetic_failure",
    });
    const web = await claimHybridInboundLogicalMessage({
      prisma: prisma as never,
      clientId: "tenant_a",
      senderWaIdCanonical: INCIDENT_SENDER,
      provider: "web_session",
      providerMessageId: INCIDENT_STANZA_1,
    });
    assert.equal(web.claimed, false);
    assert.equal(events.filter((event) => event.eventName === HYBRID_INBOUND_TAKEOVER_EVENT).length, 0);
    assert.equal(events.filter((event) => event.eventName === (phase === "runtime_effect" ? HYBRID_INBOUND_RUNTIME_EFFECT_EVENT : HYBRID_INBOUND_PROVIDER_IO_EVENT)).length, 1);
  });
}
