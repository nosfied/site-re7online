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
import { getMetricsSnapshot, resetMetricsForTest } from "../metrics/internalMetrics.js";
import { getInternalAlertSnapshot, resetInternalAlertsForTest } from "../metrics/internalAlertManager.js";
import { extractWebSessionDisconnectInfo, readWebSessionLifecycle } from "./webSessionLifecycle.js";
import { webSessionMetadataPatch } from "./webSessionConnectionRuntime.js";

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
      findUnique: async ({ where }: { where: { id: string } }) => {
        const account = accounts.find((item) => item.id === where.id);
        return account ? { ...account, enabled: true, runtimeEnabled: true } : null;
      },
    },
    tenantOperationalConfig: {
      findUnique: async ({ where }: { where: { clientId: string } }) => ({
        config: { webSessionAlertEmails: [`ops-${where.clientId}@example.test`] },
      }),
    },
    event: {
      findMany: async ({ where }: {
        where: {
          clientId: string;
          eventName: { in: string[] };
          payloadJson?: { path: string[]; equals: string };
        };
      }) => events
        .filter((event) => {
          if (event.clientId !== where.clientId || !where.eventName.in.includes(event.eventName)) return false;
          const filter = where.payloadJson;
          if (!filter) return true;
          const value = filter.path.reduce<unknown>((current, key) => (
            current && typeof current === "object" ? (current as Record<string, unknown>)[key] : undefined
          ), event.payloadJson);
          return value === filter.equals;
        })
        .sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime()),
      create: async ({ data }: { data: Omit<(typeof events)[number], "id" | "createdAt"> }) => {
        if (events.some((event) =>
          event.clientId === data.clientId && event.eventName === data.eventName && event.requestId === data.requestId
        )) {
          throw Object.assign(new Error("unique_event"), { code: "P2002" });
        }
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
    channelAccountId: "account-a",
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

test("SMTP retry exhaustion remains observable and terminal across later cycles", async () => {
  resetMetricsForTest();
  resetInternalAlertsForTest();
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
  assert.equal(fixture.events.filter((event) => event.eventName === "web_session.disconnect_alert.retry_exhausted").length, 1);
  assert.equal(getInternalAlertSnapshot().active.some((alert) => alert.fingerprint === "web_session:alert_delivery:failed"), true);
  const afterRestart = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:04:00.000Z"),
  });
  assert.equal(attempts, 3);
  assert.equal(afterRestart.deliveryFailures, 0);
  assert.deepEqual(getMetricsSnapshot().gauges
    .filter((gauge) => gauge.name === "web_session.availability.alert_delivery_failures")
    .map((gauge) => gauge.value), [0]);
  assert.equal(getInternalAlertSnapshot().active.some((alert) => alert.fingerprint === "web_session:alert_delivery:failed"), false);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("monitor uses immutable account identity and worker closure opens the next incident", async () => {
  const accounts = [accountA({ channelAccountId: "business-reference-different-from-id" })];
  const fixture = createFixture(accounts);
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse("2026-12-01T12:03:00.000Z"),
  });
  const claimed = fixture.events.find((event) => event.eventName === "web_session.disconnect_alert.claimed");
  assert.equal(claimed?.payloadJson.channelAccountId, "account-a");
  await closeWebSessionDisconnectAlertIncident({
    prisma: fixture.prisma as never,
    clientId: "client-a",
    channelAccountId: "account-a",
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

test("stale monitor snapshot cannot alert after worker recovery or administrative disconnect", async () => {
  const accounts = [accountA()];
  const fixture = createFixture(accounts);
  const originalFindUnique = fixture.prisma.channelAccount.findUnique;
  let mode: "connected" | "administrative" | "qr" | "successor" = "connected";
  fixture.prisma.channelAccount.findUnique = async (args: { where: { id: string } }) => {
    const current = await originalFindUnique(args);
    if (!current) return null;
    return {
      ...current,
      metadata: mode === "connected"
        ? metadata({ observedState: "CONNECTED", startedAt: null })
        : mode === "administrative"
          ? metadata({ desiredState: "DISCONNECTED", observedState: "DISCONNECTED", startedAt: null })
          : mode === "qr"
            ? metadata({ observedState: "QR_REQUIRED", startedAt: null })
            : metadata({ startedAt: "2026-12-01T12:02:00.000Z" }),
    };
  };
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:00.000Z") });
  mode = "administrative";
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:15.000Z") });
  mode = "qr";
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:30.000Z") });
  mode = "successor";
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:45.000Z") });
  assert.equal(sent.length, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("producer metrics replace each state and internal alerts resolve before a new incident", async () => {
  resetMetricsForTest();
  resetInternalAlertsForTest();
  const accounts = [
    accountA({ metadata: metadata({ observedState: "CONNECTED", startedAt: null }) }),
    accountA({ id: "account-b", metadata: metadata({ observedState: "CONNECTED", startedAt: null }) }),
    accountA({ id: "account-c", metadata: metadata({ observedState: "CONNECTED", startedAt: null }) }),
    accountA({ id: "account-d", metadata: metadata({ observedState: "CONNECTED", startedAt: null }) }),
  ];
  const fixture = createFixture(accounts);
  setWebSessionDisconnectAlertSenderForTests(async () => undefined);
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T11:59:45.000Z") });
  for (const account of accounts) account.metadata = metadata({});
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:00.000Z") });
  accounts[0]!.metadata = metadata({ observedState: "CONNECTED", startedAt: null });
  accounts[1]!.metadata = metadata({ observedState: "CONNECTED", startedAt: null });
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:15.000Z") });
  for (const account of accounts) account.metadata = metadata({ observedState: "CONNECTED", startedAt: null });
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T12:03:30.000Z") });
  let snapshot = getMetricsSnapshot();
  assert.deepEqual(snapshot.gauges.filter((gauge) => gauge.name === "web_session.availability.prolonged").map((gauge) => gauge.value), [0]);
  assert.equal(getInternalAlertSnapshot().active.some((alert) => alert.fingerprint === "web_session:availability:prolonged"), false);
  accounts[0]!.metadata = metadata({ startedAt: "2026-12-01T13:00:00.000Z", lastErrorCode: "Connection_Failure_405" });
  await runWebSessionAvailabilityMonitorOnce({ prisma: fixture.prisma as never, nowMs: Date.parse("2026-12-01T13:03:00.000Z") });
  snapshot = getMetricsSnapshot();
  assert.deepEqual(snapshot.gauges.filter((gauge) => gauge.name === "web_session.availability.prolonged").map((gauge) => gauge.value), [1]);
  assert.equal(getInternalAlertSnapshot().active.some((alert) => alert.fingerprint === "web_session:handshake:recurring"), true);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("realistic Baileys 405 classification persists into monitor and alert evidence", async () => {
  const disconnect = extractWebSessionDisconnectInfo({
    lastDisconnect: { error: { output: { statusCode: 405 }, message: "Connection Failure" } },
  });
  assert.equal(disconnect.statusCode, 405);
  const persisted = webSessionMetadataPatch(metadata({ startedAt: null }), {
    observedState: "RECONNECTING",
    lastErrorCode: `Connection_Failure_${disconnect.statusCode}`,
    reconnectCount: 3,
  });
  const incidentStartedAt = readWebSessionLifecycle(persisted).disconnectIncidentStartedAt;
  assert.ok(incidentStartedAt);
  const fixture = createFixture([accountA({ metadata: persisted })]);
  setWebSessionDisconnectAlertSenderForTests(async () => undefined);
  const result = await runWebSessionAvailabilityMonitorOnce({
    prisma: fixture.prisma as never,
    nowMs: Date.parse(incidentStartedAt) + WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS,
  });
  assert.equal(result.recurringHandshakeFailureCount, 1);
  const claim = fixture.events.find((event) => event.eventName === "web_session.disconnect_alert.claimed");
  assert.match(String(claim?.payloadJson.reasonCode), /405|connection/i);
  setWebSessionDisconnectAlertSenderForTests(null);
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
