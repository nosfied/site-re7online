type IdentityRow = { id: string; contactId: string | null; lastSeenAt: Date };
type ContactChannelIdentityDelegate = {
  findUnique: unknown;
  create: unknown;
  updateMany: unknown;
};

export class ContactChannelIdentityConflict extends Error {
  constructor() {
    super("contact_channel_identity_contact_conflict");
    this.name = "ContactChannelIdentityConflict";
  }
}

/** Caller must hold the hybrid identity lock shared with anonymization. */
export async function persistWhatsappContactChannelIdentity(params: {
  delegate: ContactChannelIdentityDelegate;
  clientId: string;
  contactId: string | null;
  provider: "meta" | "web_session";
  channelAccountId: string;
  externalUserHash: string;
  externalUserRef: string | null;
  legacyWaId: string | null;
  seenAt: Date;
}) {
  const findUnique = params.delegate.findUnique as (args: { where: Record<string, unknown>; select: Record<string, boolean> }) => Promise<IdentityRow | null>;
  const create = params.delegate.create as (args: { data: Record<string, unknown>; select: { id: true } }) => Promise<{ id: string }>;
  const updateMany = params.delegate.updateMany as (args: { where: Record<string, unknown>; data: Record<string, unknown> }) => Promise<{ count: number }>;
  const unique = { clientId: params.clientId, channel: "whatsapp" as const, provider: params.provider, channelAccountId: params.channelAccountId, externalUserHash: params.externalUserHash };
  const where = { clientId_channel_provider_channelAccountId_externalUserHash: unique };
  let existing = await findUnique({ where, select: { id: true, contactId: true, lastSeenAt: true } });
  if (!existing) {
    try {
      return await create({
        data: { ...unique, contactId: params.contactId, externalUserRef: params.externalUserRef, legacyWaId: params.legacyWaId, firstSeenAt: params.seenAt, lastSeenAt: params.seenAt },
        select: { id: true },
      });
    } catch (error) {
      if (!(error && typeof error === "object" && "code" in error && error.code === "P2002")) throw error;
      existing = await findUnique({ where, select: { id: true, contactId: true, lastSeenAt: true } });
      if (!existing) throw error;
    }
  }
  if (existing.contactId && params.contactId && existing.contactId !== params.contactId) throw new ContactChannelIdentityConflict();
  if (!existing.contactId && params.contactId) {
    const linked = await updateMany({ where: { id: existing.id, contactId: null }, data: { contactId: params.contactId } });
    if (linked.count !== 1) {
      const current = await findUnique({ where, select: { id: true, contactId: true, lastSeenAt: true } });
      if (current?.contactId !== params.contactId) throw new ContactChannelIdentityConflict();
    }
  }
  await updateMany({
    where: { id: existing.id, lastSeenAt: { lte: params.seenAt } },
    data: { externalUserRef: params.externalUserRef, legacyWaId: params.legacyWaId, lastSeenAt: params.seenAt },
  });
  return { id: existing.id };
}
