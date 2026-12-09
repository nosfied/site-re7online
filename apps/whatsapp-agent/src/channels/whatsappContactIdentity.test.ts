import assert from "node:assert/strict";
import test from "node:test";
import { ContactChannelIdentityConflict, persistWhatsappContactChannelIdentity } from "./whatsappContactIdentity.js";

function fixture(initial: Record<string, unknown> | null = null) {
  let row = initial;
  return { read: () => row, delegate: {
    findUnique: async () => row as { id: string; contactId: string | null; lastSeenAt: Date } | null,
    create: async ({ data }: { data: Record<string, unknown> }) => { row = { id: "identity-1", ...data }; return { id: "identity-1" }; },
    updateMany: async ({ where, data }: { where: Record<string, unknown>; data: Record<string, unknown> }) => {
      if (!row || (where.id && where.id !== row.id)) return { count: 0 };
      if (where.contactId === null && row.contactId !== null && row.contactId !== undefined) return { count: 0 };
      const temporal = where.lastSeenAt as { lte?: Date } | undefined;
      if (temporal?.lte && row.lastSeenAt instanceof Date && row.lastSeenAt > temporal.lte) return { count: 0 };
      row = { ...row, ...data }; return { count: 1 };
    },
  } };
}
const base = { clientId: "tenant-a", contactId: null, provider: "meta" as const, channelAccountId: "account-a", externalUserHash: "hash-a", externalUserRef: "ref-new", legacyWaId: "5584999999999", seenAt: new Date("2032-01-01T10:00:00.000Z") };

test("WhatsApp identity creates the exact tenant/provider/account/hash tuple", async () => {
  const f = fixture(); const result = await persistWhatsappContactChannelIdentity({ ...base, delegate: f.delegate });
  assert.equal(result.id, "identity-1"); assert.equal(f.read()?.contactId, null); assert.equal((f.read()?.lastSeenAt as Date).toISOString(), base.seenAt.toISOString());
});
test("delayed identity evidence cannot regress refs or lastSeenAt", async () => {
  const f = fixture({ id: "identity-1", contactId: null, lastSeenAt: new Date("2032-01-01T11:00:00.000Z"), externalUserRef: "ref-current", legacyWaId: "current" });
  await persistWhatsappContactChannelIdentity({ ...base, delegate: f.delegate, seenAt: new Date("2032-01-01T10:00:00.000Z"), externalUserRef: "ref-old", legacyWaId: "old" });
  assert.equal((f.read()?.lastSeenAt as Date).toISOString(), "2032-01-01T11:00:00.000Z"); assert.equal(f.read()?.externalUserRef, "ref-current");
});
test("empty ownership may be filled but divergent Contact reassignment is denied", async () => {
  const f = fixture({ id: "identity-1", contactId: null, lastSeenAt: base.seenAt });
  await persistWhatsappContactChannelIdentity({ ...base, delegate: f.delegate, provider: "web_session", contactId: "contact-a" });
  await assert.rejects(persistWhatsappContactChannelIdentity({ ...base, delegate: f.delegate, provider: "web_session", contactId: "contact-b" }), ContactChannelIdentityConflict);
  assert.equal(f.read()?.contactId, "contact-a");
});
