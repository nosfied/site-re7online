export type InboxUnreadIndicatorInput = {
  identityCandidates: readonly string[];
  lastInboundAt: string | null;
  unreadCount?: number | null;
  lastReadAtByConversationKey: Readonly<Record<string, string>>;
  manuallyUnreadByConversationKey: Readonly<Record<string, boolean>>;
  eligibleForUser: boolean;
  active: boolean;
};

export type InboxUnreadIndicatorPresentation = {
  unread: boolean;
  visible: boolean;
  count: number;
  className: "bg-[#20b15a]";
  ariaLabel: "Conversa não lida";
};

function latestReadAt(input: InboxUnreadIndicatorInput): string | null {
  let latest: string | null = null;
  for (const key of input.identityCandidates) {
    const value = input.lastReadAtByConversationKey[key];
    if (!value) continue;
    if (!latest || Date.parse(value) > Date.parse(latest)) latest = value;
  }
  return latest;
}

/**
 * The single presentation contract for the Inbox green unread dot.
 *
 * It is deliberately pure: releases and compatible rollbacks reuse the live
 * read-state maps; this selector neither restores historical state nor writes
 * storage. Tenant/scope/RBAC eligibility is authenticated by the caller and
 * represented by `eligibleForUser`.
 */
export function getInboxUnreadIndicatorPresentation(
  input: InboxUnreadIndicatorInput
): InboxUnreadIndicatorPresentation {
  const manuallyUnread = input.identityCandidates.some(
    (key) => input.manuallyUnreadByConversationKey[key] === true
  );
  const lastReadAt = latestReadAt(input);
  const activity = input.lastInboundAt ? Date.parse(input.lastInboundAt) : Number.NaN;
  const read = lastReadAt ? Date.parse(lastReadAt) : Number.NaN;
  const activityUnread = Number.isFinite(activity) &&
    (!Number.isFinite(read) || activity > read);
  const unread = input.eligibleForUser && (manuallyUnread || activityUnread);
  const count = unread && Number.isFinite(Number(input.unreadCount)) && Number(input.unreadCount) > 0
    ? Number(input.unreadCount)
    : unread ? 1 : 0;
  return {
    unread,
    visible: unread && !input.active,
    count,
    className: "bg-[#20b15a]",
    ariaLabel: "Conversa não lida",
  };
}
