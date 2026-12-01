import test from "node:test";
import assert from "node:assert/strict";
import {
  buildWebSessionDisconnectAlertEmail,
  closeWebSessionDisconnectAlertIncident,
  notifyWebSessionDisconnectAlert,
  resolveWebSessionDisconnectAlertSmtpSecure,
  setWebSessionDisconnectAlertRetryDelayForTests,
  setWebSessionDisconnectAlertSenderForTests,
  WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS,
  WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS,
} from "./webSessionDisconnectAlerts.js";

type EventRow = {
  id: string;
  clientId: string;
  requestId: string;
  eventName: string;
  payloadJson: Record<string, unknown>;
  createdAt: Date;
};

function createPrismaMock() {
  let now = Date.parse("2026-08-22T15:00:00.000Z");
  const events: EventRow[] = [];
  const tenantConfigs = new Map<string, Record<string, unknown>>([
    ["client-a", { webSessionAlertEmails: ["ops-a@example.test", "invalid", "ops-a@example.test"] }],
    ["client-b", { webSessionAlertEmails: ["ops-b@example.test"] }],
  ]);
  return {
    events,
    tenantConfigs,
    advance(ms: number) {
      now += ms;
    },
    prisma: {
      tenantOperationalConfig: {
        findUnique: async (args: { where: { clientId: string }; select: { config: boolean } }) => ({
          config: tenantConfigs.get(args.where.clientId) ?? null,
        }),
        upsert: async () => {
          throw new Error("unexpected_tenant_operational_config_write");
        },
      },
      event: {
        findMany: async (args: {
          where: {
            clientId: string;
            eventName: { in: string[] };
            payloadJson?: { path: string[]; equals: string };
          };
          orderBy: { createdAt: "desc" };
        }) => events
          .filter((event) => {
            if (event.clientId !== args.where.clientId || !args.where.eventName.in.includes(event.eventName)) return false;
            const filter = args.where.payloadJson;
            if (!filter) return true;
            const value = filter.path.reduce<unknown>((current, key) => (
              current && typeof current === "object" ? (current as Record<string, unknown>)[key] : undefined
            ), event.payloadJson);
            return value === filter.equals;
          })
          .sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime()),
        create: async (args: { data: Omit<EventRow, "id" | "createdAt"> }) => {
          if (events.some((event) =>
            event.clientId === args.data.clientId &&
            event.eventName === args.data.eventName &&
            event.requestId === args.data.requestId
          )) {
            throw Object.assign(new Error("unique_event"), { code: "P2002" });
          }
          const row = {
            id: `event-${events.length + 1}`,
            createdAt: new Date(now + events.length),
            ...args.data,
          };
          events.push(row);
          return row;
        },
      },
      user: {
        findMany: async () => {
          throw new Error("tenant_app_users_must_not_be_alert_recipients");
        },
      },
    },
  };
}

test("web session disconnect alert SMTP secure mode supports Resend TLS ports", () => {
  assert.equal(resolveWebSessionDisconnectAlertSmtpSecure(465), true);
  assert.equal(resolveWebSessionDisconnectAlertSmtpSecure(2465), true);
  assert.equal(resolveWebSessionDisconnectAlertSmtpSecure(587), false);
});

