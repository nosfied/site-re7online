import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import {
  extractWebSessionDisconnectInfo,
  readWebSessionLifecycle,
} from "../../whatsapp-agent/src/web-session/webSessionLifecycle.js";
import {
  markWebSessionRuntimeState,
  webSessionMetadataPatch,
} from "../../whatsapp-agent/src/web-session/webSessionConnectionRuntime.js";
import {
  setWebSessionDisconnectAlertSenderForTests,
} from "../../whatsapp-agent/src/web-session/webSessionDisconnectAlerts.js";
import {
  buildWebSessionDisconnectObservabilityPayload,
  buildWebSessionHandoffRealtimePayload,
  buildWebSessionMessageCreatedRealtimePayload,
  buildWebSessionReceiptRealtimePayload,
  connectionOpenTimeoutRuntimeState,
  createWebSessionAttemptTransitionCoordinator,
  createSingleUseWebSessionDisconnectGuard,
  createWebSessionReconnectSchedule,
  getBaileysInboundMediaDescriptor,
  handleWebSessionDisconnectAlert,
  isTransientConnectingState,
  isEligibleWebSessionAccount,
  isWebSessionAccountReconnectEligible,
  initialWebSessionAttemptReconnectCount,
  initializationFailureRuntimeState,
  listEligibleWebSessionAccounts,
  nextWebSessionReconnectCount,
  resolveWebSessionDisconnectRuntimeState,
  resolveWebSessionReconnectEligibility,
  resolveWebSessionSenderJid,
  releaseActiveWebSessionConnectionIfCurrent,
  reconcileActiveWebSessionConnections,
  resolveLiveWebSessionInboundAuthority,
  sendMediaViaActiveWebSession,
  sendTextViaActiveWebSession,
  resolveRecipientViaActiveWebSession,
  setActiveWebSessionConnectionForTesting,
  shouldKeepActiveWebSessionConnection,
} from "./whatsappWebSessionWorker.js";

type AlertEventRow = {
  id: string;
  clientId: string;
  requestId: string;
  eventName: string;
  payloadJson: Record<string, unknown>;
  createdAt: Date;
};

function createTerminalGenerationPrisma(metadata: unknown) {
  let currentMetadata = metadata;
  let now = Date.parse("2026-12-01T18:00:00.000Z");
  const events: AlertEventRow[] = [];
  return {
    events,
    readMetadata: () => currentMetadata,
    prisma: {
      channelAccount: {
        findUnique: async () => ({
          id: "account-a",
          enabled: true,
          runtimeEnabled: true,
          outboundEnabled: true,
          metadata: currentMetadata,
        }),
        update: async (args: { data: { metadata?: unknown } }) => {
          if (args.data.metadata !== undefined) currentMetadata = args.data.metadata;
          return { id: "account-a" };
        },
      },
      tenantOperationalConfig: {
        findUnique: async () => ({ config: { webSessionAlertEmails: ["ops@example.test"] } }),
      },
      event: {
        findMany: async (args: {
          where: {
            clientId: string;
            eventName: { in: string[] };
            payloadJson?: { path: string[]; equals: string };
          };
        }) => events
          .filter((event) => {
            if (event.clientId !== args.where.clientId || !args.where.eventName.in.includes(event.eventName)) {
              return false;
            }
            const filter = args.where.payloadJson;
            if (!filter) return true;
            const value = filter.path.reduce<unknown>((candidate, key) => (
              candidate && typeof candidate === "object"
                ? (candidate as Record<string, unknown>)[key]
                : undefined
            ), event.payloadJson);
            return value === filter.equals;
          })
          .sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime()),
        create: async (args: { data: Omit<AlertEventRow, "id" | "createdAt"> }) => {
          if (events.some((event) =>
            event.clientId === args.data.clientId &&
            event.eventName === args.data.eventName &&
            event.requestId === args.data.requestId
          )) {
            throw Object.assign(new Error("unique_event"), { code: "P2002" });
          }
          const row = {
            id: `event-${events.length + 1}`,
            createdAt: new Date(now++),
            ...args.data,
          };
          events.push(row);
          return row;
        },
      },
    },
  };
}

function account(overrides: Record<string, unknown> = {}) {
  return {
    id: "account-a",
    clientId: "client-a",
    tenantKey: "tenant-a",
    channel: "whatsapp",
    provider: "web_session",
    channelAccountId: "session-a",
    enabled: true,
    runtimeEnabled: true,
    inboundPersistenceEnabled: true,
    automationEnabled: true,
    outboundEnabled: true,
    status: "connected",
    metadata: { webSession: { desiredState: "CONNECTED" } },
    client: {
      id: "client-a",
      clientKey: "tenant-a",
      status: "ACTIVE",
      profile: "business",
      features: { whatsappWebSession: true },
    },
    ...overrides,
  };
}

test("web session worker gates ignore non eligible accounts", () => {
  assert.equal(isEligibleWebSessionAccount(account({ client: { ...account().client, features: {} } }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ client: { ...account().client, status: "INACTIVE" } }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ provider: "meta" }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ channel: "instagram" }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ enabled: false }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ runtimeEnabled: false }) as never), false);
  assert.equal(isEligibleWebSessionAccount(account({ metadata: { webSession: { desiredState: "DISCONNECTED" } } }) as never), false);
});

