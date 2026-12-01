import test from "node:test";
import assert from "node:assert/strict";
import {
  createBaileysSocketFromModule,
  resolveBaileysWebVersion,
} from "./baileysSocketFactory.js";
import { runWebSessionAvailabilityMonitorOnce } from "../../../whatsapp-agent/src/web-session/webSessionAvailabilityMonitor.js";
import { setWebSessionDisconnectAlertSenderForTests } from "../../../whatsapp-agent/src/web-session/webSessionDisconnectAlerts.js";
import { extractWebSessionDisconnectInfo, readWebSessionLifecycle } from "../../../whatsapp-agent/src/web-session/webSessionLifecycle.js";
import { webSessionMetadataPatch } from "../../../whatsapp-agent/src/web-session/webSessionConnectionRuntime.js";

test("baileys socket factory disables terminal QR and exposes safe event hooks", async () => {
  const handlers = new Map<string, (...args: never[]) => unknown>();
  const calls: Record<string, unknown>[] = [];
  let baileysVersionFetchCount = 0;
  let waWebVersionFetchCount = 0;
  const socket = {
    ev: {
      on(eventName: string, handler: (...args: never[]) => unknown) {
        handlers.set(eventName, handler);
      },
      process(handler: (events: Record<string, unknown>) => unknown) {
        handlers.set("process", handler as (...args: never[]) => unknown);
      },
    },
    ws: {
      on(eventName: string, handler: (node: unknown) => unknown) {
        handlers.set(eventName, handler as (...args: never[]) => unknown);
      },
    },
    user: { id: "5584999997784:1@s.whatsapp.net" },
  };
  const module = {
    Browsers: {
      macOS: (browserName: string) => ["Mac OS", browserName, "14.4.1"],
      ubuntu: (browserName: string) => ["Ubuntu", browserName, "1.0.0"],
    },
    makeWASocket: (params: Record<string, unknown>) => {
      calls.push(params);
      return socket;
    },
    fetchLatestBaileysVersion: async () => {
      baileysVersionFetchCount += 1;
      return { version: [2, 3000, 111111111] };
    },
    fetchLatestWaWebVersion: async () => {
      waWebVersionFetchCount += 1;
      return { version: [2, 3000, 123456789] };
    },
  };
  const qrValues: string[] = [];
  let credentialsUpdated = false;
  let connectionUpdateSeen = false;
  let upsertType = "";
  let updateCount = 0;
  let receiptCount = 0;
  let socketNodeName = "";
  let socketNodeChildTags: string[] = [];
  let socketNodeChildAttrsKeys: string[] = [];
  let socketNodeEncTypes: string[] = [];
  let batchKeys: string[] = [];
  let connectedUserId = "";

  const result = await createBaileysSocketFromModule(module, {
    authState: { creds: "redacted" },
    browserName: "Converta Lab",
    onQr: (qr) => qrValues.push(qr),
    onConnectionUpdate: () => {
      connectionUpdateSeen = true;
    },
    onConnected: (connectedSocket) => {
      const user = connectedSocket.user as { id?: string } | undefined;
      connectedUserId = user?.id ?? "";
    },
    onCredentialsUpdate: () => {
      credentialsUpdated = true;
    },
    onMessagesUpsert: (event) => {
      upsertType = event.type ?? "";
    },
    onMessagesUpdate: (event) => {
      updateCount = event.length;
    },
    onMessageReceiptUpdate: (event) => {
      receiptCount = event.length;
    },
    onSocketNode: (event) => {
      socketNodeName = event.name;
      socketNodeChildTags = event.childTags;
      socketNodeChildAttrsKeys = event.childAttrsKeys;
      socketNodeEncTypes = event.encTypes;
    },
    onEventBatch: (events) => {
      batchKeys = Object.keys(events);
    },
  });

  assert.equal(result, socket);
  assert.equal(calls.length, 1);
  assert.equal(calls[0]?.printQRInTerminal, false);
  assert.equal(calls[0]?.markOnlineOnConnect, true);
  assert.equal(calls[0]?.syncFullHistory, false);
  assert.equal("shouldSyncHistoryMessage" in (calls[0] ?? {}), false);
  assert.deepEqual(calls[0]?.version, [2, 3000, 123456789]);
  assert.equal(waWebVersionFetchCount, 1);
  assert.equal(baileysVersionFetchCount, 0);
  assert.deepEqual(calls[0]?.browser, ["Mac OS", "Desktop", "14.4.1"]);
  assert.equal(handlers.has("connection.update"), true);
  assert.equal(handlers.has("creds.update"), true);
  assert.equal(handlers.has("messages.upsert"), true);
  assert.equal(handlers.has("messages.update"), true);
  assert.equal(handlers.has("message-receipt.update"), true);
  assert.equal(handlers.has("CB:message"), true);
  assert.equal(handlers.has("CB:notification"), true);
  assert.equal(handlers.has("CB:receipt"), true);
  assert.equal(handlers.has("CB:ack,class:message"), true);
  assert.equal(handlers.has("process"), true);

  handlers.get("connection.update")?.({ qr: "qr-payload" } as never);
  handlers.get("connection.update")?.({ connection: "open" } as never);
  await handlers.get("creds.update")?.();
  await handlers.get("messages.upsert")?.({ type: "notify", messages: [] } as never);
  await handlers.get("messages.update")?.([{ key: {}, update: {} }] as never);
  await handlers.get("message-receipt.update")?.([{ key: {}, receipt: {} }] as never);
  await handlers.get("CB:message")?.({
    tag: "message",
    attrs: { type: "text", from: "redacted@s.whatsapp.net", id: "redacted" },
    content: [
      { tag: "enc", attrs: { type: "pkmsg", from: "redacted@s.whatsapp.net", count: "1" } },
      { tag: "unavailable", attrs: { jid: "redacted@s.whatsapp.net" } },
    ],
  } as never);
  await handlers.get("process")?.({ "messages.upsert": { messages: [] } } as never);

  assert.deepEqual(qrValues, ["qr-payload"]);
  assert.equal(connectionUpdateSeen, true);
  assert.equal(connectedUserId, "5584999997784:1@s.whatsapp.net");
  assert.equal(credentialsUpdated, true);
  assert.equal(upsertType, "notify");
  assert.equal(updateCount, 1);
  assert.equal(receiptCount, 1);
  assert.equal(socketNodeName, "CB:message");
  assert.deepEqual(socketNodeChildTags, ["enc", "unavailable"]);
  assert.deepEqual(socketNodeChildAttrsKeys, ["count", "jid", "type"]);
  assert.deepEqual(socketNodeEncTypes, ["pkmsg"]);
  assert.deepEqual(batchKeys, ["messages.upsert"]);
});