test("web session terminal disconnect alert sends once and dedupes duplicates", async () => {
  const db = createPrismaMock();
  const sent: Array<{ to: string[]; subject: string; text: string; html: string }> = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });

  const first = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    detectedAt: "2026-08-22T15:00:00.000Z",
  });
  const duplicate = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    detectedAt: "2026-08-22T15:00:00.000Z",
  });

  assert.equal(first.sent, true);
  assert.deepEqual(sent[0]?.to, ["ops-a@example.test"]);
  assert.equal(duplicate.sent, false);
  assert.equal(duplicate.reason, "deduped");
  assert.equal(sent.length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.sent").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("web session recoverable alert can be canceled by reconnect before grace", async () => {
  assert.equal(WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS, 180000);
  const db = createPrismaMock();
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });

  await closeWebSessionDisconnectAlertIncident({
    prisma: db.prisma as never,
    clientId: "client-a",
    channelAccountId: "558491955328",
    observedState: "CONNECTED",
  });

  assert.equal(sent.length, 0);
  assert.equal(db.events.length, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("web session recoverable disconnect after grace sends one tenant-scoped alert and closes on reconnect", async () => {
  const db = createPrismaMock();
  const sent: Array<{ to: string[] }> = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });

  const alert = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 408, reasonCode: "baileys_408", classification: "reconnectable" },
    reconnectStatus: "falhou",
  });
  const closed = await closeWebSessionDisconnectAlertIncident({
    prisma: db.prisma as never,
    clientId: "client-a",
    channelAccountId: "558491955328",
    observedState: "CONNECTED",
  });
  db.advance(WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS);
  const second = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 408, reasonCode: "baileys_408", classification: "reconnectable" },
    reconnectStatus: "falhou",
  });

  assert.equal(alert.sent, true);
  assert.equal(closed.closed, true);
  assert.equal(second.sent, true);
  assert.equal(sent.length, 2);
  assert.deepEqual(sent.map((item) => item.to), [["ops-a@example.test"], ["ops-a@example.test"]]);
  assert.equal(JSON.stringify(sent).includes("ops-b@example.test"), false);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("web session disconnect alert skips email when no operational alert recipients are configured", async () => {
  const db = createPrismaMock();
  db.tenantConfigs.set("client-a", {});
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });

  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });

  assert.equal(result.sent, false);
  assert.equal(result.reason, "no_recipients");
  assert.equal(sent.length, 0);
  const skipped = db.events.find((event) => event.eventName === "web_session.disconnect_alert.skipped");
  assert.ok(skipped);
  assert.equal(skipped.payloadJson.reason, "no_web_session_alert_emails");
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("web session retry budget is durably exhausted and sanitized", async () => {
  const db = createPrismaMock();
  const retryDelays: number[] = [];
  setWebSessionDisconnectAlertSenderForTests(async () => {
    throw new Error("Greeting never received token=secret");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async (delayMs) => {
    retryDelays.push(delayMs);
  });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });

  assert.equal(result.sent, false);
  assert.equal(result.reason, "email_retry_exhausted");
  assert.equal(retryDelays.length, WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS - 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.retry_scheduled").length, WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS - 1);
  const failure = db.events.find((event) => event.eventName === "web_session.disconnect_alert.retry_exhausted");
  assert.ok(failure);
  assert.equal(JSON.stringify(failure).includes("token=secret"), false);
  assert.equal(JSON.stringify(failure).includes("token=[REDACTED]"), true);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("web session alert retries greeting timeout and records one successful delivery", async () => {
  const db = createPrismaMock();
  const retryDelays: number[] = [];
  const sent: Array<{ to: string[] }> = [];
  let attempts = 0;
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    attempts += 1;
    if (attempts === 1) {
      throw new Error("Greeting never received");
    }
    sent.push(message);
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async (delayMs) => {
    retryDelays.push(delayMs);
  });

  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });

  assert.equal(result.sent, true);
  assert.equal(result.attempts, 2);
  assert.equal(attempts, 2);
  assert.equal(sent.length, 1);
  assert.deepEqual(retryDelays, [1000]);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 2);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.retry_scheduled").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.sent").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("web session exhausted retry budget survives monitor cycles and process restart", async () => {
  const db = createPrismaMock();
  setWebSessionDisconnectAlertRetryDelayForTests(async () => undefined);
  setWebSessionDisconnectAlertSenderForTests(async () => {
    throw new Error("Greeting never received");
  });

  const failed = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });
  assert.equal(failed.sent, false);
  assert.equal(failed.reason, "email_retry_exhausted");

  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  const afterRestart = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });
  assert.equal(afterRestart.sent, false);
  assert.equal(afterRestart.reason, "deduped");
  assert.equal(sent.length, 0);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 3);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("concurrent observers acquire one durable incident claim", async () => {
  const db = createPrismaMock();
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  const input = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-db-id",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" as const },
    reconnectStatus: "falhou" as const,
    detectedAt: "2026-08-22T15:00:00.000Z",
  };
  const results = await Promise.all([
    notifyWebSessionDisconnectAlert(input),
    notifyWebSessionDisconnectAlert(input),
  ]);
  assert.equal(results.filter((result) => result.sent).length, 1);
  assert.equal(results.filter((result) => !result.sent && result.reason === "email_delivery_ambiguous").length, 1);
  assert.equal(sent.length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.claimed").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("abandoned claim before SMTP admission is recoverable after restart", async () => {
  const db = createPrismaMock();
  const incidentGeneration = "2026-12-01T12:00:00.000Z";
  await db.prisma.event.create({
    data: {
      clientId: "client-a",
      eventName: "web_session.disconnect_alert.claimed",
      requestId: `web-session-alert:account-a:claim:${incidentGeneration}`,
      payloadJson: {
        fingerprint: "web_session_disconnect:client-a:account-a",
        incidentGeneration,
        detectedAt: incidentGeneration,
      },
    },
  });
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: incidentGeneration,
  });
  assert.equal(result.sent, true);
  assert.equal(sends, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.claimed").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("proven retryable failure resumes at attempt two after restart and preserves total budget", async () => {
  const db = createPrismaMock();
  const incidentGeneration = "2026-12-01T12:00:00.000Z";
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    sends += 1;
    throw new Error("Greeting never received");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async () => {
    throw new Error("simulated_process_interruption_after_retryable_outcome");
  });
  const input = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" as const },
    reconnectStatus: "falhou" as const,
    detectedAt: incidentGeneration,
  };
  await assert.rejects(notifyWebSessionDisconnectAlert(input), /simulated_process_interruption/);
  assert.equal(sends, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.failed_retryable").length, 1);

  setWebSessionDisconnectAlertRetryDelayForTests(async () => undefined);
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const resumed = await notifyWebSessionDisconnectAlert(input);
  assert.equal(resumed.sent, true);
  assert.equal(resumed.attempts, 2);
  assert.equal(sends, 2);
  assert.deepEqual(
    db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt")
      .map((event) => event.payloadJson.attempt),
    [1, 2]
  );
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("three proven retryable attempts remain the total budget across repeated restarts", async () => {
  const db = createPrismaMock();
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    sends += 1;
    throw new Error("Greeting never received");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async () => {
    throw new Error("simulated_restart_during_retry_interval");
  });
  const input = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" as const },
    reconnectStatus: "falhou" as const,
    detectedAt: "2026-12-01T12:00:00.000Z",
  };
  await assert.rejects(notifyWebSessionDisconnectAlert(input), /simulated_restart/);
  await assert.rejects(notifyWebSessionDisconnectAlert(input), /simulated_restart/);
  const exhausted = await notifyWebSessionDisconnectAlert(input);
  assert.equal(exhausted.sent, false);
  assert.equal(exhausted.reason, "email_retry_exhausted");
  assert.equal(sends, 3);

  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const afterExhaustion = await notifyWebSessionDisconnectAlert(input);
  assert.equal(afterExhaustion.sent, false);
  assert.equal(afterExhaustion.reason, "deduped");
  assert.equal(sends, 3);
  assert.deepEqual(
    db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt")
      .map((event) => event.payloadJson.attempt),
    [1, 2, 3]
  );
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("ambiguous SMTP result is not retried or reported as delivery", async () => {
  const db = createPrismaMock();
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    sends += 1;
    throw new Error("ETIMEDOUT after DATA");
  });
  const input = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" as const },
    reconnectStatus: "falhou" as const,
    detectedAt: "2026-12-01T12:00:00.000Z",
  };
  const first = await notifyWebSessionDisconnectAlert(input);
  const afterRestart = await notifyWebSessionDisconnectAlert(input);
  assert.equal(first.sent, false);
  assert.equal(first.reason, "email_delivery_ambiguous");
  assert.equal(afterRestart.sent, false);
  assert.equal(afterRestart.reason, "deduped");
  assert.equal(sends, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.delivery_ambiguous").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("attempt admission without a durable outcome is fail-closed as ambiguous", async () => {
  const db = createPrismaMock();
  const incidentGeneration = "2026-12-01T12:00:00.000Z";
  await db.prisma.event.create({
    data: {
      clientId: "client-a",
      eventName: "web_session.disconnect_alert.attempt",
      requestId: `web-session-alert:account-a:attempt:1:${incidentGeneration}`,
      payloadJson: {
        fingerprint: "web_session_disconnect:client-a:account-a",
        incidentGeneration,
        detectedAt: incidentGeneration,
        attempt: 1,
      },
    },
  });
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: incidentGeneration,
  });
  assert.equal(result.sent, false);
  assert.equal(result.reason, "email_delivery_ambiguous");
  assert.equal(sends, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("incident invalidation after claim prevents first SMTP attempt", async () => {
  const db = createPrismaMock();
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: "2026-12-01T12:00:00.000Z",
    revalidateBeforeAttempt: async () => false,
  });
  assert.equal(result.sent, false);
  assert.equal(result.reason, "incident_no_longer_current");
  assert.equal(sends, 0);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.claimed").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 0);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.canceled").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("incident replacement after attempt reservation cancels before SMTP", async () => {
  const db = createPrismaMock();
  let validations = 0;
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: "2026-12-01T12:00:00.000Z",
    revalidateBeforeAttempt: async () => {
      validations += 1;
      return validations === 1;
    },
  });
  assert.equal(result.sent, false);
  assert.equal(result.reason, "incident_no_longer_current");
  assert.equal(sends, 0);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.canceled").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("incident recovery during retry delay prevents the next SMTP attempt", async () => {
  const db = createPrismaMock();
  let current = true;
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    sends += 1;
    throw new Error("Greeting never received");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async () => { current = false; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: "2026-12-01T12:00:00.000Z",
    revalidateBeforeAttempt: async () => current,
  });
  assert.equal(result.sent, false);
  assert.equal(result.reason, "incident_no_longer_current");
  assert.equal(sends, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.failed_retryable").length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("account authority is found beyond 25 newer events from other accounts", async () => {
  const db = createPrismaMock();
  const generation = "2026-12-01T12:00:00.000Z";
  await db.prisma.event.create({
    data: {
      clientId: "client-a",
      eventName: "web_session.disconnect_alert.sent",
      requestId: "target-sent",
      payloadJson: {
        fingerprint: "web_session_disconnect:client-a:account-a",
        incidentGeneration: generation,
        detectedAt: generation,
        attempt: 1,
      },
    },
  });
  for (let index = 0; index < 30; index += 1) {
    await db.prisma.event.create({
      data: {
        clientId: "client-a",
        eventName: "web_session.disconnect_alert.sent",
        requestId: `noise-${index}`,
        payloadJson: {
          fingerprint: `web_session_disconnect:client-a:noise-${index}`,
          incidentGeneration: generation,
          detectedAt: generation,
          attempt: 1,
        },
      },
    });
  }
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    detectedAt: generation,
  });
  assert.equal(result.sent, false);
  assert.equal(result.reason, "deduped");
  assert.equal(sends, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("identical account references remain isolated between tenants", async () => {
  const db = createPrismaMock();
  const sent: string[][] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => { sent.push(message.to); });
  const common = {
    prisma: db.prisma as never,
    clientKey: "tenant",
    tenantName: "Tenant",
    channelAccountId: "account-shared-ref",
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" as const },
    reconnectStatus: "falhou" as const,
    detectedAt: "2026-12-01T12:00:00.000Z",
  };
  const first = await notifyWebSessionDisconnectAlert({ ...common, clientId: "client-a" });
  const second = await notifyWebSessionDisconnectAlert({ ...common, clientId: "client-b" });
  assert.equal(first.sent, true);
  assert.equal(second.sent, true);
  assert.deepEqual(sent, [["ops-a@example.test"], ["ops-b@example.test"]]);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("recoverable and terminal QR alerts have independent durable budgets in one incident", async () => {
  const db = createPrismaMock();
  const sent: Array<{ subject: string }> = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => { sent.push(message); });
  const incidentGeneration = "2026-12-01T12:00:00.000Z";
  const common = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    incidentGeneration,
  };

  const recoverable = await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
  });
  const terminal = await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    revalidateBeforeAttempt: async () => true,
  });
  const repeatedTerminal = await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    revalidateBeforeAttempt: async () => true,
  });

  assert.equal(recoverable.sent, true);
  assert.equal(terminal.sent, true);
  assert.deepEqual(repeatedTerminal, { sent: false, reason: "deduped" });
  assert.equal(sent.length, 2);
  assert.deepEqual(
    db.events.filter((event) => event.eventName === "web_session.disconnect_alert.sent")
      .map((event) => event.payloadJson.alertClass),
    ["recoverable", "terminal_qr"]
  );
  assert.deepEqual(
    db.events.filter((event) => event.eventName === "web_session.disconnect_alert.attempt")
      .map((event) => [event.payloadJson.alertClass, event.payloadJson.attempt]),
    [["recoverable", 1], ["terminal_qr", 1]]
  );
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("historical classless terminal outcome remains deduped after upgrade", async () => {
  const db = createPrismaMock();
  const incidentGeneration = "2026-11-30T12:00:00.000Z";
  await db.prisma.event.create({
    data: {
      clientId: "client-a",
      eventName: "web_session.disconnect_alert.sent",
      requestId: `legacy-terminal:${incidentGeneration}`,
      payloadJson: {
        fingerprint: "web_session_disconnect:client-a:account-a",
        incidentGeneration,
        detectedAt: incidentGeneration,
        observedState: "QR_REQUIRED",
        classification: "qr_required",
        attempt: 1,
      },
    },
  });
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const result = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    incidentGeneration,
  });
  assert.deepEqual(result, { sent: false, reason: "deduped" });
  assert.equal(sends, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("closed or superseded incident generation rejects obsolete terminal callback", async () => {
  const db = createPrismaMock();
  const firstGeneration = "2026-12-01T12:00:00.000Z";
  const secondGeneration = "2026-12-01T13:00:00.000Z";
  let sends = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => { sends += 1; });
  const common = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
  };
  await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    incidentGeneration: firstGeneration,
  });
  await closeWebSessionDisconnectAlertIncident({
    prisma: db.prisma as never,
    clientId: "client-a",
    channelAccountId: "account-a",
    observedState: "CONNECTED",
  });
  await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    incidentGeneration: secondGeneration,
  });
  const stale = await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    incidentGeneration: firstGeneration,
    revalidateBeforeAttempt: async () => true,
  });
  assert.deepEqual(stale, { sent: false, reason: "incident_no_longer_current" });
  assert.equal(sends, 2);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("terminal QR transition cancels a recoverable emission that has not reached SMTP", async () => {
  const db = createPrismaMock();
  const incidentGeneration = "2026-12-01T12:00:00.000Z";
  const sentStates: string[] = [];
  let releaseRevalidation!: () => void;
  const revalidationReleased = new Promise<void>((resolve) => { releaseRevalidation = resolve; });
  let incidentStillRecoverable = true;
  let revalidationStarted!: () => void;
  const reachedRevalidation = new Promise<void>((resolve) => { revalidationStarted = resolve; });
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sentStates.push(message.text.includes("Estado: QR_REQUIRED") ? "QR_REQUIRED" : "RECONNECTING");
  });
  const common = {
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "account-a",
    incidentGeneration,
  };
  const recoverablePromise = notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "RECONNECTING",
    disconnectInfo: { statusCode: 405, reasonCode: "Connection_Failure_405", classification: "reconnectable" },
    reconnectStatus: "falhou",
    revalidateBeforeAttempt: async () => {
      revalidationStarted();
      await revalidationReleased;
      return incidentStillRecoverable;
    },
  });
  await reachedRevalidation;
  incidentStillRecoverable = false;
  const terminal = await notifyWebSessionDisconnectAlert({
    ...common,
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
    revalidateBeforeAttempt: async () => true,
  });
  releaseRevalidation();
  const recoverable = await recoverablePromise;

  assert.equal(terminal.sent, true);
  assert.deepEqual(recoverable, { sent: false, reason: "incident_no_longer_current" });
  assert.deepEqual(sentStates, ["QR_REQUIRED"]);
  assert.equal(db.events.filter((event) =>
    event.eventName === "web_session.disconnect_alert.canceled" &&
    event.payloadJson.alertClass === "recoverable"
  ).length, 1);
  setWebSessionDisconnectAlertSenderForTests(null);
});