test("live inbound authority rereads mutable policy fail-closed at the automation boundary", async () => {
  const cases = [
    { name: "disabled before inbound", overrides: { enabled: false }, reason: "channel_disabled", persists: true },
    { name: "disabled immediately after connection", overrides: { outboundEnabled: false }, reason: "outbound_disabled", persists: true },
    { name: "concurrent policy change", overrides: { automationEnabled: false }, reason: "automation_disabled", persists: true },
    {
      name: "inactive tenant",
      overrides: { client: { ...account().client, status: "INACTIVE" } },
      reason: "tenant_inactive",
      persists: true,
    },
    {
      name: "administratively disconnected",
      overrides: {
        runtimeEnabled: false,
        status: "disconnected",
        metadata: { webSession: { desiredState: "DISCONNECTED", observedState: "DISCONNECTED" } },
      },
      reason: "runtime_disabled",
      persists: true,
    },
    {
      name: "provider not connected",
      overrides: { metadata: { webSession: { desiredState: "CONNECTED", observedState: "RECONNECTING" } } },
      reason: "provider_not_ready",
      persists: true,
    },
    {
      name: "persistence without automation",
      overrides: { inboundPersistenceEnabled: true, automationEnabled: false },
      reason: "automation_disabled",
      persists: true,
    },
  ] as const;
  const captured = {
    id: "account-a",
    clientId: "client-a",
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
    enabled: true,
    runtimeEnabled: true,
    inboundPersistenceEnabled: true,
    automationEnabled: true,
    outboundEnabled: true,
    status: "connected",
    clientStatus: "ACTIVE",
    lifecycle: readWebSessionLifecycle({ webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } }),
  };

  for (const candidate of cases) {
    const authority = await resolveLiveWebSessionInboundAuthority({
      capturedAccount: captured,
      prisma: {
        channelAccount: { findUnique: async () => account(candidate.overrides) },
      } as never,
    });
    assert.deepEqual(authority.automationEligibility, { eligible: false, reason: candidate.reason }, candidate.name);
    assert.equal(authority.inboundPersistenceEnabled, candidate.persists, candidate.name);
  }

  const removed = await resolveLiveWebSessionInboundAuthority({
    capturedAccount: captured,
    prisma: { channelAccount: { findUnique: async () => null } } as never,
  });
  assert.deepEqual(removed.automationEligibility, { eligible: false, reason: "channel_account_missing" });
  assert.equal(removed.inboundPersistenceEnabled, false);

  const replacedIdentity = await resolveLiveWebSessionInboundAuthority({
    capturedAccount: captured,
    prisma: {
      channelAccount: { findUnique: async () => account({
        channelAccountId: "different-session",
        metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
      }) },
    } as never,
  });
  assert.deepEqual(replacedIdentity.automationEligibility, { eligible: false, reason: "identity_unproven" });
  assert.equal(replacedIdentity.inboundPersistenceEnabled, false);
});

test("web session worker resolves recipient candidates through active socket lookup", async (t) => {
  const lookedUp: string[][] = [];
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      onWhatsApp: async (...jids) => {
        lookedUp.push(jids);
        return [{ jid: "5584951957784@s.whatsapp.net", exists: true }];
      },
    },
    release: async () => {},
  });
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await resolveRecipientViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    candidates: ["5584951957784", "558451957784"],
    requestId: "resolve-a",
  });

  assert.deepEqual(result, {
    ok: true,
    recipientWaId: "5584951957784",
    resolvedJid: "5584951957784@s.whatsapp.net",
  });
  assert.deepEqual(lookedUp, [["5584951957784@s.whatsapp.net", "558451957784@s.whatsapp.net"]]);
});

test("web session worker blocks ambiguous recipient candidate lookup", async (t) => {
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      onWhatsApp: async () => [
        { jid: "5584951957784@s.whatsapp.net", exists: true },
        { jid: "558451957784@s.whatsapp.net", exists: true },
      ],
    },
    release: async () => {},
  });
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await resolveRecipientViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    candidates: ["5584951957784", "558451957784"],
    requestId: "resolve-b",
  });

  assert.equal(result.ok, false);
  assert.equal(result.ok ? null : result.reason, "ambiguous");
});

test("web session worker finds only future eligible web session account", async () => {
  const prisma = {
    channelAccount: {
      findMany: async () => [
        account(),
        account({ id: "account-meta", provider: "meta" }),
        account({ id: "account-disabled", enabled: false }),
      ],
    },
  };
  const result = await listEligibleWebSessionAccounts(prisma as never);
  assert.equal(result.length, 1);
  assert.equal(result[0]?.tenantKey, "tenant-a");
  assert.equal(result[0]?.channelAccountId, "session-a");
});

test("web session reconnect schedule grows per account and respects the existing finite cap", () => {
  const nowMs = Date.parse("2026-11-30T12:00:00.000Z");
  const first = createWebSessionReconnectSchedule({ reconnectCount: 0, nowMs, random: () => 0.5 });
  const second = createWebSessionReconnectSchedule({ reconnectCount: 1, nowMs, random: () => 0.5 });
  const third = createWebSessionReconnectSchedule({ reconnectCount: 2, nowMs, random: () => 0.5 });
  const historical = createWebSessionReconnectSchedule({ reconnectCount: 825, nowMs, random: () => 0.5 });

  assert.deepEqual(first, {
    reconnectCount: 1,
    delayMs: 15_000,
    nextReconnectAt: "2026-11-30T12:00:15.000Z",
  });
  assert.equal(second.delayMs, 30_000);
  assert.equal(third.delayMs, 60_000);
  assert.equal(historical.delayMs, 60_000);
  assert.equal(historical.reconnectCount, 826);
  assert.equal(nextWebSessionReconnectCount(1000), 1000);
});

test("web session disconnect callbacks are claimed once per socket lifecycle", () => {
  const claim = createSingleUseWebSessionDisconnectGuard();
  assert.equal(claim(), true);
  assert.equal(claim(), false);
  assert.equal(claim(), false);
});

test("web session real attempt coordinator resets a high counter before the same socket disconnects", async () => {
  let metadata: unknown = {
    webSession: {
      desiredState: "CONNECTED",
      observedState: "RECONNECTING",
      reconnectCount: 401,
      nextReconnectAt: "2026-11-30T11:59:00.000Z",
    },
  };
  const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 401 });

  assert.equal(await transitions.validate({
    effect: async () => {
      metadata = webSessionMetadataPatch(metadata, {
        observedState: "CONNECTED",
      });
      return "CONNECTED";
    },
  }), true);
  assert.equal(readWebSessionLifecycle(metadata).reconnectCount, 0);
  assert.equal(readWebSessionLifecycle(metadata).nextReconnectAt, null);

  assert.equal(await transitions.disconnect({
    classification: "reconnectable",
    stillRequested: true,
    nowMs: Date.parse("2026-11-30T12:00:00.000Z"),
    random: () => 0.5,
    effect: async (runtimeState) => {
      metadata = webSessionMetadataPatch(metadata, runtimeState);
    },
  }), true);
  const firstFailure = readWebSessionLifecycle(metadata);
  assert.equal(firstFailure.reconnectCount, 1);
  assert.equal(firstFailure.nextReconnectAt, "2026-11-30T12:00:15.000Z");

  const nextAttempt = createWebSessionAttemptTransitionCoordinator({ reconnectCount: firstFailure.reconnectCount });
  assert.equal(await nextAttempt.disconnect({
    classification: "reconnectable",
    stillRequested: true,
    nowMs: Date.parse("2026-11-30T12:01:00.000Z"),
    random: () => 0.5,
    effect: async (runtimeState) => {
      metadata = webSessionMetadataPatch(metadata, runtimeState);
    },
  }), true);
  const secondFailure = readWebSessionLifecycle(metadata);
  assert.equal(secondFailure.reconnectCount, 2);
  assert.equal(secondFailure.nextReconnectAt, "2026-11-30T12:01:30.000Z");
});

