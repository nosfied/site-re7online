type ContactChannelIdentityDelegate = {
  upsert: unknown;
};

type ContactChannelIdentityUpsert = (args: {
    where: { clientId_channel_provider_channelAccountId_externalUserHash: {
      clientId: string;
      channel: "whatsapp";
      provider: "meta" | "web_session";
      channelAccountId: string;
      externalUserHash: string;
    } };
    create: Record<string, unknown>;
    update: Record<string, unknown>;
    select: { id: true };
  }) => Promise<{ id: string }>;

/**
 * Persists the proven WhatsApp channel tuple without inventing a CRM Contact or
 * Lead. A proven Contact may be linked by its id; otherwise the durable channel
 * identity remains independently useful to historical reports.
 */
export function persistWhatsappContactChannelIdentity(params: {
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
  const upsert = params.delegate.upsert as ContactChannelIdentityUpsert;
  return upsert({
    where: {
      clientId_channel_provider_channelAccountId_externalUserHash: {
        clientId: params.clientId,
        channel: "whatsapp",
        provider: params.provider,
        channelAccountId: params.channelAccountId,
        externalUserHash: params.externalUserHash,
      },
    },
    create: {
      clientId: params.clientId,
      contactId: params.contactId,
      channel: "whatsapp",
      provider: params.provider,
      channelAccountId: params.channelAccountId,
      externalUserHash: params.externalUserHash,
      externalUserRef: params.externalUserRef,
      legacyWaId: params.legacyWaId,
      firstSeenAt: params.seenAt,
      lastSeenAt: params.seenAt,
    },
    update: {
      ...(params.contactId ? { contactId: params.contactId } : {}),
      externalUserRef: params.externalUserRef,
      legacyWaId: params.legacyWaId,
      lastSeenAt: params.seenAt,
    },
    select: { id: true },
  });
}
