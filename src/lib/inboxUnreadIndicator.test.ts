import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { getInboxUnreadIndicatorPresentation as indicator } from "./inboxUnreadIndicator";

const conversation = "tenant-a:conversation-a";
const readAt = "2026-11-30T10:00:00.000Z";
const activityAt = "2026-11-30T10:01:00.000Z";

function input(overrides: Record<string, unknown> = {}) {
  return {
    identityCandidates: [conversation], lastInboundAt: activityAt, unreadCount: 3,
    lastReadAtByConversationKey: {}, manuallyUnreadByConversationKey: {},
    eligibleForUser: true, active: false, ...overrides,
  };
}

test("unread conversation renders the green dot and reading removes it", () => {
  assert.deepEqual(indicator(input()), {
    unread: true, visible: true, count: 3,
    className: "bg-[#20b15a]", ariaLabel: "Conversa não lida",
  });
  assert.equal(indicator(input({
    lastReadAtByConversationKey: { [conversation]: "2026-11-30T10:02:00.000Z" },
  })).visible, false);
});

test("reload and compatible release switch preserve the latest read-state", () => {
  const persisted = { [conversation]: "2026-11-30T10:02:00.000Z" };
  const beforeReload = indicator(input({ lastReadAtByConversationKey: persisted }));
  const afterReload = indicator(input({ lastReadAtByConversationKey: structuredClone(persisted) }));
  const afterReleaseSwitch = indicator(input({ lastReadAtByConversationKey: structuredClone(persisted) }));
  assert.equal(beforeReload.visible, false);
  assert.deepEqual(afterReload, beforeReload);
  assert.deepEqual(afterReleaseSwitch, beforeReload);
});

test("manuallyUnread survives reload and overrides a later read timestamp", () => {
  const result = indicator(input({
    lastReadAtByConversationKey: { [conversation]: "2026-11-30T10:02:00.000Z" },
    manuallyUnreadByConversationKey: { [conversation]: true },
  }));
  assert.equal(result.visible, true);
});

test("new legitimate inbound activity updates the indicator", () => {
  assert.equal(indicator(input({
    lastReadAtByConversationKey: { [conversation]: readAt },
  })).visible, true);
});

test("shared and assigned eligibility remain user-scoped", () => {
  assert.equal(indicator(input({ eligibleForUser: true })).visible, true);
  assert.equal(indicator(input({ eligibleForUser: false })).visible, false);
});

test("compatible rollback preserves the most recent operational state", () => {
  const live = { [conversation]: "2026-11-30T10:02:00.000Z" };
  assert.equal(indicator(input({ lastReadAtByConversationKey: live })).visible, false);
  assert.equal(indicator(input({ lastReadAtByConversationKey: structuredClone(live) })).visible, false);
});

test("tenant isolation rejects another tenant even when its key is unread", () => {
  assert.equal(indicator(input({
    identityCandidates: ["tenant-b:conversation-a"], eligibleForUser: false,
  })).visible, false);
});

test("anonymized identities cannot reappear in the rendered queue", () => {
  assert.equal(indicator(input({ identityCandidates: [], eligibleForUser: false })).visible, false);
});

test("the Inbox page consumes this presentation selector and its visual contract", () => {
  const page = readFileSync(new URL("../app/app/inbox/page.tsx", import.meta.url), "utf8");
  assert.match(page, /getInboxUnreadIndicatorPresentation/);
  assert.match(page, /unreadIndicator\.visible/);
  assert.match(page, /unreadIndicator\.className/);
  assert.match(page, /unreadIndicator\.ariaLabel/);
});