test("web session real socket lifecycle replaces a closed snapshot generation before terminal SMTP", async (t) => {
  const incidentA = "2026-12-01T17:00:00.000Z";
  const staleAttemptMetadata = {
    webSession: {
      desiredState: "CONNECTED",
      observedState: "RECONNECTING",
      disconnectIncidentStartedAt: incidentA,
      reconnectCount: 1,
    },
  };
  const db = createTerminalGenerationPrisma(staleAttemptMetadata);
  const sent: string[] = [];
  setWebSessionDisconnectAlertSenderForTests(async ({ subject }) => { sent.push(subject); });
  t.after(() => setWebSessionDisconnectAlertSenderForTests(null));

  const staleSocketAccount = account({ metadata: staleAttemptMetadata }) as never;
  const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 1 });
  assert.equal(await transitions.validate({
    effect: async () => {
      await markWebSessionRuntimeState({
        prisma: db.prisma as never,
        accountId: "account-a",
        observedState: "CONNECTED",
        status: "connected",
      });
      return "CONNECTED";
    },
  }), true);
  assert.equal(readWebSessionLifecycle(db.readMetadata()).disconnectIncidentStartedAt, null);

  let incidentB: string | null = null;
  let terminalResult: Awaited<ReturnType<typeof handleWebSessionDisconnectAlert>> = undefined;
  assert.equal(await transitions.disconnect({
    classification: "qr_required",
    stillRequested: true,
    effect: async (runtimeState) => {
      const persisted = await markWebSessionRuntimeState({
        prisma: db.prisma as never,
        accountId: "account-a",
        observedState: runtimeState.observedState,
        status: runtimeState.status,
        errorCode: runtimeState.errorCode,
        reconnectCount: runtimeState.reconnectCount,
        nextReconnectAt: runtimeState.nextReconnectAt,
      });
      incidentB = persisted?.disconnectIncidentStartedAt ?? null;
      assert.ok(incidentB);
      terminalResult = await handleWebSessionDisconnectAlert({
        prisma: db.prisma as never,
        account: staleSocketAccount,
        disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
        runtimeState,
        incidentGeneration: incidentB,
      });
    },
  }), true);

  assert.ok(incidentB);
  assert.notEqual(incidentB, incidentA);
  assert.equal(readWebSessionLifecycle(db.readMetadata()).disconnectIncidentStartedAt, incidentB);
  assert.equal(sent.length, 1);
  assert.deepEqual(terminalResult, { sent: true, recipients: 1, attempts: 1 });

  const terminalState = resolveWebSessionDisconnectRuntimeState({
    classification: "qr_required",
    stillRequested: true,
    reconnectCount: 0,
  });
  const obsolete = await handleWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    account: staleSocketAccount,
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    runtimeState: terminalState,
    incidentGeneration: incidentA,
  });
  const repeatedAfterRestart = await handleWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    account: staleSocketAccount,
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    runtimeState: terminalState,
    incidentGeneration: incidentB,
  });
  assert.deepEqual(obsolete, { sent: false, reason: "incident_no_longer_current" });
  assert.deepEqual(repeatedAfterRestart, { sent: false, reason: "deduped" });
  assert.equal(sent.length, 1);
});

test("web session terminal generation survives escalation and is invalidated by recovery before SMTP", async (t) => {
  const incidentA = "2026-12-01T17:00:00.000Z";
  const db = createTerminalGenerationPrisma({
    webSession: {
      desiredState: "CONNECTED",
      observedState: "RECONNECTING",
      disconnectIncidentStartedAt: incidentA,
    },
  });
  const sent: string[] = [];
  setWebSessionDisconnectAlertSenderForTests(async ({ subject }) => { sent.push(subject); });
  t.after(() => setWebSessionDisconnectAlertSenderForTests(null));

  const escalated = await markWebSessionRuntimeState({
    prisma: db.prisma as never,
    accountId: "account-a",
    observedState: "QR_REQUIRED",
    status: "disconnected",
    errorCode: "qr_required",
  });
  assert.equal(escalated?.disconnectIncidentStartedAt, incidentA);

  await markWebSessionRuntimeState({
    prisma: db.prisma as never,
    accountId: "account-a",
    observedState: "CONNECTED",
    status: "connected",
  });
  const terminalState = resolveWebSessionDisconnectRuntimeState({
    classification: "qr_required",
    stillRequested: true,
    reconnectCount: 0,
  });
  const recoveredBeforeSmtp = await handleWebSessionDisconnectAlert({
    prisma: db.prisma as never,
    account: account({ metadata: db.readMetadata() }) as never,
    disconnectInfo: { statusCode: 401, reasonCode: "loggedOut", classification: "qr_required" },
    runtimeState: terminalState,
    incidentGeneration: incidentA,
  });
  assert.deepEqual(recoveredBeforeSmtp, { sent: false, reason: "incident_no_longer_current" });
  assert.equal(sent.length, 0);

  const successor = await markWebSessionRuntimeState({
    prisma: db.prisma as never,
    accountId: "account-a",
    observedState: "QR_REQUIRED",
    status: "disconnected",
    errorCode: "qr_required",
  });
  assert.ok(successor?.disconnectIncidentStartedAt);
  assert.notEqual(successor?.disconnectIncidentStartedAt, incidentA);
});

test("web session real attempt coordinator serializes timeout and disconnect into one terminal transition", async () => {
  let releaseTimeout!: () => void;
  const timeoutBlocked = new Promise<void>((resolve) => { releaseTimeout = resolve; });
  const writes: string[] = [];
  const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 7 });

  const timeout = transitions.timeout({
    nowMs: Date.parse("2026-11-30T12:00:00.000Z"),
    random: () => 0.5,
    effect: async (runtimeState) => {
      writes.push(`timeout:${runtimeState.reconnectCount}:${runtimeState.nextReconnectAt}`);
      await timeoutBlocked;
    },
  });
  const disconnect = transitions.disconnect({
    classification: "reconnectable",
    stillRequested: true,
    effect: async () => { writes.push("disconnect"); },
  });
  releaseTimeout();

  assert.equal(await timeout, true);
  assert.equal(await disconnect, false);
  assert.deepEqual(writes, ["timeout:8:2026-11-30T12:01:00.000Z"]);
  assert.deepEqual(transitions.snapshot(), { phase: "TERMINATED", reconnectCount: 8 });
});