test("Baileys 405 flows through socket classification, persistence, monitor and alert", async (t) => {
  const handlers = new Map<string, (value: unknown) => unknown>();
  const socket = {
    ev: { on: (name: string, handler: (value: unknown) => unknown) => handlers.set(name, handler) },
  };
  const account = {
    id: "account-db-id",
    clientId: "client-a",
    channelAccountId: "business-reference",
    enabled: true,
    runtimeEnabled: true,
    metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTING" } } as unknown,
    client: { clientKey: "tenant-a" },
  };
  const events: Array<{ id: string; clientId: string; eventName: string; requestId: string; payloadJson: Record<string, unknown>; createdAt: Date }> = [];
  const prisma = {
    channelAccount: {
      findMany: async () => [account],
      findUnique: async () => account,
    },
    tenantOperationalConfig: {
      findUnique: async () => ({ config: { webSessionAlertEmails: ["ops@example.test"] } }),
    },
    event: {
      findMany: async ({ where, take }: { where: { clientId: string; eventName: { in: string[] } }; take: number }) => events
        .filter((event) => event.clientId === where.clientId && where.eventName.in.includes(event.eventName))
        .sort((left, right) => right.createdAt.getTime() - left.createdAt.getTime())
        .slice(0, take),
      create: async ({ data }: { data: Omit<(typeof events)[number], "id" | "createdAt"> }) => {
        if (events.some((event) => event.clientId === data.clientId && event.eventName === data.eventName && event.requestId === data.requestId)) {
          throw Object.assign(new Error("unique_event"), { code: "P2002" });
        }
        const row = { ...data, id: `event-${events.length + 1}`, createdAt: new Date(Date.now() + events.length) };
        events.push(row);
        return row;
      },
    },
  };
  const sent: unknown[] = [];
  setWebSessionDisconnectAlertSenderForTests(async (message) => {
    sent.push(message);
  });
  t.after(() => setWebSessionDisconnectAlertSenderForTests(null));

  await createBaileysSocketFromModule({
    makeWASocket: () => socket as never,
    fetchLatestWaWebVersion: async () => ({ version: [2, 3000, 123456789] }),
  }, {
    authState: {},
    onDisconnected: (reason) => {
      const disconnect = extractWebSessionDisconnectInfo(reason);
      account.metadata = webSessionMetadataPatch(account.metadata, {
        observedState: "RECONNECTING",
        lastErrorCode: `Connection_Failure_${disconnect.statusCode}`,
        reconnectCount: 3,
      });
    },
  });
  await handlers.get("connection.update")?.({
    connection: "close",
    lastDisconnect: { error: { output: { statusCode: 405 }, message: "Connection Failure" } },
  });
  const startedAt = readWebSessionLifecycle(account.metadata).disconnectIncidentStartedAt;
  assert.ok(startedAt);
  const result = await runWebSessionAvailabilityMonitorOnce({
    prisma: prisma as never,
    nowMs: Date.parse(startedAt) + 180_000,
  });
  assert.equal(result.recurringHandshakeFailureCount, 1);
  assert.equal(sent.length, 1);
  const claim = events.find((event) => event.eventName === "web_session.disconnect_alert.claimed");
  assert.equal(claim?.payloadJson.channelAccountId, "account-db-id");
  assert.match(String(claim?.payloadJson.reasonCode), /405/);
});

