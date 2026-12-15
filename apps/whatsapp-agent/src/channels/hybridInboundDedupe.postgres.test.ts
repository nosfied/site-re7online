import assert from "node:assert/strict";
import crypto from "node:crypto";
import test from "node:test";
import { PrismaClient } from "@prisma/client";
import {
  claimHybridInboundLogicalMessage,
  HYBRID_INBOUND_CLAIM_EVENT,
  HYBRID_INBOUND_COMPLETED_EVENT,
  HYBRID_INBOUND_TAKEOVER_EVENT,
  markHybridInboundLogicalMessageCompleted,
  markHybridInboundLogicalMessageFailedRetryable,
  markHybridInboundProviderIoStarted,
  markHybridInboundRuntimeEffectStarted,
} from "./hybridInboundDedupe.js";

const databaseUrl = new URL(process.env.DATABASE_URL ?? "");
assert.equal(databaseUrl.hostname, "127.0.0.1", "hybrid arbitration tests require isolated local PostgreSQL");

const prisma = new PrismaClient();
const sender = "558499049614";
const clientIds: string[] = [];

function ids(index: number) {
  const stanza = `AC${String(index).padStart(30, "0")}`;
  return {
    stanza,
    wamid: `wamid.${Buffer.from(`${sender}-${stanza}`).toString("base64")}`,
  };
}

function claim(clientId: string, provider: "meta" | "web_session", index: number, eligible = true) {
  const messageIds = ids(index);
  return claimHybridInboundLogicalMessage({
    prisma,
    clientId,
    senderWaIdCanonical: sender,
    provider,
    providerMessageId: provider === "meta" ? messageIds.wamid : messageIds.stanza,
    eligibility: eligible ? { eligible: true, reason: "eligible" } : { eligible: false, reason: "channel_disabled" },
  });
}

function processing(clientId: string, provider: "meta" | "web_session", index: number) {
  const messageIds = ids(index);
  return {
    prisma,
    clientId,
    senderWaIdCanonical: sender,
    provider,
    providerMessageId: provider === "meta" ? messageIds.wamid : messageIds.stanza,
  };
}

test.before(async () => {
  for (const name of ["matrix", "tenant-isolation"]) {
    const client = await prisma.client.create({
      data: { clientKey: `hybrid-inbound-${name}-${crypto.randomUUID()}`, name: "Hybrid inbound isolated test", status: "ACTIVE" },
    });
    clientIds.push(client.id);
  }
});

test.after(async () => {
  await prisma.event.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.client.deleteMany({ where: { id: { in: clientIds } } });
  await prisma.$disconnect();
});

test("PostgreSQL arbitration matrix A-J is atomic, tenant-scoped and fail-closed after effects", async () => {
  const clientId = clientIds[0]!;

  // A/B: the first eligible provider owns automation.
  assert.equal((await claim(clientId, "meta", 1)).claimed, true);
  assert.equal((await claim(clientId, "web_session", 1)).claimed, false);
  assert.equal((await claim(clientId, "web_session", 2)).claimed, true);
  assert.equal((await claim(clientId, "meta", 2)).claimed, false);

  // C/D: persistence-capable but policy-ineligible observations never consume ownership.
  assert.equal((await claim(clientId, "meta", 3, false)).claimed, false);
  assert.equal((await claim(clientId, "web_session", 3)).claimed, true);
  assert.equal((await claim(clientId, "web_session", 4, false)).claimed, false);
  assert.equal((await claim(clientId, "meta", 4)).claimed, true);

  // E: only a proven pre-effect failure can transfer ownership once.
  await claim(clientId, "meta", 5);
  await markHybridInboundLogicalMessageFailedRetryable({ ...processing(clientId, "meta", 5), phase: "pre_effect", reason: "synthetic_pre_effect" });
  const takeover = await claim(clientId, "web_session", 5);
  assert.equal(takeover.claimed, true);
  assert.equal(takeover.reason, "takeover_pre_effect");

  // F/G: runtime mutation and provider I/O are terminal fences for cross-provider replay.
  await claim(clientId, "meta", 6);
  await markHybridInboundRuntimeEffectStarted(processing(clientId, "meta", 6));
  await markHybridInboundLogicalMessageFailedRetryable({ ...processing(clientId, "meta", 6), phase: "runtime_effect", reason: "synthetic_runtime" });
  assert.equal((await claim(clientId, "web_session", 6)).claimed, false);
  await claim(clientId, "meta", 7);
  await markHybridInboundProviderIoStarted(processing(clientId, "meta", 7));
  await markHybridInboundLogicalMessageFailedRetryable({ ...processing(clientId, "meta", 7), phase: "provider_io", reason: "synthetic_io" });
  assert.equal((await claim(clientId, "web_session", 7)).claimed, false);

  // H: real concurrent arrivals serialize under the transaction advisory lock.
  const concurrent = await Promise.all([claim(clientId, "meta", 8), claim(clientId, "web_session", 8)]);
  assert.equal(concurrent.filter((result) => result.claimed).length, 1);

  // I: no eligible provider means no automation owner.
  const none = await Promise.all([claim(clientId, "meta", 9, false), claim(clientId, "web_session", 9, false)]);
  assert.equal(none.some((result) => result.claimed), false);

  // J: completion is terminal even if the other provider arrives later.
  await claim(clientId, "meta", 10);
  await markHybridInboundLogicalMessageCompleted({ ...processing(clientId, "meta", 10), reason: "completed" });
  assert.equal((await claim(clientId, "web_session", 10)).claimed, false);

  const otherTenant = clientIds[1]!;
  assert.equal((await claim(otherTenant, "web_session", 1)).claimed, true);
  assert.equal(await prisma.event.count({ where: { clientId, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 9);
  assert.equal(await prisma.event.count({ where: { clientId, eventName: HYBRID_INBOUND_TAKEOVER_EVENT } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 1);
});