test("web session real attempt coordinator orders CONNECTED persistence before a concurrent disconnect", async () => {
  let releaseConnected!: () => void;
  const connectedBlocked = new Promise<void>((resolve) => { releaseConnected = resolve; });
  const writes: string[] = [];
  const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 825 });
  const connected = transitions.validate({
    effect: async () => {
      writes.push("validation:auth-save");
      await connectedBlocked;
      writes.push("validation:identity-reconcile");
      writes.push("connected:0");
      return "CONNECTED";
    },
  });
  const disconnected = transitions.disconnect({
    classification: "reconnectable",
    stillRequested: true,
    nowMs: Date.parse("2026-11-30T12:00:00.000Z"),
    random: () => 0.5,
    effect: async (runtimeState) => {
      writes.push(`disconnected:${runtimeState.reconnectCount}:${runtimeState.nextReconnectAt}`);
    },
  });
  releaseConnected();

  assert.equal(await connected, true);
  assert.equal(await disconnected, true);
  assert.deepEqual(writes, [
    "validation:auth-save",
    "validation:identity-reconcile",
    "connected:0",
    "disconnected:1:2026-11-30T12:00:15.000Z",
  ]);
});

test("web session validation owns auth persistence and identity reconciliation until its linearized outcome", async () => {
  let releaseSave!: () => void;
  const saveBlocked = new Promise<void>((resolve) => { releaseSave = resolve; });
  const effects: string[] = [];
  const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 9 });

  const validation = transitions.validate({
    effect: async () => {
      effects.push("auth.save:start");
      await saveBlocked;
      effects.push("auth.save:done");
      effects.push("identity:reconciled");
      return "CONNECTED";
    },
  });
  const administrativeStop = transitions.disconnect({
    classification: "terminal_manual",
    stillRequested: false,
    effect: async () => { effects.push("administrative:disconnected"); },
  });
  releaseSave();

  assert.equal(await validation, true);
  assert.equal(await administrativeStop, true);
  assert.deepEqual(effects, [
    "auth.save:start",
    "auth.save:done",
    "identity:reconciled",
    "administrative:disconnected",
  ]);
  assert.deepEqual(transitions.snapshot(), { phase: "TERMINATED", reconnectCount: 0 });
});

test("web session terminal effect failures always release ownership and cannot retain TERMINATING", async () => {
  for (const kind of ["timeout", "disconnect", "terminalFailure", "validation"] as const) {
    const transitions = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 2 });
    const cleanup: string[] = [];
    const failure = new Error(`${kind}_effect_failed`);
    let operation: Promise<boolean>;
    if (kind === "timeout") {
      operation = transitions.timeout({
        effect: async () => { throw failure; },
        cleanup: async () => { cleanup.push(kind); },
      });
    } else if (kind === "disconnect") {
      operation = transitions.disconnect({
        classification: "reconnectable",
        stillRequested: true,
        effect: async () => { throw failure; },
        cleanup: async () => { cleanup.push(kind); },
      });
    } else if (kind === "terminalFailure") {
      operation = transitions.terminalFailure({
        effect: async () => { throw failure; },
        cleanup: async () => { cleanup.push(kind); },
      });
    } else {
      operation = transitions.validate({
        effect: async () => { throw failure; },
        cleanup: async () => { cleanup.push(kind); },
      });
    }

    await assert.rejects(operation, failure);
    assert.deepEqual(cleanup, [kind]);
    assert.equal(transitions.snapshot().phase, "TERMINATED");
    assert.equal(await transitions.terminalFailure({ effect: async () => undefined }), false);
  }
});

test("web session terminal transitions preserve admin disconnect, QR_REQUIRED and initialization ERROR", async () => {
  const admin = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 5 });
  let adminState: ReturnType<typeof resolveWebSessionDisconnectRuntimeState> | null = null;
  assert.equal(await admin.disconnect({
    classification: "terminal_manual",
    stillRequested: false,
    effect: async (runtimeState) => { adminState = runtimeState; },
  }), true);
  const resolvedAdminState = adminState as unknown as ReturnType<typeof resolveWebSessionDisconnectRuntimeState>;
  assert.equal(resolvedAdminState.observedState, "DISCONNECTED");
  assert.equal(resolvedAdminState.nextReconnectAt, null);

  const qr = createWebSessionAttemptTransitionCoordinator({ reconnectCount: 6 });
  let qrState: ReturnType<typeof resolveWebSessionDisconnectRuntimeState> | null = null;
  assert.equal(await qr.disconnect({
    classification: "qr_required",
    stillRequested: true,
    effect: async (runtimeState) => { qrState = runtimeState; },
  }), true);
  const resolvedQrState = qrState as unknown as ReturnType<typeof resolveWebSessionDisconnectRuntimeState>;
  assert.equal(resolvedQrState.observedState, "QR_REQUIRED");
  assert.equal(resolvedQrState.reconnectCount, 6);

  assert.deepEqual(initializationFailureRuntimeState(new Error("baileys_socket_factory_unavailable")), {
    observedState: "ERROR",
    status: "error",
    errorCode: "baileys_socket_factory_unavailable",
    nextReconnectAt: null,
  });
});

test("worker-only promotion accepts A+B metadata and keeps ED74 rollback metadata compatible", () => {
  const historical = readWebSessionLifecycle({
    webSession: {
      desiredState: "CONNECTED",
      observedState: "CONNECTING",
      reconnectCount: 825,
    },
  });
  assert.equal(historical.nextReconnectAt, null);
  assert.equal(initialWebSessionAttemptReconnectCount(historical), 0);

  const candidateMetadata = webSessionMetadataPatch({
    webSession: {
      desiredState: "CONNECTED",
      observedState: "RECONNECTING",
      reconnectCount: 2,
      legacyField: "preserved",
    },
  }, {
    observedState: "RECONNECTING",
    reconnectCount: 3,
    nextReconnectAt: "2026-11-30T12:01:00.000Z",
  }) as Record<string, unknown>;
  const webSession = candidateMetadata.webSession as Record<string, unknown>;
  assert.equal(webSession.legacyField, "preserved");
  assert.equal(readWebSessionLifecycle(candidateMetadata).nextReconnectAt, "2026-11-30T12:01:00.000Z");
  assert.equal(webSession.desiredState, "CONNECTED");
});

test("obsolete terminal cleanup cannot release or remove a successor socket attempt", async (t) => {
  const released: string[] = [];
  const obsolete = {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: 1,
    release: async () => { released.push("obsolete"); },
  };
  const successor = {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: 2,
    release: async () => { released.push("successor"); },
  };
  setActiveWebSessionConnectionForTesting("account-a", successor);
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));

  assert.equal(await releaseActiveWebSessionConnectionIfCurrent("account-a", obsolete), false);
  assert.deepEqual(released, []);
  assert.equal(await releaseActiveWebSessionConnectionIfCurrent("account-a", successor), true);
  assert.deepEqual(released, ["successor"]);
});