test("web session permanent alert failure is not retried and dedupes", async () => {
  const db = createPrismaMock();
  let attempts = 0;
  setWebSessionDisconnectAlertSenderForTests(async () => {
    attempts += 1;
    throw new Error("Invalid login 535");
  });
  setWebSessionDisconnectAlertRetryDelayForTests(async () => {
    throw new Error("permanent_failure_must_not_wait");
  });

  const first = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });
  const duplicate = await notifyWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    clientId: "client-a",
    clientKey: "tenant-a",
    tenantName: "Tenant A",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });

  assert.equal(first.sent, false);
  assert.equal(first.reason, "email_failed_terminal");
  assert.equal(duplicate.sent, false);
  assert.equal(duplicate.reason, "deduped");
  assert.equal(attempts, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.failed_terminal").length, 1);
  assert.equal(db.events.filter((event) => event.eventName === "web_session.disconnect_alert.retry_scheduled").length, 0);
  setWebSessionDisconnectAlertSenderForTests(null);
  setWebSessionDisconnectAlertRetryDelayForTests(null);
});

test("web session disconnect alert email is sanitized", () => {
  const email = buildWebSessionDisconnectAlertEmail({
    tenantName: "Tenant A",
    clientKey: "tenant-a",
    channelAccountId: "558491955328",
    observedState: "QR_REQUIRED",
    detectedAt: "2026-08-22T15:00:00.000Z",
    disconnectInfo: { statusCode: 440, reasonCode: "connectionReplaced", classification: "qr_required" },
    reconnectStatus: "nao disponivel",
  });
  const serialized = JSON.stringify(email);
  assert.equal(serialized.includes("558491955328"), false);
  assert.equal(serialized.includes("****5328"), true);
  assert.equal(serialized.includes("connectionReplaced"), true);
  assert.equal(serialized.includes("QR"), true);
});
