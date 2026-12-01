import test from "node:test";
import assert from "node:assert/strict";
import {
  evaluateWebSessionAvailability,
  runWebSessionAvailabilityMonitorOnce,
  WEB_SESSION_RECONNECT_FREQUENCY_THRESHOLD,
} from "./webSessionAvailabilityMonitor.js";
import {
  closeWebSessionDisconnectAlertIncident,
  setWebSessionDisconnectAlertSenderForTests,
  setWebSessionDisconnectAlertRetryDelayForTests,
  WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS,
} from "./webSessionDisconnectAlerts.js";

type Account = {
  id: string;
  clientId: string;
  channelAccountId: string;
  metadata: unknown;
  client: { clientKey: string };
};

function metadata(params: {
  startedAt?: string | null;
  observedState?: string;
  desiredState?: string;
  reconnectCount?: number;
  lastErrorCode?: string | null;
}) {
  const startedAt = Object.prototype.hasOwnProperty.call(params, "startedAt")
    ? params.startedAt
    : "2026-12-01T12:00:00.000Z";
  return {
    webSession: {
      desiredState: params.desiredState ?? "CONNECTED",
      observedState: params.observedState ?? "RECONNECTING",
      disconnectIncidentStartedAt: startedAt,
      reconnectCount: params.reconnectCount ?? WEB_SESSION_RECONNECT_FREQUENCY_THRESHOLD,
      lastErrorCode: params.lastErrorCode ?? "Connection_Failure_405",
    },
  };
}

function createFixture(accounts: Account[]) {
  let eventCounter = 0;
  const events: Array<{
    id: string;
    clientId: string;
    eventName: string;
    requestId: string;
    payloadJson: Record<string, unknown>;
    createdAt: Date;
  }> = [];
  const prisma = {
    channelAccount: {
      findMany: async () => accounts,
    },
    tenantOperationalConfig: {
      findUnique: async ({ where }: { where: { clientId: string } }) => ({
        config: { webSessionAlertEmails: [`ops-${where.clientId}@example.test`] },
      }),
    },
    event: {
      findMany: async ({ where, take }: {
        where: { clientId: string; eventName: { in: string[] } };
        take: number;
      }) => events
        .filter((event) => event.clientId === where.clientId && where.eventName.in.includes(event.eventName))
        .sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime())
        .slice(0, take),
      create: async ({ data }: { data: Omit<(typeof events)[number], "id" | "createdAt"> }) => {
        eventCounter += 1;
        const row = {
          ...data,
          id: `event-${eventCounter}`,
          createdAt: new Date(Date.parse("2026-12-01T12:03:00.000Z") + eventCounter),
        };
        events.push(row);
        return row;
      },
    },
  };
  return { prisma, events };
}

const accountA = (overrides: Partial<Account> = {}): Account => ({
  id: "account-a",
  clientId: "client-a",
  channelAccountId: "account-a-ref",
  metadata: metadata({}),
  client: { clientKey: "tenant-a" },
  ...overrides,
});

test("availability evaluation keeps business states out and isolates durable incidents", () => {
  const result = evaluateWebSessionAvailability([
    accountA(),
    accountA({ id: "connected", metadata: metadata({ observedState: "CONNECTED" }) }),
    accountA({ id: "admin", metadata: metadata({ desiredState: "DISCONNECTED", observedState: "DISCONNECTED" }) }),
    accountA({ id: "qr", metadata: metadata({ observedState: "QR_REQUIRED" }) }),
    accountA({ id: "legacy", metadata: metadata({ startedAt: null }) }),
  ], Date.parse("2026-12-01T12:03:00.000Z"));
  assert.deepEqual(result.due.map((item) => item.account.id), ["account-a"]);
  assert.equal(result.recurringHandshakeFailureCount, 1);
  assert.equal(result.excessiveReconnectCount, 1);
});

test("durable monitor survives attempts and restart and emits one alert per incident", async () => {
  const accounts = [
    accountA(),
    accountA({
      id: "account-b",
      clientId: "client-a",
      channelAccountId: "account-b-ref",
      metadata: metadata({ reconnectCount: 7 }),
    }),
    accountA({
      id: "account-c",
      clientId: "client-b",
      channelAccountId: "account-c-ref",
      client: { clientKey: "tenant-b" },
      metadata: metadata({ reconnectCount: 9 }),
    }),
  ];
  const fixture = createFixture(accounts);
  const sent: Array<{ to: string[] }> = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });

  const before = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:02:59.999Z"),
  });
  assert.equal(before.due.length, 0);
  assert.equal(sent.length, 0);

  const first = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:03:00.000Z"),
  });
  assert.equal(first.due.length, 3);
  assert.equal(first.tenantCount, 2);
  assert.equal(sent.length, 3);

  const afterRestart = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:04:00.000Z"),
  });
  assert.equal(afterRestart.due.length, 3);
  assert.equal(sent.length, 3);
  assert.deepEqual(sent.map((item) => item.to), [
    ["ops-client-a@example.test"],
    ["ops-client-a@example.test"],
    ["ops-client-b@example.test"],
  ]);
  assert.equal(fixture.events.filter((event) => event.eventName === "web_session.disconnect_alert.sent").length, 3);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("recovery closes the emitted incident and a later durable incident can alert", async () => {
  const accounts = [accountA()];
  const fixture = createFixture(accounts);
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:03:00.000Z"),
  });
  await closeWebSessionDisconnectAlertIncident({
    prisma: fixture.prisma as never,
    clientId: "client-a",
    channelAccountId: "account-a-ref",
    observedState: "CONNECTED",
  });
  accounts[0]!.metadata = metadata({ startedAt: "2026-12-01T13:00:00.000Z" });
  await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T13:03:00.000Z"),
  });
  assert.equal(sent.length, 2);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("SMTP retry failure remains observable without duplicating the incident authority", async () => {
  const fixture = createFixture([accountA()]);
  let attempts = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    attempts += 1;
    throw new Error("Greeting never received");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async () => undefined);
  const result = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:03:00.000Z"),
  });
  assert.equal(attempts, 3);
  assert.equal(result.deliveryFailures, 1);
  assert.equal(fixture.events.filter((event) => event.eventName === "web_session.disconnect_alert.failed_retryable").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("monitor persistence failure is surfaced and never mutates session metadata", async () => {
  const fixture = createFixture([accountA()]);
  fixture.prisma.event.create = async () => {
    throw new Error("event_store_unavailable");
  };
  const before = JSON.stringify((await fixture.prisma.channelAccount.findMany())[0]?.metadata);
  const result = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:03:00.000Z"),
  });
  assert.equal(result.deliveryFailures, 1);
  assert.equal(JSON.stringify((await fixture.prisma.channelAccount.findMany())[0]?.metadata), before);
});

test("grace authority is exactly three minutes", () => {
  assert.equal(WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS, 180_000);
});