test("active reconciliation delegates stale and administrative endings to the same attempt coordinator", async (t) => {
  const stops: string[] = [];
  const active = {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: 0,
    stop: async (reason: "stale_connecting" | "administrative") => { stops.push(reason); },
    release: async () => { throw new Error("reconciliation_must_not_release_outside_attempt"); },
  };
  setActiveWebSessionConnectionForTesting("account-a", active);
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));
  const prisma = {
    channelAccount: {
      findMany: async () => [account({
        metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTING" } },
      })],
    },
  };
  await reconcileActiveWebSessionConnections(prisma as never);
  assert.deepEqual(stops, ["stale_connecting"]);

  stops.length = 0;
  const administrativePrisma = {
    channelAccount: {
      findMany: async () => [account({
        runtimeEnabled: false,
        status: "disconnected",
        metadata: { webSession: { desiredState: "DISCONNECTED", observedState: "DISCONNECTED" } },
      })],
    },
  };
  await reconcileActiveWebSessionConnections(administrativePrisma as never);
  assert.deepEqual(stops, ["administrative"]);
});

test("web session reconnect eligibility is tenant/account scoped and keeps a persisted deadline stable", () => {
  const accountA = readWebSessionLifecycle({ webSession: {
    observedState: "RECONNECTING",
    reconnectCount: 2,
    lastDisconnectedAt: "2026-11-30T12:00:00.000Z",
    nextReconnectAt: "2026-11-30T12:00:30.000Z",
  } });
  const accountB = readWebSessionLifecycle({ webSession: {
    observedState: "RECONNECTING",
    reconnectCount: 1,
    lastDisconnectedAt: "2026-11-30T11:59:00.000Z",
    nextReconnectAt: "2026-11-30T11:59:15.000Z",
  } });

  const before = resolveWebSessionReconnectEligibility({
    lifecycle: accountA,
    nowMs: Date.parse("2026-11-30T12:00:29.999Z"),
  });
  const after = resolveWebSessionReconnectEligibility({
    lifecycle: accountA,
    nowMs: Date.parse("2026-11-30T12:00:30.000Z"),
  });
  const independent = resolveWebSessionReconnectEligibility({
    lifecycle: accountB,
    nowMs: Date.parse("2026-11-30T12:00:00.000Z"),
  });

  assert.deepEqual(before, { eligible: false, nextReconnectAt: "2026-11-30T12:00:30.000Z" });
  assert.deepEqual(after, { eligible: true, nextReconnectAt: "2026-11-30T12:00:30.000Z" });
  assert.equal(independent.eligible, true);

  const sameTenantBlocked = { id: "account-a", tenantKey: "tenant-a", lifecycle: accountA };
  const sameTenantReady = { id: "account-b", tenantKey: "tenant-a", lifecycle: accountB };
  const otherTenantReady = { id: "account-c", tenantKey: "tenant-b", lifecycle: accountB };
  const nowMs = Date.parse("2026-11-30T12:00:00.000Z");
  assert.equal(isWebSessionAccountReconnectEligible(sameTenantBlocked as never, nowMs), false);
  assert.equal(isWebSessionAccountReconnectEligible(sameTenantReady as never, nowMs), true);
  assert.equal(isWebSessionAccountReconnectEligible(otherTenantReady as never, nowMs), true);
});

test("web session worker restart honors historical reconnect metadata without extending cooldown", () => {
  const lifecycle = readWebSessionLifecycle({ webSession: {
    observedState: "RECONNECTING",
    reconnectCount: 825,
    lastDisconnectedAt: "2026-11-30T12:00:00.000Z",
  } });
  const before = resolveWebSessionReconnectEligibility({
    lifecycle,
    nowMs: Date.parse("2026-11-30T12:00:59.999Z"),
  });
  const after = resolveWebSessionReconnectEligibility({
    lifecycle,
    nowMs: Date.parse("2026-11-30T12:01:00.000Z"),
  });
  assert.deepEqual(before, { eligible: false, nextReconnectAt: "2026-11-30T12:01:00.000Z" });
  assert.equal(after.eligible, true);
});

test("web session worker stops active connection when admin requests disconnect", () => {
  assert.equal(shouldKeepActiveWebSessionConnection(account() as never), true);
  assert.equal(
    shouldKeepActiveWebSessionConnection(account({
      runtimeEnabled: false,
      status: "disconnected",
      metadata: { webSession: { desiredState: "DISCONNECTED", observedState: "DISCONNECTED" } },
    }) as never),
    false
  );
  assert.equal(
    shouldKeepActiveWebSessionConnection(account({
      metadata: { webSession: { desiredState: "DISCONNECTED", observedState: "DISCONNECTED" } },
    }) as never),
    false
  );
});

test("web session worker identifies only transient active connection states", () => {
  assert.equal(isTransientConnectingState(account({
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTING" } },
  }) as never), true);
  assert.equal(isTransientConnectingState(account({
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "RECONNECTING" } },
  }) as never), true);
  assert.equal(isTransientConnectingState(account({
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "QR_REQUIRED" } },
  }) as never), false);
  assert.equal(isTransientConnectingState(account({
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
  }) as never), false);
});

test("web session worker builds receipt realtime payload without message content", () => {
  const payload = buildWebSessionReceiptRealtimePayload({
    clientId: "client-a",
    messageId: "web.session.send.1",
    externalMessageId: "baileys-ext-1",
    waId: "5584999997784",
    waIdCanonical: "55849999997784",
    status: "read",
    updatedAt: "2026-08-12T12:00:00.000Z",
  });

  assert.deepEqual(payload, {
    clientId: "client-a",
    messageId: "web.session.send.1",
    externalMessageId: "baileys-ext-1",
    waId: "5584999997784",
    waIdCanonical: "55849999997784",
    status: "READ",
    updatedAt: "2026-08-12T12:00:00.000Z",
  });
  assert.equal("bodyText" in payload, false);
  assert.equal("rawPayload" in payload, false);
  assert.equal("token" in payload, false);
});

test("web session worker builds sanitized handoff realtime payload", () => {
  const payload = buildWebSessionHandoffRealtimePayload({
    type: "conversation.handoff.updated",
    clientId: "client-a",
    waId: "5584999997784",
    waIdCanonical: "55849999997784",
    mode: "HUMAN",
    handoffStatus: "active",
    assignedUserId: null,
    departmentId: "department-a",
    updatedAt: "2026-08-18T12:00:00.000Z",
    notificationMessage: {
      messageId: "web.session.inbound.1",
      type: "TEXT",
      bodyText: "Quero atendimento",
      createdAt: "2026-08-18T12:00:00.000Z",
    },
  });

  assert.equal(payload.handoffStatus, "active");
  assert.equal(payload.departmentId, "department-a");
  assert.equal(payload.notificationMessage?.messageId, "web.session.inbound.1");
  assert.equal("rawPayload" in payload, false);
  assert.equal("token" in payload, false);
  assert.equal("senderJid" in payload, false);
});

