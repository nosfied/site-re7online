import assert from "node:assert/strict";
import test from "node:test";
import { persistWhatsappContactChannelIdentity } from "./whatsappContactIdentity.js";

test("WhatsApp identity continuity preserves the exact tenant/provider/account/hash tuple", async () => {
  const calls: Array<Record<string, unknown>> = [];
  const delegate = {
    upsert: async (args: Record<string, unknown>) => {
      calls.push(args);
      return { id: "identity-a" };
    },
  };
  const base = {
    delegate,
    clientId: "tenant-a",
    contactId: null,
    provider: "meta" as const,
    channelAccountId: "account-a",
    externalUserHash: "hash-a",
    externalUserRef: null,
    legacyWaId: "5584999999999",
    seenAt: new Date("2032-01-01T10:00:00.000Z"),
  };
  await persistWhatsappContactChannelIdentity(base);
  await persistWhatsappContactChannelIdentity({ ...base, seenAt: new Date("2032-01-01T10:01:00.000Z") });
  assert.equal(calls.length, 2);
  const first = calls[0] as { where: { clientId_channel_provider_channelAccountId_externalUserHash: Record<string, unknown> }; create: Record<string, unknown>; update: Record<string, unknown> };
  assert.deepEqual(first.where.clientId_channel_provider_channelAccountId_externalUserHash, {
    clientId: "tenant-a",
    channel: "whatsapp",
    provider: "meta",
    channelAccountId: "account-a",
    externalUserHash: "hash-a",
  });
  assert.equal(first.create.contactId, null);
  assert.equal("contactId" in first.update, false);
});

test("a proven Web Session contact is linked without changing the channel tuple", async () => {
  let captured: Record<string, unknown> | null = null;
  await persistWhatsappContactChannelIdentity({
    delegate: { upsert: async (args: unknown) => { captured = args as Record<string, unknown>; return { id: "identity-b" }; } },
    clientId: "tenant-b",
    contactId: "contact-b",
    provider: "web_session",
    channelAccountId: "account-b",
    externalUserHash: "hash-b",
    externalUserRef: "5584999999998",
    legacyWaId: "5584999999998",
    seenAt: new Date("2032-01-02T10:00:00.000Z"),
  });
  assert.equal((captured as { create?: Record<string, unknown> } | null)?.create?.contactId, "contact-b");
  assert.equal((captured as { update?: Record<string, unknown> } | null)?.update?.contactId, "contact-b");
});