test("web version resolver accepts structurally valid isLatest=false as advisory", async () => {
  const resolved = await resolveBaileysWebVersion({
    module: {
      fetchLatestWaWebVersion: async () => ({
        version: [2, 3000, 123456789],
        isLatest: false,
      }),
    },
  });
  assert.deepEqual(resolved, {
    version: [2, 3000, 123456789],
    source: "wa_web",
    isLatest: false,
    fallbackUsed: false,
  });
});

test("web version resolver uses explicit fallback after invalid primary result", async () => {
  const events: unknown[] = [];
  const resolved = await resolveBaileysWebVersion({
    module: {
      fetchLatestWaWebVersion: async () => ({ version: [2, "bad", 1], isLatest: true }),
      fetchLatestBaileysVersion: async () => ({ version: [2, 3000, 222222222], isLatest: true }),
    },
    logger: { info: (payload) => events.push(payload) },
  });
  assert.equal(resolved.source, "baileys");
  assert.equal(resolved.fallbackUsed, true);
  assert.deepEqual(resolved.version, [2, 3000, 222222222]);
  assert.equal(JSON.stringify(events).includes("secret"), false);
});

test("web version resolver times out primary and falls back once", async () => {
  let fallbackCalls = 0;
  const resolved = await resolveBaileysWebVersion({
    module: {
      fetchLatestWaWebVersion: async () => new Promise(() => undefined),
      fetchLatestBaileysVersion: async () => {
        fallbackCalls += 1;
        return { version: [2, 3000, 333333333], isLatest: true };
      },
    },
    timeoutMs: 5,
  });
  assert.equal(fallbackCalls, 1);
  assert.equal(resolved.source, "baileys");
});

test("web version resolver denies error-backed or malformed fallback results", async () => {
  await assert.rejects(
    resolveBaileysWebVersion({
      module: {
        fetchLatestWaWebVersion: async () => ({
          version: [2, 3000, 1],
          isLatest: false,
          error: new Error("upstream token=secret"),
        }),
        fetchLatestBaileysVersion: async () => ({ version: [2, 3000], isLatest: true }),
      },
      timeoutMs: 5,
    }),
    /wa_web_version_resolution_failed/
  );
});

test("web version resolver denies absence of both supported authorities", async () => {
  await assert.rejects(
    resolveBaileysWebVersion({ module: {} }),
    /wa_web_version_resolution_failed/
  );
});