test("web session worker builds sanitized message created realtime payload", () => {
  const payload = buildWebSessionMessageCreatedRealtimePayload({
    type: "message.created",
    clientId: "client-a",
    waId: "5584999997784",
    waIdCanonical: "55849999997784",
    mode: "HUMAN",
    handoffStatus: "active",
    humanInboxVisible: true,
    assignedUserId: "user-a",
    departmentId: "department-a",
    protocol: "CVT-ABC123",
    cycleId: "cycle-a",
    message: {
      inboxVisibility: "human_timeline",
      protocol: "CVT-ABC123",
      cycleId: "cycle-a",
      internalMessageId: "inbound-a",
      messageKind: "inbound",
      direction: "INBOUND",
      type: "TEXT",
      status: "RECEIVED",
      intent: null,
      bodyText: "Ola",
      templateName: null,
      templateLang: null,
      requestId: "request-a",
      messageId: "web.session.inbound.1",
      metaMessageId: null,
      errorBody: null,
      createdAt: "2026-08-18T12:00:00.000Z",
      replyTo: null,
    },
  });

  assert.equal(payload.clientId, "client-a");
  assert.equal(payload.message.messageId, "web.session.inbound.1");
  assert.equal(payload.message.direction, "INBOUND");
  assert.equal("rawPayload" in payload, false);
  assert.equal("token" in payload, false);
  assert.equal("senderJid" in payload, false);
});

test("web session worker keeps connection timeout retryable with a durable cooldown", () => {
  const timeoutState = connectionOpenTimeoutRuntimeState({
    reconnectCount: 2,
    nowMs: Date.parse("2026-11-30T12:00:00.000Z"),
    random: () => 0.5,
  });
  assert.equal(timeoutState.observedState, "RECONNECTING");
  assert.equal(timeoutState.status, "pending");
  assert.equal(timeoutState.errorCode, "connection_open_timeout");
  assert.equal(timeoutState.reconnectCount, 3);
  assert.equal(timeoutState.nextReconnectAt, "2026-11-30T12:01:00.000Z");
  assert.equal(
    isEligibleWebSessionAccount(account({
      status: timeoutState.status,
      metadata: {
        webSession: {
          desiredState: "CONNECTED",
          observedState: timeoutState.observedState,
          lastErrorCode: timeoutState.errorCode,
        },
      },
    }) as never),
    true
  );
});

test("web session worker keeps internal socket close retryable while connect is requested", () => {
  const runtimeState = resolveWebSessionDisconnectRuntimeState({
    classification: "terminal_manual",
    stillRequested: true,
    reconnectCount: 2,
  });
  assert.equal(runtimeState.observedState, "RECONNECTING");
  assert.equal(runtimeState.status, "pending");
  assert.equal(runtimeState.errorCode, "terminal_manual");
  assert.equal(runtimeState.eventName, "whatsapp.web_session.reconnecting");
  assert.equal(runtimeState.eventReason, "internal_socket_closed");
  assert.equal(runtimeState.reconnectCount, 3);
  assert.equal(nextWebSessionReconnectCount(0), 1);
});

test("web session worker only requires QR for proven auth loss", () => {
  const loggedOut = resolveWebSessionDisconnectRuntimeState({
    classification: "qr_required",
    stillRequested: true,
    reconnectCount: 4,
  });
  assert.equal(loggedOut.observedState, "QR_REQUIRED");
  assert.equal(loggedOut.nextReconnectAt, null);
  assert.equal(loggedOut.status, "disconnected");
  assert.equal(loggedOut.reconnectCount, 4);

  const adminStopped = resolveWebSessionDisconnectRuntimeState({
    classification: "terminal_manual",
    stillRequested: false,
    reconnectCount: 5,
  });
  assert.equal(adminStopped.observedState, "DISCONNECTED");
  assert.equal(adminStopped.status, "disconnected");
  assert.equal(adminStopped.reconnectCount, 5);
});

test("web session worker preserves credentials through 503, open timeouts and ambiguous 500", () => {
  const failures = [
    { output: { statusCode: 503 }, message: "Service Unavailable" },
    new Error("connection_open_timeout"),
    new Error("connection_open_timeout"),
    { output: { statusCode: 500 }, message: "Connection Failure" },
  ];
  let reconnectCount = 0;
  let finalState: ReturnType<typeof resolveWebSessionDisconnectRuntimeState> | null = null;

  for (const [index, failure] of failures.entries()) {
    const disconnectInfo = extractWebSessionDisconnectInfo(failure);
    assert.equal(disconnectInfo.classification, "reconnectable");
    assert.equal(disconnectInfo.credentialAction, "preserve");
    finalState = resolveWebSessionDisconnectRuntimeState({
      classification: disconnectInfo.classification,
      stillRequested: true,
      reconnectCount,
      nowMs: Date.parse("2026-12-14T04:00:00.000Z") + index * 60_000,
      random: () => 0.5,
    });
    reconnectCount = finalState.reconnectCount;
    assert.equal(finalState.observedState, "RECONNECTING");
    assert.equal(finalState.status, "pending");
  }

  assert(finalState);
  const finalInfo = extractWebSessionDisconnectInfo(failures.at(-1));
  const payload = buildWebSessionDisconnectObservabilityPayload({
    account: account() as never,
    disconnectInfo: finalInfo,
    runtimeState: finalState,
    occurredAt: "2026-12-14T04:03:00.000Z",
  });
  assert.equal(finalInfo.classificationSource, "ambiguous_status_code");
  assert.equal(payload.action, "reconnect");
  assert.equal(typeof payload.nextReconnectAt, "string");
});

test("web session worker keeps cooldown and auth action aligned with contradictory evidence", () => {
  const scenarios = [
    {
      failure: { message: "Connection Failure after peer was not logged out", output: { statusCode: 500 } },
      expected: { classification: "reconnectable", credentialAction: "preserve", observedState: "RECONNECTING" },
    },
    {
      failure: { message: "Connection Failure", output: { statusCode: 500 }, error: { reason: "badSession" } },
      expected: { classification: "qr_required", credentialAction: "clear", observedState: "QR_REQUIRED" },
    },
    {
      failure: { reason: "web_session_admin_disconnect", error: { reason: "loggedOut", output: { statusCode: 401 } } },
      expected: { classification: "terminal_manual", credentialAction: "preserve", observedState: "DISCONNECTED" },
    },
  ] as const;

  for (const scenario of scenarios) {
    const disconnectInfo = extractWebSessionDisconnectInfo(scenario.failure);
    assert.equal(disconnectInfo.classification, scenario.expected.classification);
    assert.equal(disconnectInfo.credentialAction, scenario.expected.credentialAction);
    const runtime = resolveWebSessionDisconnectRuntimeState({
      classification: disconnectInfo.classification,
      stillRequested: disconnectInfo.classification !== "terminal_manual",
      reconnectCount: 4,
      nowMs: Date.parse("2026-12-14T04:00:00.000Z"),
      random: () => 0.5,
    });
    assert.equal(runtime.observedState, scenario.expected.observedState);
    if (disconnectInfo.classification === "reconnectable") {
      assert.equal(runtime.reconnectCount, 5);
      assert.equal(typeof runtime.nextReconnectAt, "string");
    } else {
      assert.equal(runtime.reconnectCount, 4);
      assert.equal(runtime.nextReconnectAt, null);
    }
    const payload = buildWebSessionDisconnectObservabilityPayload({
      account: account() as never,
      disconnectInfo,
      runtimeState: runtime,
      occurredAt: "2026-12-14T04:00:00.000Z",
    });
    assert.equal(payload.action, disconnectInfo.credentialAction === "clear"
      ? "auth_clear"
      : runtime.observedState === "RECONNECTING" ? "reconnect" : "other");
  }
});

test("web session worker builds safe disconnect observability payload", () => {
  const qrRequired = resolveWebSessionDisconnectRuntimeState({
    classification: "qr_required",
    stillRequested: true,
    reconnectCount: 4,
  });
  const loggedOut = buildWebSessionDisconnectObservabilityPayload({
    account: account({ channelAccountId: "558491955328" }) as never,
    disconnectInfo: {
      statusCode: 401,
      boomStatusCode: 401,
      reasonCode: "loggedOut",
      classification: "qr_required",
      classificationSource: "reason_text",
      credentialAction: "clear",
    },
    runtimeState: qrRequired,
    occurredAt: "2026-08-22T15:06:59.103Z",
  });
  assert.equal(loggedOut.rawStatusCode, 401);
  assert.equal(loggedOut.boomOutputStatusCode, 401);
  assert.equal(loggedOut.disconnectReasonCode, "loggedOut");
  assert.equal(loggedOut.rawClassification, "qr_required");
  assert.equal(loggedOut.classificationSource, "reason_text");
  assert.equal(loggedOut.observedState, "QR_REQUIRED");
  assert.equal(loggedOut.action, "auth_clear");
  assert.equal(loggedOut.provider, "web_session");
  assert.equal(loggedOut.channelAccountIdLast4, "5328");
  assert.equal(JSON.stringify(loggedOut).includes("558491955328"), false);

  const connectionReplaced = buildWebSessionDisconnectObservabilityPayload({
    account: account() as never,
    disconnectInfo: {
      statusCode: 440,
      boomStatusCode: 440,
      reasonCode: "connectionReplaced",
      classification: "qr_required",
      classificationSource: "status_code",
      credentialAction: "clear",
    },
    runtimeState: qrRequired,
    occurredAt: "2026-08-22T15:06:59.103Z",
  });
  assert.equal(connectionReplaced.disconnectReasonCode, "connectionReplaced");
  assert.equal(connectionReplaced.rawStatusCode, 440);

  const reconnecting = resolveWebSessionDisconnectRuntimeState({
    classification: "reconnectable",
    stillRequested: true,
    reconnectCount: 2,
  });
  const connectionLost = buildWebSessionDisconnectObservabilityPayload({
    account: account() as never,
    disconnectInfo: {
      statusCode: 408,
      boomStatusCode: 408,
      reasonCode: "baileys_408",
      classification: "reconnectable",
      classificationSource: "status_code",
      credentialAction: "preserve",
    },
    runtimeState: reconnecting,
    occurredAt: "2026-08-22T15:06:59.103Z",
  });
  assert.equal(connectionLost.rawClassification, "reconnectable");
  assert.equal(connectionLost.action, "reconnect");
  assert.equal(connectionLost.reconnectCount, 3);
  assert.equal(typeof connectionLost.nextReconnectAt, "string");

  const unknown = buildWebSessionDisconnectObservabilityPayload({
    account: account() as never,
    disconnectInfo: {
      statusCode: null,
      boomStatusCode: null,
      reasonCode: "unknown_disconnect",
      classification: "reconnectable",
      classificationSource: "default",
      credentialAction: "preserve",
    },
    runtimeState: reconnecting,
    occurredAt: "2026-08-22T15:06:59.103Z",
  });
  assert.equal(unknown.rawStatusCode, null);
  assert.equal(unknown.disconnectReasonCode, "unknown_disconnect");
  assert.equal(unknown.classificationSource, "default");
});

test("web session worker resolves LID sender through persisted reverse mapping", async () => {
  const requested: Array<{ type: string; ids: string[] }> = [];
  const resolved = await resolveWebSessionSenderJid({
    message: {
      key: { id: "m1", remoteJid: "123456789012345@lid", fromMe: false },
      message: { conversation: "teste" },
    },
    keys: {
      get: async (type, ids) => {
        requested.push({ type, ids });
        return { "123456789012345_reverse": "5584999997784" };
      },
    },
  });

  assert.equal(resolved, "5584999997784@s.whatsapp.net");
  assert.deepEqual(requested, [{ type: "lid-mapping", ids: ["123456789012345_reverse"] }]);
});

test("web session worker sends text through an active socket", async (t) => {
  const sent: Array<{ jid: string; text: string; options?: Record<string, unknown> }> = [];
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      sendMessage: async (jid, content, options) => {
        sent.push({ jid, text: String(content.text), options });
        return { key: { id: "baileys-message-id" } };
      },
    },
    release: async () => {},
  });
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await sendTextViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    recipientWaId: "5584999997784",
    text: "Mensagem de teste",
    requestId: "request-a",
  });

  assert.deepEqual(result, { ok: true, externalMessageId: "baileys-message-id" });
  assert.deepEqual(sent, [{ jid: "5584999997784@s.whatsapp.net", text: "Mensagem de teste", options: undefined }]);
});

test("web session worker sends text with Baileys quoted reference", async (t) => {
  const sent: Array<{ jid: string; content: Record<string, unknown>; options?: Record<string, unknown> }> = [];
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      sendMessage: async (jid, content, options) => {
        sent.push({ jid, content, options });
        return { key: { id: "baileys-reply-id" } };
      },
    },
    release: async () => {},
  });
  t.after(() => setActiveWebSessionConnectionForTesting("account-a", null));
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await sendTextViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    recipientWaId: "5584999997784",
    text: "Resposta contextual",
    replyTo: {
      externalMessageId: "INBOUND_EXT_1",
      remoteJid: "5584999997784@s.whatsapp.net",
      fromMe: false,
      messageType: "AUDIO",
      mimeType: "audio/ogg",
    },
    requestId: "request-reply-a",
  });

  assert.deepEqual(result, { ok: true, externalMessageId: "baileys-reply-id" });
  assert.equal(sent.length, 1);
  assert.equal(sent[0]?.jid, "5584999997784@s.whatsapp.net");
  assert.deepEqual(sent[0]?.content, { text: "Resposta contextual" });
  const quoted = sent[0]?.options?.quoted as Record<string, unknown>;
  assert.equal((quoted.key as Record<string, unknown>).id, "INBOUND_EXT_1");
  assert.equal((quoted.key as Record<string, unknown>).remoteJid, "5584999997784@s.whatsapp.net");
  assert.equal((quoted.key as Record<string, unknown>).fromMe, false);
  assert.equal(Boolean((quoted.message as Record<string, unknown>).audioMessage), true);
});

test("web session worker refuses text when no active socket is available", async () => {
  setActiveWebSessionConnectionForTesting("account-a", null);
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await sendTextViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    recipientWaId: "5584999997784",
    text: "Mensagem de teste",
    requestId: "request-b",
  });

  assert.deepEqual(result, {
    ok: false,
    statusCode: 503,
    error: "web_session_worker_not_connected",
  });
});

test("web session worker sends media through an active socket", async (t) => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "web-session-worker-media-"));
  const mediaPath = path.join(tmpDir, "document.txt");
  await fs.writeFile(mediaPath, "conteudo");
  t.after(async () => {
    setActiveWebSessionConnectionForTesting("account-a", null);
    await fs.rm(tmpDir, { recursive: true, force: true });
  });
  const sent: Array<{ jid: string; content: Record<string, unknown> }> = [];
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      sendMessage: async (jid, content) => {
        sent.push({ jid, content });
        return { key: { id: "baileys-media-id" } };
      },
    },
    release: async () => {},
  });
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await sendMediaViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    recipientWaId: "5584999997784",
    mediaPath,
    mediaKind: "document",
    mimeType: "text/plain",
    fileName: "document.txt",
    caption: null,
    requestId: "request-media-a",
  });

  assert.deepEqual(result, { ok: true, externalMessageId: "baileys-media-id" });
  assert.equal(sent.length, 1);
  assert.equal(sent[0]?.jid, "5584999997784@s.whatsapp.net");
  assert.deepEqual(Object.keys(sent[0]?.content ?? {}).sort(), ["caption", "document", "fileName", "mimetype"]);
});

test("web session worker sends audio as WhatsApp voice note compatible opus", async (t) => {
  const tmpDir = await fs.mkdtemp(path.join(os.tmpdir(), "web-session-worker-audio-"));
  const mediaPath = path.join(tmpDir, "audio.ogg");
  await fs.writeFile(mediaPath, Buffer.from("ogg opus audio"));
  t.after(async () => {
    setActiveWebSessionConnectionForTesting("account-a", null);
    await fs.rm(tmpDir, { recursive: true, force: true });
  });
  const sent: Array<{ jid: string; content: Record<string, unknown> }> = [];
  setActiveWebSessionConnectionForTesting("account-a", {
    tenantKey: "tenant-a",
    channelAccountId: "session-a",
    startedAtMs: Date.now(),
    socket: {
      ev: { on() {} },
      sendMessage: async (jid, content) => {
        sent.push({ jid, content });
        return { key: { id: "baileys-audio-id" } };
      },
    },
    release: async () => {},
  });
  const prisma = {
    channelAccount: {
      findFirst: async () => account({
        metadata: {
          webSession: {
            desiredState: "CONNECTED",
            observedState: "CONNECTED",
          },
        },
      }),
    },
  };

  const result = await sendMediaViaActiveWebSession({
    prisma: prisma as never,
    clientId: "client-a",
    tenantKey: "tenant-a",
    accountId: "account-a",
    channelAccountId: "session-a",
    recipientWaId: "5584999997784",
    mediaPath,
    mediaKind: "audio",
    mimeType: "audio/ogg",
    fileName: "audio.ogg",
    caption: null,
    requestId: "request-audio-a",
  });

  assert.deepEqual(result, { ok: true, externalMessageId: "baileys-audio-id" });
  assert.equal(sent.length, 1);
  assert.equal(sent[0]?.jid, "5584999997784@s.whatsapp.net");
  assert.deepEqual(sent[0]?.content, {
    audio: Buffer.from("ogg opus audio"),
    mimetype: "audio/ogg; codecs=opus",
    ptt: true,
  });
});

test("web session worker detects ephemeral wrapped inbound media for the existing download path", () => {
  const descriptor = getBaileysInboundMediaDescriptor({
    key: { id: "MSG_EPHEMERAL_IMAGE", remoteJid: "5584999997784@s.whatsapp.net", fromMe: false },
    message: {
      ephemeralMessage: {
        message: {
          imageMessage: {
            mimetype: "image/jpeg",
            caption: "imagem do atendimento",
          },
        },
      },
    },
  });

  assert.deepEqual(descriptor, {
    kind: "image",
    mimeType: "image/jpeg",
    fileName: null,
    caption: "imagem do atendimento",
  });
});

test("web session worker detects documentWithCaptionMessage for the existing download path", () => {
  const descriptor = getBaileysInboundMediaDescriptor({
    key: { id: "MSG_DOC_CAPTION", remoteJid: "5584999997784@s.whatsapp.net", fromMe: false },
    message: {
      documentWithCaptionMessage: {
        message: {
          documentMessage: {
            mimetype: "application/pdf",
            fileName: "requerimento.pdf",
            caption: "requerimento preenchido",
          },
        },
      },
    },
  });

  assert.deepEqual(descriptor, {
    kind: "document",
    mimeType: "application/pdf",
    fileName: "requerimento.pdf",
    caption: "requerimento preenchido",
  });
});

test("web session worker does not download view-once media as a normal retained attachment", () => {
  const descriptor = getBaileysInboundMediaDescriptor({
    key: { id: "MSG_VIEW_ONCE", remoteJid: "5584999997784@s.whatsapp.net", fromMe: false },
    message: {
      viewOnceMessageV2: {
        message: {
          imageMessage: {
            mimetype: "image/jpeg",
            caption: "restrito",
          },
        },
      },
    },
  });

  assert.equal(descriptor, null);
});
