import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { createServer, type Server } from "node:http";
import type { AddressInfo } from "node:net";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import type { Prisma } from "@prisma/client";
import {
  HYBRID_INBOUND_CLAIM_EVENT,
  HYBRID_INBOUND_COMPLETED_EVENT,
  HYBRID_INBOUND_INELIGIBLE_EVENT,
} from "../channels/hybridInboundDedupe.js";
import { readWebSessionLifecycle } from "../web-session/webSessionLifecycle.js";

process.env.ENV = "test";
process.env.WHATSAPP_ACCESS_TOKEN = "synthetic-access-token";
process.env.WHATSAPP_PHONE_NUMBER_ID = "synthetic-meta-phone";
process.env.WHATSAPP_BUSINESS_ACCOUNT_ID = "synthetic-business";
process.env.WHATSAPP_VERIFY_TOKEN = "synthetic-verify";
process.env.OUTBOUND_TEXT_ENABLED = "true";
process.env.WHATSAPP_WEB_WORKER_CONTROL_URL = "http://worker.invalid";
process.env.CONV_STATE_READ_SOURCE = "postgres";
process.env.CONV_STATE_JSON_WRITE_ENABLED = "false";
process.env.STORAGE_MODE = "postgres";
process.env.AI_ASSISTANT_ENABLED = "true";
process.env.WHATSAPP_AI_ENABLED = "true";

type PrismaHandle = Awaited<ReturnType<typeof import("../db.js")["getPrisma"]>>;
type WebWorkerUpsertHandler = (params: {
  prisma: PrismaHandle;
  account: unknown;
  event: { type?: string; messages?: unknown[] };
}) => Promise<void>;

const prefix = `api-web-window-${process.pid}-${Date.now()}`;
const originalFetch = globalThis.fetch;
const originalCwd = process.cwd();
let prisma: PrismaHandle;
let receiveWebhook: typeof import("./webhook.controller.js")["receiveWebhook"];
let handleWebSessionMessagesUpsert: WebWorkerUpsertHandler;
let saveTenants: typeof import("../config/tenantConfig.js")["saveTenants"];
let getChatbotFlowStructureHash: typeof import("../chatbot/chatbotFlow.js")["getChatbotFlowStructureHash"];
let validateChatbotFlowDefinition: typeof import("../chatbot/chatbotFlow.js")["validateChatbotFlowDefinition"];
let hashWhatsAppExternalUser: typeof import("../channels/whatsappBackfillDryRun.js")["hashWhatsAppExternalUser"];
let getBrazilNinthDigitVariant: typeof import("../crm/crmWhatsappIdentity.js")["getBrazilNinthDigitVariant"];
let loadCompletedServiceContacts: typeof import("../reports/completedServiceReport.js")["loadCompletedServiceContacts"];
let issueClientAuthToken: typeof import("../auth/clientAuth.js")["issueClientAuthToken"];
let buildAppAuthSessionExpiresAt: typeof import("../auth/sessionPolicy.js")["buildAppAuthSessionExpiresAt"];
let reportServer: Server;
let reportBaseUrl = "";
let sends = 0;
const clientIds: string[] = [];
const legacyTenantFixtures: Record<string, unknown> = {};

test.before(async () => {
  assert.match(process.env.DATABASE_URL ?? "", /^postgresql:\/\/[^@]+@127\.0\.0\.1:\d+\/re7_/);
  const cwd = await fs.mkdtemp(path.join(os.tmpdir(), "re7-api-web-window-"));
  process.chdir(cwd);
  const db = await import("../db.js");
  prisma = db.getPrisma();
  ({ receiveWebhook } = await import("./webhook.controller.js"));
  const webWorkerModuleUrl = new URL("../../../whatsapp-web-worker/src/whatsappWebSessionWorker.ts", import.meta.url).href;
  const webWorkerModule = await import(webWorkerModuleUrl) as { handleWebSessionMessagesUpsert: WebWorkerUpsertHandler };
  ({ handleWebSessionMessagesUpsert } = webWorkerModule);
  ({ saveTenants } = await import("../config/tenantConfig.js"));
  ({ getChatbotFlowStructureHash, validateChatbotFlowDefinition } = await import("../chatbot/chatbotFlow.js"));
  ({ hashWhatsAppExternalUser } = await import("../channels/whatsappBackfillDryRun.js"));
  ({ getBrazilNinthDigitVariant } = await import("../crm/crmWhatsappIdentity.js"));
  ({ loadCompletedServiceContacts } = await import("../reports/completedServiceReport.js"));
  ({ issueClientAuthToken } = await import("../auth/clientAuth.js"));
  ({ buildAppAuthSessionExpiresAt } = await import("../auth/sessionPolicy.js"));
  const { handleRequest } = await import("../http/routes.js");
  reportServer = createServer((req, res) => { void handleRequest(req, res); });
  await new Promise<void>((resolve) => reportServer.listen(0, "127.0.0.1", resolve));
  reportBaseUrl = `http://127.0.0.1:${(reportServer.address() as AddressInfo).port}`;
  globalThis.fetch = (async (url: unknown) => {
    const target = String(url);
    assert.ok(
      target === "http://worker.invalid/web-session/send-text" ||
        target.startsWith("https://graph.facebook.com/"),
      target
    );
    sends += 1;
    return new Response(JSON.stringify(
      target.startsWith("https://graph.facebook.com/")
        ? { messages: [{ id: `synthetic-meta-${sends}` }] }
        : { ok: true, externalMessageId: `synthetic-web-${sends}` }
    ), {
      status: 200,
    });
  }) as typeof fetch;
});

test.after(async () => {
  globalThis.fetch = originalFetch;
  process.chdir(originalCwd);
  await new Promise<void>((resolve, reject) => reportServer.close((error) => error ? reject(error) : resolve()));
  await prisma.appAuthSession.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.user.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.conversationRuntimeState.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.event.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.inboundMessage.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.outboundMessage.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.conversation.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.contactChannelIdentity.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.contactConsent.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.contact.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.lead.deleteMany({ where: { tenantId: { in: clientIds } } });
  await prisma.waPhoneNumber.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.chatbotFlow.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.channelAccount.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.departmentBusinessHour.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.tenantOperationalConfig.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.department.deleteMany({ where: { clientId: { in: clientIds } } });
  await prisma.client.deleteMany({ where: { id: { in: clientIds } } });
  await prisma.$disconnect();
});

async function fixture(name: string, webState: {
  enabled?: boolean;
  runtimeEnabled?: boolean;
  inboundPersistenceEnabled?: boolean;
  automationEnabled?: boolean;
  outboundEnabled?: boolean;
  status?: string;
  metadata?: Prisma.InputJsonValue;
} = {}) {
  const client = await prisma.client.create({
    data: {
      clientKey: `${prefix}-${name}`,
      name: "Synthetic API WEB window",
      status: "ACTIVE",
      features: { whatsappWebSession: true, chatbot: true },
    },
  });
  clientIds.push(client.id);
  const phoneNumberId = `meta-${name}-${crypto.randomUUID()}`;
  await prisma.waPhoneNumber.create({
    data: { clientId: client.id, phoneNumberId, display: "5581999000000" },
  });
  const account = await prisma.channelAccount.create({
    data: {
      clientId: client.id,
      provider: "web_session",
      channel: "whatsapp",
      channelAccountId: `web-${name}`,
      enabled: webState.enabled ?? true,
      runtimeEnabled: webState.runtimeEnabled ?? true,
      inboundPersistenceEnabled: webState.inboundPersistenceEnabled ?? true,
      outboundEnabled: webState.outboundEnabled ?? true,
      automationEnabled: webState.automationEnabled ?? true,
      status: webState.status ?? "connected",
      metadata: webState.metadata ?? { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
    },
  });
  await prisma.channelAccount.create({
    data: {
      clientId: client.id,
      provider: "meta",
      channel: "whatsapp",
      channelAccountId: phoneNumberId,
      enabled: true,
      runtimeEnabled: true,
      inboundPersistenceEnabled: true,
      outboundEnabled: true,
      automationEnabled: true,
      status: "connected",
      tokenStatus: "configured",
    },
  });
  const waId = `558199${String(clientIds.length).padStart(7, "0")}`;
  await prisma.tenantOperationalConfig.create({
    data: {
      clientId: client.id,
      config: {
        baseConfig: {
          allowlist: [waId],
          handoffAttendantWaid: "5581888888888",
          defaultLanguage: "pt_BR",
          disableAutoReply: false,
        },
        automationFlags: { disableLegacyFlows: false },
      },
    },
  });
  legacyTenantFixtures[client.clientKey] = {
      id: client.clientKey,
      name: "Synthetic API WEB window",
      metaPhoneNumberId: phoneNumberId,
      allowlist: [waId],
      handoffAttendantWaid: "5581888888888",
      defaultLanguage: "pt_BR",
      disableLegacyFlows: true,
      channelAccounts: [
        {
          id: account.id,
          tenantKey: client.clientKey,
          channel: "whatsapp",
          provider: "web_session",
          channelAccountId: account.channelAccountId,
          enabled: true,
          status: "connected",
        },
      ],
    };
  await saveTenants(legacyTenantFixtures);
  const rawDefinition = {
    start: "menu",
    nodes: {
      menu: { type: "menu", text: "Menu", options: [{ label: "Info", next: "info" }] },
      info: { type: "text", text: "Informacoes gerais." },
    },
  };
  const validatedDefinition = validateChatbotFlowDefinition(rawDefinition);
  assert.equal(validatedDefinition.ok, true);
  if (!validatedDefinition.ok) throw new Error("invalid synthetic chatbot definition");
  const flow = await prisma.chatbotFlow.create({
    data: {
      clientId: client.id,
      name: "Synthetic API WEB flow",
      isActive: true,
      entryPoint: true,
      definition: validatedDefinition.definition as unknown as Prisma.InputJsonValue,
    },
  });
  await prisma.conversation.create({
    data: {
      clientId: client.id,
      waId,
      waIdCanonical: waId,
      phoneNumberId,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: phoneNumberId,
      windowIsOpen: true,
      windowExpiresAt: new Date(Date.now() + 60_000),
      lastInboundAt: new Date(),
    },
  });
  await prisma.conversationRuntimeState.create({
    data: {
      clientId: client.id,
      waId,
      waIdCanonical: waId,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: phoneNumberId,
      mode: "BOT",
      status: null,
      firstSeenAt: new Date(),
      windowIsOpen: true,
      windowExpiresAt: new Date(Date.now() + 60_000),
      lastInboundAt: new Date(),
      flow: `chatbot:${flow.id}`,
      chatbotNodeId: "menu",
      chatbotActive: true,
      answers: { preserved: true, chatbotRuntime: { flowStructureHash: getChatbotFlowStructureHash(validatedDefinition.definition), flowStartNodeId: validatedDefinition.definition.start } },
    },
  });
  return { client, phoneNumberId, waId };
}

async function metaHandoffFixture(name: string) {
  const client = await prisma.client.create({
    data: {
      clientKey: `${prefix}-${name}`,
      name: "Synthetic Meta handoff",
      status: "ACTIVE",
    },
  });
  clientIds.push(client.id);
  const phoneNumberId = `meta-${name}-${crypto.randomUUID()}`;
  const waId = `558499${String(clientIds.length).padStart(7, "0")}`;
  await prisma.waPhoneNumber.create({
    data: { clientId: client.id, phoneNumberId, display: "5584999000000" },
  });
  await prisma.tenantMetaConfig.create({
    data: {
      clientId: client.id,
      phoneNumberId,
      wabaId: "synthetic-waba",
      businessToken: "synthetic-token",
      rawPayload: { publicWhatsappIdentity: { canonicalNumber: "5584999000000" } },
    },
  });
  await prisma.channelAccount.create({
    data: {
      clientId: client.id,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: phoneNumberId,
      enabled: true,
      automationEnabled: true,
      runtimeEnabled: true,
      inboundPersistenceEnabled: true,
      outboundEnabled: true,
      aiEnabled: true,
      handoffEnabled: true,
      status: "connected",
      tokenStatus: "configured",
    },
  });
  await prisma.tenantOperationalConfig.create({
    data: {
      clientId: client.id,
      config: {
        baseConfig: {
          allowlist: [waId],
          handoffAttendantWaid: "",
          defaultLanguage: "pt_BR",
          disableAutoReply: false,
        },
        aiAssistantConfig: {
          aiAssistantEnabled: true,
          aiAssistantFallbackToHandoff: true,
          aiAssistantSystemPrompt: "Synthetic handoff prompt",
          aiBusinessContext: "",
          aiAssistantGreetingMessage: "",
          aiAssistantFallbackMessage: "",
          aiAssistantHandoffPrompt: "",
          aiAssistantAllowedTopics: [],
          aiAssistantSecondaryTopics: [],
          aiAssistantBlockedTerms: [],
          aiAssistantHandoffKeywords: [],
          aiAssistantMaxReplies: 2,
          aiAssistantProfile: "business",
        },
        queueAssignmentPolicy: {
          enabled: true,
          mode: "round_robin",
          scope: "tenant",
          includeSupervisors: false,
          maxActivePerAgent: 10,
          presenceMode: "IGNORE",
          notifyAssignedOnly: false,
        },
      },
    },
  });
  const department = await prisma.department.create({
    data: { clientId: client.id, name: "Support", slug: `support-${name}` },
  });
  const queue = await prisma.queue.create({
    data: { clientId: client.id, departmentId: department.id, name: "Support queue" },
  });
  await prisma.department.update({
    where: { id: department.id },
    data: { operationalQueueId: queue.id },
  });
  const agent = await prisma.user.create({
    data: {
      clientId: client.id,
      departmentId: department.id,
      name: "Synthetic support agent",
      email: `${prefix}-${name}@example.test`,
      role: "AGENT",
      isActive: true,
    },
  });
  await prisma.userDepartmentMembership.create({
    data: {
      clientId: client.id,
      userId: agent.id,
      departmentId: department.id,
      isPrimary: true,
      isActive: true,
    },
  });
  const now = new Date();
  await prisma.conversation.create({
    data: {
      clientId: client.id,
      waId,
      waIdCanonical: waId,
      phoneNumberId,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: phoneNumberId,
      departmentId: department.id,
      windowIsOpen: true,
      windowExpiresAt: new Date(now.getTime() + 60_000),
      lastInboundAt: now,
    },
  });
  await prisma.conversationRuntimeState.create({
    data: {
      clientId: client.id,
      waId,
      waIdCanonical: waId,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: phoneNumberId,
      departmentId: department.id,
      queueId: queue.id,
      mode: "BOT",
      handoffStatus: "NONE",
      status: null,
      firstSeenAt: now,
      lastInboundAt: now,
      windowIsOpen: true,
      windowExpiresAt: new Date(now.getTime() + 60_000),
      answers: {
        aiOrchestrator: {
          handoffPrompt: {
            prompted: true,
            promptedAt: now.toISOString(),
            messageId: `prompt-${name}`,
            reason: "explicit_human_request",
            score: 3,
            awaitingConfirmation: true,
            confirmationRetryCount: 0,
          },
        },
      },
    },
  });
  return { client, phoneNumberId, waId };
}

async function configureConversationalFixture(
  fixture: Awaited<ReturnType<typeof metaHandoffFixture>>,
  aiIntentQualification: Record<string, unknown>
) {
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const aiConfig = config.aiAssistantConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: {
      config: {
        ...config,
        aiAssistantConfig: {
          ...aiConfig,
          aiAssistantMaxReplies: 4,
          aiBusinessContext: "Synthetic business context",
          aiAssistantAllowedTopics: ["informações", "catálogo"],
          aiAssistantFallbackMessage: "Posso ajudar com informações.",
          aiAssistantHandoffPrompt: "Deseja falar com uma pessoa?",
        },
        aiIntentQualification,
      } as Prisma.InputJsonValue,
    },
  });
  await prisma.conversationRuntimeState.update({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
    data: { answers: {} },
  });
}

async function waitForAutomationParticipation(clientId: string) {
  let participation = await prisma.event.findFirst({ where: { clientId, eventName: "chatbot.automation_participated.v1" } });
  for (let attempt = 0; attempt < 50 && !participation; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 20));
    participation = await prisma.event.findFirst({ where: { clientId, eventName: "chatbot.automation_participated.v1" } });
  }
  return participation;
}

function setWebhookControllerTestHooks(hooks: unknown) {
  (globalThis as typeof globalThis & { __re7WebhookControllerTestHooks?: unknown }).__re7WebhookControllerTestHooks = hooks;
}

function clearWebhookControllerTestHooks() {
  delete (globalThis as typeof globalThis & { __re7WebhookControllerTestHooks?: unknown }).__re7WebhookControllerTestHooks;
}

function deferred<T = void>() {
  let resolve!: (value: T | PromiseLike<T>) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((resolvePromise, rejectPromise) => {
    resolve = resolvePromise;
    reject = rejectPromise;
  });
  return { promise, resolve, reject };
}

async function withTimeout<T>(promise: Promise<T>, label: string, ms = 1000): Promise<T> {
  let timeout: NodeJS.Timeout | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<T>((_, reject) => {
        timeout = setTimeout(() => reject(new Error(`Timed out waiting for ${label}`)), ms);
      }),
    ]);
  } finally {
    if (timeout) clearTimeout(timeout);
  }
}

function metaWebhook(params: { phoneNumberId: string; waId: string; text: string; timestamp: Date; messageId?: string }) {
  return {
    object: "whatsapp_business_account",
    entry: [
      {
        id: "synthetic-waba",
        changes: [
          {
            field: "messages",
            value: {
              messaging_product: "whatsapp",
              metadata: { phone_number_id: params.phoneNumberId, display_phone_number: "5581999000000" },
              contacts: [{ wa_id: params.waId, profile: { name: "Synthetic Contact" } }],
              messages: [
                {
                  from: params.waId,
                  id: params.messageId ?? `wamid.${crypto.randomUUID()}`,
                  timestamp: String(Math.floor(params.timestamp.getTime() / 1000)),
                  type: "text",
                  text: { body: params.text },
                },
              ],
            },
          },
        ],
      },
    ],
  };
}

function capturedWebWorkerAccount(params: {
  client: { id: string; clientKey: string; status: string };
  account: {
    id: string;
    clientId: string;
    channelAccountId: string;
    metadata: unknown;
    enabled: boolean;
    runtimeEnabled: boolean;
    inboundPersistenceEnabled: boolean;
    automationEnabled: boolean;
    outboundEnabled: boolean;
    status: string;
  };
  overrides?: Record<string, unknown>;
}) {
  return {
    id: params.account.id,
    clientId: params.account.clientId,
    tenantKey: params.client.clientKey,
    channelAccountId: params.account.channelAccountId,
    metadata: params.account.metadata,
    enabled: params.account.enabled,
    runtimeEnabled: params.account.runtimeEnabled,
    inboundPersistenceEnabled: params.account.inboundPersistenceEnabled,
    automationEnabled: params.account.automationEnabled,
    outboundEnabled: params.account.outboundEnabled,
    status: params.account.status,
    clientStatus: params.client.status,
    lifecycle: readWebSessionLifecycle(params.account.metadata),
    ...params.overrides,
  };
}

async function deliverWebWorkerInbound(params: {
  client: { id: string; clientKey: string; status: string };
  account: Parameters<typeof capturedWebWorkerAccount>[0]["account"];
  waId: string;
  stanzaId: string;
  capturedOverrides?: Record<string, unknown>;
  timestamp?: Date;
}) {
  await handleWebSessionMessagesUpsert({
    prisma,
    account: capturedWebWorkerAccount({
      client: params.client,
      account: params.account,
      overrides: params.capturedOverrides,
    }) as never,
    event: {
      type: "notify",
      messages: [{
        key: { id: params.stanzaId, remoteJid: `${params.waId}@s.whatsapp.net`, fromMe: false },
        messageTimestamp: Math.floor((params.timestamp ?? new Date()).getTime() / 1000),
        message: { conversation: "1" },
      }],
    },
  });
}

test("Demo incident: policy-ineligible Meta observation cannot block eligible Web automation for the same stanza", async () => {
  const synthetic = await fixture("demo-hybrid-inbound-policy");
  const stanzaId = "AC44D70432A205C6B36D137B98A3C5B5";
  const metaMessageId = `wamid.${Buffer.from(`${synthetic.waId}-${stanzaId}`).toString("base64")}`;
  const metaAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "meta", channel: "whatsapp" },
  });
  const webAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "web_session", channel: "whatsapp" },
  });
  await prisma.channelAccount.update({
    where: { id: metaAccount.id },
    data: { enabled: false, runtimeEnabled: false, automationEnabled: false, outboundEnabled: false },
  });
  const runtimeBeforeMeta = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: synthetic.client.id, waId: synthetic.waId } },
  });
  const sendsBefore = sends;

  await receiveWebhook(metaWebhook({
    phoneNumberId: synthetic.phoneNumberId,
    waId: synthetic.waId,
    text: "1",
    timestamp: new Date(),
    messageId: metaMessageId,
  }), { requestId: "demo-meta-policy-ineligible", route: "/webhook", method: "POST", rawBodyLength: 0 });

  const runtimeAfterMeta = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: synthetic.client.id, waId: synthetic.waId } },
  });
  assert.equal(runtimeAfterMeta.flow, runtimeBeforeMeta.flow);
  assert.equal(runtimeAfterMeta.chatbotNodeId, runtimeBeforeMeta.chatbotNodeId);
  assert.deepEqual(runtimeAfterMeta.answers, runtimeBeforeMeta.answers);
  assert.equal(sends, sendsBefore);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_INELIGIBLE_EVENT } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 0);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: "flow.runtime_coherence.cleared" } }), 0);

  await deliverWebWorkerInbound({
    client: synthetic.client,
    account: webAccount,
    waId: synthetic.waId,
    stanzaId,
  });

  assert.equal(sends, sendsBefore + 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 1);
  assert.equal(await prisma.outboundMessage.count({ where: { clientId: synthetic.client.id } }), 1);
});

test("Syer legacy Meta identity without an operational ChannelAccount cannot block eligible Web automation", async () => {
  const synthetic = await fixture("syer-legacy-meta-incomplete");
  const stanzaId = "AC38B75487A556EF797A413A3765EB4A";
  const metaMessageId = `wamid.${Buffer.from(`${synthetic.waId}-${stanzaId}`).toString("base64")}`;
  const metaAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "meta", channel: "whatsapp" },
  });
  const webAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "web_session", channel: "whatsapp" },
  });
  await prisma.channelAccount.delete({ where: { id: metaAccount.id } });
  const sendsBefore = sends;

  await receiveWebhook(metaWebhook({
    phoneNumberId: synthetic.phoneNumberId,
    waId: synthetic.waId,
    text: "1",
    timestamp: new Date(),
    messageId: metaMessageId,
  }), { requestId: "syer-meta-operational-account-missing", route: "/webhook", method: "POST", rawBodyLength: 0 });

  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 0);
  assert.equal(sends, sendsBefore);
  await deliverWebWorkerInbound({
    client: synthetic.client,
    account: webAccount,
    waId: synthetic.waId,
    stanzaId,
  });
  assert.equal(sends, sendsBefore + 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 1);
});

test("Syer lifecycle: restored policy is reread by the same live Web connection before ownership", async () => {
  const synthetic = await fixture("syer-live-policy-refresh", { outboundEnabled: false });
  const connectionSnapshot = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "web_session", channel: "whatsapp" },
  });
  await prisma.channelAccount.update({
    where: { id: connectionSnapshot.id },
    data: {
      enabled: true,
      runtimeEnabled: true,
      inboundPersistenceEnabled: true,
      automationEnabled: true,
      outboundEnabled: true,
      status: "connected",
      metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
    },
  });
  const sendsBefore = sends;
  await deliverWebWorkerInbound({
    client: synthetic.client,
    account: connectionSnapshot,
    waId: synthetic.waId,
    stanzaId: "AC55D70432A205C6B36D137B98A3C5B5",
  });

  assert.equal(sends, sendsBefore + 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 1);
  assert.equal(await prisma.outboundMessage.count({ where: { clientId: synthetic.client.id } }), 1);
});

test("SECULT lifecycle: connected authority replaces a reconnecting snapshot before persistence and runtime window mutation", async () => {
  const synthetic = await fixture("secult-live-readiness-refresh", {
    status: "pending",
    metadata: {
      webSession: {
        desiredState: "CONNECTED",
        observedState: "RECONNECTING",
        reconnectCount: 1,
        lastErrorCode: "connection_open_timeout",
      },
    },
  });
  const connectionSnapshot = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "web_session", channel: "whatsapp" },
  });
  const inboundAt = new Date("2026-12-16T14:08:08.000Z");
  await prisma.channelAccount.update({
    where: { id: connectionSnapshot.id },
    data: {
      status: "connected",
      metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
    },
  });
  await deliverWebWorkerInbound({
    client: synthetic.client,
    account: connectionSnapshot,
    waId: synthetic.waId,
    stanzaId: "AC66D70432A205C6B36D137B98A3C5B5",
    timestamp: inboundAt,
  });

  const inbound = await prisma.inboundMessage.findFirstOrThrow({
    where: { clientId: synthetic.client.id, externalMessageId: "AC66D70432A205C6B36D137B98A3C5B5" },
  });
  const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: synthetic.client.id, waId: synthetic.waId } },
  });
  assert.equal(inbound.externalMessageId, "AC66D70432A205C6B36D137B98A3C5B5");
  assert.equal(runtime.lastInboundAt?.toISOString(), inboundAt.toISOString());
  assert.equal(runtime.windowIsOpen, true);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 1);
});

test("a policy disabled after connection remains fail-closed before hybrid ownership and runtime effects", async () => {
  const synthetic = await fixture("web-live-policy-concurrent-disable");
  const webAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: synthetic.client.id, provider: "web_session", channel: "whatsapp" },
  });
  const runtimeBefore = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: synthetic.client.id, waId: synthetic.waId } },
  });
  await prisma.channelAccount.update({
    where: { id: webAccount.id },
    data: { automationEnabled: false, inboundPersistenceEnabled: true },
  });
  const sendsBefore = sends;
  await deliverWebWorkerInbound({
    client: synthetic.client,
    account: webAccount,
    waId: synthetic.waId,
    stanzaId: "AC77D70432A205C6B36D137B98A3C5B5",
  });

  const runtimeAfter = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: synthetic.client.id, waId: synthetic.waId } },
  });
  assert.equal(sends, sendsBefore);
  assert.equal(await prisma.inboundMessage.count({ where: { clientId: synthetic.client.id, externalMessageId: "AC77D70432A205C6B36D137B98A3C5B5" } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 0);
  assert.equal(runtimeAfter.updatedAt.toISOString(), runtimeBefore.updatedAt.toISOString());
  assert.deepEqual(runtimeAfter.answers, runtimeBefore.answers);
});

test("hybrid inbound completion waits for the reactive provider result to become terminal", async () => {
  const synthetic = await fixture("hybrid-completion-terminality");
  await prisma.tenantMetaConfig.create({
    data: {
      clientId: synthetic.client.id,
      phoneNumberId: synthetic.phoneNumberId,
      wabaId: "synthetic-waba",
      businessToken: "synthetic-token",
      rawPayload: { publicWhatsappIdentity: { canonicalNumber: "5581999000000" } },
    },
  });
  const stanzaId = "AC99D70432A205C6B36D137B98A3C5B5";
  const metaMessageId = `wamid.${Buffer.from(`${synthetic.waId}-${stanzaId}`).toString("base64")}`;
  const providerEntered = deferred<void>();
  const providerResult = deferred<Response>();
  const previousFetch = globalThis.fetch;
  globalThis.fetch = (async () => {
    providerEntered.resolve();
    return providerResult.promise;
  }) as typeof fetch;
  try {
    const processing = receiveWebhook(metaWebhook({
      phoneNumberId: synthetic.phoneNumberId,
      waId: synthetic.waId,
      text: "1",
      timestamp: new Date(),
      messageId: metaMessageId,
    }), { requestId: "hybrid-completion-terminality", route: "/webhook", method: "POST", rawBodyLength: 0 });
    await withTimeout(providerEntered.promise, "reactive provider entry");
    assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 0);
    providerResult.resolve(new Response(JSON.stringify({ ok: true, externalMessageId: "synthetic-terminal-send" }), { status: 200 }));
    await processing;
    assert.equal(await prisma.event.count({ where: { clientId: synthetic.client.id, eventName: HYBRID_INBOUND_COMPLETED_EVENT } }), 1);
  } finally {
    globalThis.fetch = previousFetch;
  }
});

async function waitForAsyncReply() {
  await new Promise((resolve) => setTimeout(resolve, 80));
}

test("accepted Meta handoff survives the HUMAN/WAITING queue-assignment revision before its confirmation outbound", async () => {
  const fixture = await metaHandoffFixture("accepted-confirmation");
  const isolatedTenant = await metaHandoffFixture("accepted-confirmation-isolated");
  const beforeSends = sends;
  const webhook = metaWebhook({
    phoneNumberId: fixture.phoneNumberId,
    waId: fixture.waId,
    text: "sim",
    timestamp: new Date(),
  });
  const inboundMessageId = webhook.entry[0]!.changes[0]!.value.messages[0]!.id;

  await receiveWebhook(webhook, {
    requestId: "accepted-handoff-confirmation",
    route: "/webhook",
    method: "POST",
    rawBodyLength: 0,
  });

  const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
  });
  const queueEvents = await prisma.event.findMany({
    where: { clientId: fixture.client.id, eventName: { startsWith: "queue.assignment." } },
  });
  assert.equal(
    queueEvents[0]?.eventName,
    "queue.assignment.round_robin_applied",
    JSON.stringify(queueEvents[0]?.payloadJson)
  );
  assert.equal(runtime.mode, "HUMAN");
  assert.equal(runtime.status, "IN_PROGRESS");
  assert.equal(runtime.handoffStatus, "ACTIVE");
  const idempotencyKey = `ai.handoff.confirmation.${inboundMessageId}`;
  const outbound = await prisma.outboundMessage.findFirst({
    where: {
      clientId: fixture.client.id,
      OR: [
        { messageId: { contains: idempotencyKey } },
        { requestId: { contains: idempotencyKey } },
      ],
    },
  });
  const event = await prisma.event.findFirst({
    where: {
      clientId: fixture.client.id,
      eventName: "outbound.text.sent",
      OR: [
        { messageId: { contains: idempotencyKey } },
        { requestId: { contains: idempotencyKey } },
      ],
    },
  });
  const accepted = await prisma.event.findFirst({
    where: {
      clientId: fixture.client.id,
      eventName: "ai.orchestrator.handoff_confirmation.accepted",
      messageId: inboundMessageId,
    },
  });
  assert.equal((accepted?.payloadJson as Record<string, unknown> | null)?.mode, "HUMAN");
  assert.equal((accepted?.payloadJson as Record<string, unknown> | null)?.status, "IN_PROGRESS");
  assert.equal(sends, beforeSends + 1);
  assert.ok(outbound);
  assert.equal(outbound.status, "SENT");
  assert.equal(outbound.provider, "meta");
  assert.ok(event);
  assert.equal(
    await prisma.event.count({
      where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" },
    }),
    0
  );
  const isolatedRuntime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: {
      clientId_waId: {
        clientId: isolatedTenant.client.id,
        waId: isolatedTenant.waId,
      },
    },
  });
  assert.equal(isolatedRuntime.mode, "BOT");
  assert.equal(isolatedRuntime.handoffStatus, "NONE");
  assert.equal(
    await prisma.outboundMessage.count({ where: { clientId: isolatedTenant.client.id } }),
    0
  );
});

test("accepted Meta handoff keeps the late-inbound fence and records a sanitized confirmation failure", async () => {
  const fixture = await metaHandoffFixture("accepted-confirmation-late");
  const beforeSends = sends;
  const webhook = metaWebhook({
    phoneNumberId: fixture.phoneNumberId,
    waId: fixture.waId,
    text: "sim",
    timestamp: new Date(),
  });
  const inboundMessageId = webhook.entry[0]!.changes[0]!.value.messages[0]!.id;
  const idempotencyKey = `ai.handoff.confirmation.${inboundMessageId}`;
  setWebhookControllerTestHooks({
    beforePassiveWindowRevalidation: async (params: {
      clientId: string;
      waId: string;
      messageId: string;
    }) => {
      if (params.messageId !== idempotencyKey) return;
      await prisma.conversationRuntimeState.update({
        where: { clientId_waId: { clientId: params.clientId, waId: params.waId } },
        data: {
          lastInboundMessageId: `later-${crypto.randomUUID()}`,
          lastInboundAt: new Date(Date.now() - 1),
          windowIsOpen: true,
          windowExpiresAt: new Date(Date.now() + 60_000),
        },
      });
    },
  });
  try {
    await receiveWebhook(webhook, {
      requestId: "accepted-handoff-confirmation-late",
      route: "/webhook",
      method: "POST",
      rawBodyLength: 0,
    });
  } finally {
    clearWebhookControllerTestHooks();
  }

  const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
  });
  assert.equal(runtime.mode, "HUMAN");
  assert.equal(runtime.handoffStatus, "ACTIVE");
  assert.equal(sends, beforeSends);
  assert.equal(
    await prisma.outboundMessage.count({
      where: { clientId: fixture.client.id, messageId: { contains: idempotencyKey } },
    }),
    0
  );
  const failure = await prisma.event.findFirstOrThrow({
    where: {
      clientId: fixture.client.id,
      eventName: "ai.orchestrator.handoff_confirmation.outbound_failed",
      messageId: idempotencyKey,
    },
  });
  assert.deepEqual(Object.keys(failure.payloadJson as Record<string, unknown>).sort(), [
    "action",
    "clientId",
    "clientKey",
    "correlationId",
    "errorBody",
    "idempotencyKey",
    "inboundMessageId",
    "requestId",
    "waId",
  ]);
  assert.equal((failure.payloadJson as Record<string, unknown>).errorBody, "late_reply_dropped");
  assert.equal((failure.payloadJson as Record<string, unknown>).inboundMessageId, inboundMessageId);
  assert.equal((failure.payloadJson as Record<string, unknown>).idempotencyKey, idempotencyKey);
});

test("independent Meta handoff preserves prior AI participation without creating another one", async () => {
  const fixture = await metaHandoffFixture("handoff-prior-ai-participation");
  const conversation = await prisma.conversation.findUniqueOrThrow({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } } });
  await prisma.event.create({
    data: {
      clientId: fixture.client.id,
      conversationId: conversation.id,
      requestId: `prior-ai-${crypto.randomUUID()}`,
      eventName: "chatbot.automation_participated.v1",
      payloadJson: { schemaVersion: 1, automationProfile: "AI_ORCHESTRATOR", effectAuthority: "outbound_text_sent", cycleId: "prior-cycle", protocol: "CVT-PRIOR-AI" },
    },
  });
  await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "sim", timestamp: new Date() }), { requestId: "handoff-prior-ai-participation", route: "/webhook", method: "POST", rawBodyLength: 0 });
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
});

test("deterministic qualification replies prove AI conversational participation once per cycle", async () => {
  const fixture = await metaHandoffFixture("ai-qualification-participation");
  await configureConversationalFixture(fixture, {
    aiAssistantIntentCatalog: [],
    aiQualification: {
      enabled: true,
      slots: [{ key: "tipo", type: "enum", required: true, allowedValues: ["uso próprio", "revenda"], question: "Uso próprio ou revenda?" }],
    },
  });
  const beforeSends = sends;
  await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "Olá", timestamp: new Date() }), { requestId: "ai-qualification-participation-1", route: "/webhook", method: "POST", rawBodyLength: 0 });
  const participation = await waitForAutomationParticipation(fixture.client.id);
  assert.ok(participation);
  assert.equal((participation.payloadJson as Record<string, unknown>).automationProfile, "AI_ORCHESTRATOR");
  assert.equal((participation.payloadJson as Record<string, unknown>).effectAuthority, "outbound_text_sent");
  assert.equal(sends, beforeSends + 1);
  const response = await prisma.event.findFirstOrThrow({ where: { clientId: fixture.client.id, eventName: "ai.assistant.responded" }, orderBy: { createdAt: "desc" } });
  assert.equal((response.payloadJson as Record<string, unknown>).source, "qualification");

  await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "revenda", timestamp: new Date(Date.now() + 1_000) }), { requestId: "ai-qualification-participation-2", route: "/webhook", method: "POST", rawBodyLength: 0 });
  await new Promise((resolve) => setTimeout(resolve, 400));
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
});

test("a first AI-only inbound binds participation and report identity to the newly persisted conversation and cycle", async () => {
  const fixture = await metaHandoffFixture("ai-first-contact-authority");
  await configureConversationalFixture(fixture, {
    aiAssistantIntentCatalog: [],
    aiQualification: {
      enabled: true,
      slots: [{ key: "tipo", type: "enum", required: true, allowedValues: ["uso próprio", "revenda"], question: "Uso próprio ou revenda?" }],
    },
  });
  await prisma.conversationRuntimeState.deleteMany({ where: { clientId: fixture.client.id } });
  await prisma.conversation.deleteMany({ where: { clientId: fixture.client.id } });
  assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: fixture.client.id } }), 0);
  assert.equal(await prisma.contact.count({ where: { clientId: fixture.client.id } }), 0);
  assert.equal(await prisma.lead.count({ where: { tenantId: fixture.client.id } }), 0);

  const webhook = metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "Olá", timestamp: new Date() });
  const beforeSends = sends;
  await receiveWebhook(webhook, { requestId: "ai-first-contact-authority", route: "/webhook", method: "POST", rawBodyLength: 0 });
  const participation = await waitForAutomationParticipation(fixture.client.id);
  assert.ok(participation);
  assert.equal(sends, beforeSends + 1);

  const conversations = await prisma.conversation.findMany({ where: { clientId: fixture.client.id } });
  assert.equal(conversations.length, 1);
  const conversation = conversations[0]!;
  const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
  });
  const cycle = (runtime.answers as Record<string, unknown>).operationalProtocol as Record<string, unknown>;
  assert.equal(typeof cycle.cycleId, "string");
  assert.equal(participation.conversationId, conversation.id);
  assert.equal((participation.payloadJson as Record<string, unknown>).cycleId, cycle.cycleId);
  assert.equal((participation.payloadJson as Record<string, unknown>).automationProfile, "AI_ORCHESTRATOR");
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "conversation.protocol.started" } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
  assert.equal(await prisma.contactChannelIdentity.count({
    where: {
      clientId: fixture.client.id,
      provider: "meta",
      channelAccountId: fixture.phoneNumberId,
      externalUserHash: hashWhatsAppExternalUser(fixture.waId),
    },
  }), 1);
  const reportContacts = await loadCompletedServiceContacts(prisma, fixture.client.id, [conversation.id]);
  assert.equal(reportContacts.get(conversation.id)?.contactPhone, fixture.waId);
  assert.equal(reportContacts.get(conversation.id)?.contactUnavailableReason, null);

  await receiveWebhook(webhook, { requestId: "ai-first-contact-authority-replay", route: "/webhook", method: "POST", rawBodyLength: 0 });
  await new Promise((resolve) => setTimeout(resolve, 300));
  assert.equal(await prisma.conversation.count({ where: { clientId: fixture.client.id } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "conversation.protocol.started" } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
  assert.equal(sends, beforeSends + 1);
});

test("a first Meta visual-flow inbound binds participation to the newly persisted conversation and cycle", async () => {
  const scenario = await fixture("visual-first-contact-authority");
  await prisma.conversationRuntimeState.deleteMany({ where: { clientId: scenario.client.id } });
  await prisma.conversation.deleteMany({ where: { clientId: scenario.client.id } });
  assert.equal(await prisma.conversation.count({ where: { clientId: scenario.client.id } }), 0);
  assert.equal(await prisma.conversationRuntimeState.count({ where: { clientId: scenario.client.id } }), 0);

  const beforeSends = sends;
  const observedAt = new Date();
  const webhook = metaWebhook({
    phoneNumberId: scenario.phoneNumberId,
    waId: scenario.waId,
    text: "1",
    timestamp: observedAt,
  });
  await receiveWebhook(webhook, {
    requestId: "visual-first-contact-authority",
    route: "/webhook",
    method: "POST",
    rawBodyLength: 0,
  });
  const participation = await waitForAutomationParticipation(scenario.client.id);
  assert.ok(participation);

  const conversation = await prisma.conversation.findFirstOrThrow({
    where: { clientId: scenario.client.id, waId: scenario.waId },
  });
  const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: scenario.client.id, waId: scenario.waId } },
  });
  const cycle = (runtime.answers as Record<string, unknown>).operationalProtocol as Record<string, unknown>;
  assert.equal(sends, beforeSends + 1);
  assert.equal((participation.payloadJson as Record<string, unknown>).automationProfile, "VISUAL_FLOW");
  assert.equal((participation.payloadJson as Record<string, unknown>).effectAuthority, "visual_flow_committed");
  assert.equal((participation.payloadJson as Record<string, unknown>).cycleId, cycle.cycleId);
  assert.equal(participation.conversationId, conversation.id);

  const admin = await prisma.user.create({
    data: {
      clientId: scenario.client.id,
      name: "Visual report authority admin",
      email: `${scenario.client.clientKey}-admin@example.test`,
      role: "ADMIN",
      isActive: true,
    },
  });
  const sessionId = `${admin.id}-session`;
  await prisma.appAuthSession.create({
    data: { id: sessionId, clientId: scenario.client.id, userId: admin.id, expiresAt: buildAppAuthSessionExpiresAt() },
  });
  const reportResponse = await originalFetch(
    `${reportBaseUrl}/app/reports/conversations?from=${encodeURIComponent(new Date(observedAt.getTime() - 60_000).toISOString())}&to=${encodeURIComponent(new Date(observedAt.getTime() + 60_000).toISOString())}`,
    { headers: { authorization: `Bearer ${issueClientAuthToken(admin, sessionId)}` } },
  );
  assert.equal(reportResponse.status, 200);
  const report = await reportResponse.json() as {
    conversations: Array<{ conversationId: string; automationProfiles: string[]; automationProven: boolean }>;
  };
  const projected = report.conversations.find((item) => item.conversationId === conversation.id);
  assert.ok(projected);
  assert.equal(projected.automationProven, true);
  assert.deepEqual(projected.automationProfiles, ["VISUAL_FLOW"]);

  await receiveWebhook(webhook, {
    requestId: "visual-first-contact-authority-replay",
    route: "/webhook",
    method: "POST",
    rawBodyLength: 0,
  });
  assert.equal(await prisma.conversation.count({ where: { clientId: scenario.client.id } }), 1);
  assert.equal(await prisma.event.count({
    where: { clientId: scenario.client.id, eventName: "chatbot.automation_participated.v1" },
  }), 1);
});

test("deterministic intent catalog replies prove AI conversational participation without invoking the generator", async () => {
  const fixture = await metaHandoffFixture("ai-intent-catalog-participation");
  await configureConversationalFixture(fixture, {
    aiAssistantIntentCatalog: [{
      key: "catalogo",
      title: "Catálogo",
      topics: ["catalogo", "catálogo"],
      response: "Nosso catálogo está disponível para consulta.",
      preQualification: true,
    }],
    aiQualification: null,
  });
  let generatorCalls = 0;
  const beforeSends = sends;
  setWebhookControllerTestHooks({
    generateControlledAssistantReply: async () => {
      generatorCalls += 1;
      throw new Error("intent_catalog_must_not_call_generator");
    },
  });
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "Quero ver o catálogo", timestamp: new Date() }), { requestId: "ai-intent-catalog-participation", route: "/webhook", method: "POST", rawBodyLength: 0 });
    const participation = await waitForAutomationParticipation(fixture.client.id);
    assert.ok(participation);
    assert.equal((participation.payloadJson as Record<string, unknown>).automationProfile, "AI_ORCHESTRATOR");
    assert.equal((participation.payloadJson as Record<string, unknown>).effectAuthority, "outbound_text_sent");
    assert.equal(generatorCalls, 0);
    assert.equal(sends, beforeSends + 1);
    const matched = await prisma.event.findFirstOrThrow({ where: { clientId: fixture.client.id, eventName: "ai.intent_catalog.matched" } });
    assert.equal((matched.payloadJson as Record<string, unknown>).hasResponse, true);
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("AI participation remains bound to the execution cycle when a successor cycle wins the runtime CAS", async () => {
  const fixture = await metaHandoffFixture("ai-cycle-authority");
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const aiConfig = config.aiAssistantConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: { config: { ...config, aiAssistantConfig: { ...aiConfig, aiAssistantMaxReplies: 2, aiBusinessContext: "Synthetic business context", aiAssistantAllowedTopics: ["informações"], aiAssistantFallbackMessage: "Posso ajudar com informações.", aiAssistantHandoffPrompt: "Deseja falar com uma pessoa?" } } as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } }, data: { answers: {} } });
  let executionCycleId: string | null = null;
  const successorCycle = { protocol: "CVT-SUCCESSOR001", cycleId: `successor-${crypto.randomUUID()}`, issuedAt: new Date(Date.now() + 1_000).toISOString(), source: "concurrent_test" };
  setWebhookControllerTestHooks({
    generateControlledAssistantReply: async () => ({
      ok: true,
      text: "Informações confirmadas pela automação.",
      output: {
        reply: "Informações confirmadas pela automação.", intent: "information", stage: "triage", goal: "explain_general_topic", confidence: 0.95,
        missing_information: [], next_action: "answer", next_question: null, handoff_recommended: false, lead_temp: null, priority: null,
      },
    }),
    beforeAiParticipationPersistence: async ({ clientId, waId, cycleId }: { clientId: string; waId: string; cycleId: string }) => {
      if (clientId !== fixture.client.id || waId !== fixture.waId || executionCycleId) return;
      const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({ where: { clientId_waId: { clientId, waId } }, select: { answers: true } });
      executionCycleId = cycleId;
      await prisma.conversationRuntimeState.update({ where: { clientId_waId: { clientId, waId } }, data: { answers: { ...(runtime.answers as Record<string, unknown>), operationalProtocol: successorCycle } as Prisma.InputJsonValue } });
    },
  });
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "O que preciso sobre informações?", timestamp: new Date() }), { requestId: "ai-cycle-authority", route: "/webhook", method: "POST", rawBodyLength: 0 });
    let participation = await prisma.event.findFirst({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } });
    for (let attempt = 0; attempt < 50 && !participation; attempt += 1) { await new Promise((resolve) => setTimeout(resolve, 20)); participation = await prisma.event.findFirst({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }); }
    assert.ok(executionCycleId); assert.ok(participation);
    assert.equal(participation.conversationId, (await prisma.conversation.findUniqueOrThrow({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } } })).id);
    assert.equal((participation.payloadJson as Record<string, unknown>).automationProfile, "AI_ORCHESTRATOR");
    assert.equal((participation.payloadJson as Record<string, unknown>).effectAuthority, "outbound_text_sent");
    assert.equal((participation.payloadJson as Record<string, unknown>).cycleId, executionCycleId);
    assert.notEqual((participation.payloadJson as Record<string, unknown>).cycleId, successorCycle.cycleId);
  } finally { clearWebhookControllerTestHooks(); }
});

test("AI no-reply commits participation, recovers Meta identity after writer failure, and replays no effects", async () => {
  const fixture = await metaHandoffFixture("ai-no-reply-identity-replay");
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const aiConfig = config.aiAssistantConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: { config: { ...config, aiAssistantConfig: { ...aiConfig, aiAssistantMaxReplies: 2, aiBusinessContext: "Synthetic business context", aiAssistantAllowedTopics: ["informações"], aiAssistantFallbackMessage: "Posso ajudar com informações.", aiAssistantHandoffPrompt: "Deseja falar com uma pessoa?" } } as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
    data: { answers: {} },
  });
  const webhook = metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "O que preciso sobre informações?", timestamp: new Date() });
  let writerAttempts = 0;
  let assistantCalls = 0;
  const beforeSends = sends;
  setWebhookControllerTestHooks({
    beforeMetaContactIdentityPersistence: async () => {
      writerAttempts += 1;
      if (writerAttempts === 1) throw new Error("synthetic_identity_writer_failure");
    },
    generateControlledAssistantReply: async () => {
      assistantCalls += 1;
      return {
        ok: true,
        text: "",
        output: {
          reply: "", intent: "information", stage: "qualification", goal: "identify_need", confidence: 0.9,
          missing_information: [], next_action: "no_reply", next_question: null, handoff_recommended: false, lead_temp: "morno", priority: "media",
        },
      };
    },
  });
  try {
    await receiveWebhook(webhook, { requestId: "ai-no-reply-identity-first", route: "/webhook", method: "POST", rawBodyLength: 0 });
    assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: fixture.client.id, provider: "meta", channelAccountId: fixture.phoneNumberId } }), 0);
    assert.equal(await prisma.inboundMessage.count({ where: { clientId: fixture.client.id } }), 1);
    assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "billing.receptive_session.created" } }), 1);
    let participation = await prisma.event.findFirst({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } });
    for (let attempt = 0; attempt < 50 && !participation; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 20));
      participation = await prisma.event.findFirst({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } });
    }
    assert.ok(participation);
    assert.equal((participation.payloadJson as Record<string, unknown>).effectAuthority, "orchestrator_state_committed");
    assert.equal(sends, beforeSends);

    await receiveWebhook(webhook, { requestId: "ai-no-reply-identity-replay", route: "/webhook", method: "POST", rawBodyLength: 0 });
    assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: fixture.client.id, provider: "meta", channelAccountId: fixture.phoneNumberId } }), 1);
    assert.equal(await prisma.inboundMessage.count({ where: { clientId: fixture.client.id } }), 1);
    assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "billing.receptive_session.created" } }), 1);
    assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
    assert.equal(assistantCalls, 1);
    assert.equal(sends, beforeSends);
    const conversation = await prisma.conversation.findUniqueOrThrow({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } } });
    assert.equal(conversation.provider, "meta");
    assert.equal(conversation.channelAccountId, fixture.phoneNumberId);
    const reportContacts = await loadCompletedServiceContacts(prisma, fixture.client.id, [conversation.id]);
    assert.equal(reportContacts.get(conversation.id)?.contactPhone, fixture.waId);
    assert.equal(reportContacts.get(conversation.id)?.contactUnavailableReason, null);
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("AI no-reply does not prove participation when the runtime write fence loses", async () => {
  const fixture = await metaHandoffFixture("ai-no-reply-cas-lost");
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const aiConfig = config.aiAssistantConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: { config: { ...config, aiAssistantConfig: { ...aiConfig, aiAssistantMaxReplies: 2, aiBusinessContext: "Synthetic business context", aiAssistantAllowedTopics: ["informações"], aiAssistantFallbackMessage: "Posso ajudar com informações.", aiAssistantHandoffPrompt: "Deseja falar com uma pessoa?" } } as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } }, data: { answers: {} } });
  const successorCycle = { protocol: "CVT-NOREPLY-SUCCESSOR", cycleId: `successor-${crypto.randomUUID()}`, issuedAt: new Date(Date.now() + 1_000).toISOString(), source: "concurrent_test" };
  setWebhookControllerTestHooks({
    generateControlledAssistantReply: async () => ({
      ok: true,
      text: "",
      output: { reply: "", intent: "information", stage: "qualification", goal: "identify_need", confidence: 0.9, missing_information: [], next_action: "no_reply", next_question: null, handoff_recommended: false, lead_temp: null, priority: null },
    }),
    beforeAiNoReplyStatePersistence: async ({ clientId, waId }: { clientId: string; waId: string }) => {
      const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({ where: { clientId_waId: { clientId, waId } }, select: { answers: true } });
      await prisma.conversationRuntimeState.update({ where: { clientId_waId: { clientId, waId } }, data: { answers: { ...(runtime.answers as Record<string, unknown>), operationalProtocol: successorCycle } as Prisma.InputJsonValue } });
    },
  });
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "O que preciso sobre informações?", timestamp: new Date() }), { requestId: "ai-no-reply-cas-lost", route: "/webhook", method: "POST", rawBodyLength: 0 });
    assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 0);
    const runtime = await prisma.conversationRuntimeState.findUniqueOrThrow({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } } });
    const answers = runtime.answers as Record<string, unknown>;
    const operationalProtocol = answers.operationalProtocol as Record<string, unknown>;
    assert.equal(operationalProtocol.cycleId, successorCycle.cycleId);
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("a rejected AI decision and its generic fallback do not prove AI participation", async () => {
  const fixture = await metaHandoffFixture("ai-rejected-generic-fallback");
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const aiConfig = config.aiAssistantConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: { config: { ...config, aiAssistantConfig: { ...aiConfig, aiAssistantMaxReplies: 2, aiBusinessContext: "Synthetic business context", aiAssistantAllowedTopics: ["informações"], aiAssistantFallbackMessage: "Posso ajudar com informações.", aiAssistantHandoffPrompt: "Deseja falar com uma pessoa?" } } as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({ where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } }, data: { answers: {} } });
  const beforeSends = sends;
  setWebhookControllerTestHooks({
    generateControlledAssistantReply: async () => ({ ok: false, reason: "synthetic_rejection" }),
  });
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "O que preciso sobre informações?", timestamp: new Date() }), { requestId: "ai-rejected-generic-fallback", route: "/webhook", method: "POST", rawBodyLength: 0 });
    for (let attempt = 0; attempt < 50 && sends === beforeSends; attempt += 1) await new Promise((resolve) => setTimeout(resolve, 20));
    assert.equal(sends, beforeSends + 1);
    assert.equal(await prisma.event.count({ where: { clientId: fixture.client.id, eventName: "chatbot.automation_participated.v1" } }), 0);
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("a Meta inbound preserves the exact Web Session identity tuple selected by the hybrid resolver through the report consumer", async () => {
  const fixture = await metaHandoffFixture("hybrid-report-identity");
  const webWaId = getBrazilNinthDigitVariant(fixture.waId);
  assert.ok(webWaId);
  const webAccountId = `web-hybrid-${crypto.randomUUID()}`;
  const publicNumber = "5584999000000";
  const conversation = await prisma.conversation.findUniqueOrThrow({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
  });
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: fixture.client.id } });
  const config = operational.config as Record<string, unknown>;
  const baseConfig = config.baseConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: fixture.client.id },
    data: {
      config: {
        ...config,
        baseConfig: { ...baseConfig, disableAutoReply: true },
        webSessionAuthorization: {
          status: "AUTHORIZED",
          authorizedNumberCanonical: publicNumber,
          authorizedNumberMasked: "****0000",
          authorizedNumberHash: "synthetic-hybrid-public-number",
          authorizedAt: new Date().toISOString(),
          authorizedBy: "integration-test",
        },
      } as Prisma.InputJsonValue,
    },
  });
  await prisma.channelAccount.create({
    data: {
      clientId: fixture.client.id,
      channel: "whatsapp",
      provider: "web_session",
      channelAccountId: webAccountId,
      enabled: true,
      runtimeEnabled: true,
      outboundEnabled: true,
      automationEnabled: true,
      status: "connected",
      metadata: { webSession: { desiredState: "CONNECTED", observedState: "CONNECTED" } },
    },
  });
  await prisma.conversationRuntimeState.update({
    where: { clientId_waId: { clientId: fixture.client.id, waId: fixture.waId } },
    data: {
      waId: webWaId,
      waIdCanonical: webWaId,
      provider: "web_session",
      channelAccountId: webAccountId,
      answers: {},
    },
  });
  await prisma.conversation.update({
    where: { id: conversation.id },
    data: {
      waId: webWaId,
      waIdCanonical: webWaId,
      phoneNumberId: null,
      channel: "whatsapp",
      provider: "web_session",
      channelAccountId: webAccountId,
      externalUserHash: hashWhatsAppExternalUser(webWaId),
      externalUserRef: webWaId,
      legacyWaId: webWaId,
    },
  });

  const previousShadowWrite = process.env.MULTICHANNEL_SHADOW_WRITE;
  const previousShadowStrict = process.env.MULTICHANNEL_SHADOW_STRICT;
  process.env.MULTICHANNEL_SHADOW_WRITE = "true";
  process.env.MULTICHANNEL_SHADOW_STRICT = "true";
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: fixture.phoneNumberId, waId: fixture.waId, text: "Mensagem híbrida", timestamp: new Date() }), { requestId: "hybrid-report-identity", route: "/webhook", method: "POST", rawBodyLength: 0 });
  } finally {
    if (previousShadowWrite === undefined) delete process.env.MULTICHANNEL_SHADOW_WRITE;
    else process.env.MULTICHANNEL_SHADOW_WRITE = previousShadowWrite;
    if (previousShadowStrict === undefined) delete process.env.MULTICHANNEL_SHADOW_STRICT;
    else process.env.MULTICHANNEL_SHADOW_STRICT = previousShadowStrict;
  }

  const persistedConversation = await prisma.conversation.findUniqueOrThrow({ where: { id: conversation.id } });
  assert.equal(persistedConversation.waId, webWaId);
  assert.equal(persistedConversation.provider, "web_session");
  assert.equal(persistedConversation.channelAccountId, webAccountId);
  assert.equal(persistedConversation.externalUserHash, hashWhatsAppExternalUser(webWaId));
  const persistedRuntime = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: fixture.client.id, waId: webWaId } },
  });
  assert.equal(persistedRuntime.provider, "web_session");
  assert.equal(persistedRuntime.channelAccountId, webAccountId);
  assert.equal(await prisma.conversation.count({ where: { clientId: fixture.client.id } }), 1);
  assert.equal((await prisma.conversationMetrics.findUniqueOrThrow({ where: { conversationId: conversation.id } })).conversationId, conversation.id);
  const identity = await prisma.contactChannelIdentity.findFirstOrThrow({
    where: {
      clientId: fixture.client.id,
      provider: "web_session",
      channelAccountId: webAccountId,
      externalUserHash: hashWhatsAppExternalUser(webWaId),
    },
  });
  assert.equal(identity.legacyWaId, webWaId);
  assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: fixture.client.id, provider: "meta" } }), 0);
  const reportContacts = await loadCompletedServiceContacts(prisma, fixture.client.id, [conversation.id]);
  assert.equal(reportContacts.get(conversation.id)?.contactPhone, webWaId);
  assert.equal(reportContacts.get(conversation.id)?.contactUnavailableReason, null);
});

test("Meta identity reconciliation preserves a concurrent anonymization under the shared identity lock", async () => {
  const f = await metaHandoffFixture("identity-anonymized-race");
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: f.client.id } });
  const config = operational.config as Record<string, unknown>;
  const baseConfig = config.baseConfig as Record<string, unknown>;
  await prisma.tenantOperationalConfig.update({
    where: { clientId: f.client.id },
    data: { config: { ...config, baseConfig: { ...baseConfig, disableAutoReply: true } } as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({
    where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
    data: { answers: {} },
  });
  setWebhookControllerTestHooks({
    beforeMetaIdentityReconciliation: async ({ clientId, waId }: { clientId: string; waId: string }) => {
      await prisma.conversation.update({
        where: { clientId_waId: { clientId, waId } },
        data: { anonymizedAt: new Date(), externalUserHash: null, legacyWaId: null },
      });
    },
  });
  try {
    await receiveWebhook(metaWebhook({ phoneNumberId: f.phoneNumberId, waId: f.waId, text: "1", timestamp: new Date() }), { requestId: "identity-anonymized-race", route: "/webhook", method: "POST", rawBodyLength: 0 });
    assert.equal(await prisma.inboundMessage.count({ where: { clientId: f.client.id } }), 1);
    assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: f.client.id } }), 0);
    assert.ok((await prisma.conversation.findUniqueOrThrow({ where: { clientId_waId: { clientId: f.client.id, waId: f.waId } } })).anonymizedAt);
    await new Promise((resolve) => setTimeout(resolve, 300));
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("API to WEB handler keeps chatbot node recoverable when window closes before provider", async () => {
  const f = await fixture("closed");
  const beforeSends = sends;
  await receiveWebhook(
    metaWebhook({
      phoneNumberId: f.phoneNumberId,
      waId: f.waId,
      text: "1",
      timestamp: new Date(Date.now() - 25 * 60 * 60 * 1000),
    }),
    { requestId: "api-web-window-closed", route: "/webhook", method: "POST", rawBodyLength: 0 }
  );
  await waitForAsyncReply();
  const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
  });
  assert.equal(sends, beforeSends);
  assert.equal(row.chatbotNodeId, "menu");
  assert.equal(row.chatbotActive, true);
  assert.equal(await prisma.outboundMessage.count({ where: { clientId: f.client.id, status: "SENT" } }), 0);
  assert.equal(
    await prisma.event.count({
      where: { clientId: f.client.id, eventName: "chatbot.automation_participated.v1" },
    }),
    0,
  );
  assert.deepEqual((row.answers as Record<string, unknown>).preserved, true);
});

test("API to WEB handler restores chatbot node when time closes window before sender revalidation", async () => {
  const f = await fixture("expires-time");
  const beforeSends = sends;
  const rollbackFinished = deferred<{ restored: boolean; reason: string }>();
  const originalDateNow = Date.now;
  let revalidationHits = 0;
  let versionAtRevalidation: number | undefined;
  let windowExpiresAtAtRevalidation: Date | null | undefined;
  setWebhookControllerTestHooks({
    beforePassiveWindowRevalidation: async (params: { clientId: string | null; waId: string; messageId: string }) => {
      if (params.clientId !== f.client.id || params.waId !== f.waId) return;
      revalidationHits += 1;
      const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
        where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
        select: { version: true, windowIsOpen: true, windowExpiresAt: true, answers: true },
      });
      assert.equal(row.windowIsOpen, true);
      assert.ok(row.windowExpiresAt);
      assert.deepEqual((row.answers as Record<string, unknown>).preserved, true);
      versionAtRevalidation = row.version;
      windowExpiresAtAtRevalidation = row.windowExpiresAt;
      Date.now = () => row.windowExpiresAt!.getTime() + 1000;
    },
    beforeChatbotReplyProgressRollback: async (params: { clientId: string | null; waId: string; messageId: string; reason: string }) => {
      if (params.clientId !== f.client.id || params.waId !== f.waId) return;
      assert.equal(params.reason, "window_closed");
      const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
        where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
        select: { version: true, windowIsOpen: true, windowExpiresAt: true },
      });
      assert.equal(row.version, versionAtRevalidation);
      assert.equal(row.windowIsOpen, true);
      assert.equal(row.windowExpiresAt?.toISOString(), windowExpiresAtAtRevalidation?.toISOString());
    },
    afterChatbotReplyProgressRollback: (params: { clientId: string | null; waId: string; messageId: string; reason: string; restored: boolean }) => {
      if (params.clientId === f.client.id && params.waId === f.waId) {
        rollbackFinished.resolve({ restored: params.restored, reason: params.reason });
      }
    },
  });
  try {
    await receiveWebhook(
      metaWebhook({ phoneNumberId: f.phoneNumberId, waId: f.waId, text: "1", timestamp: new Date(originalDateNow()) }),
      { requestId: "api-web-window-expire-time", route: "/webhook", method: "POST", rawBodyLength: 0 }
    );
    const rollback = await withTimeout(rollbackFinished.promise, "chatbot rollback after clock expiration");
    Date.now = originalDateNow;
    const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
      where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
    });
    assert.equal(revalidationHits, 1);
    assert.equal(rollback.reason, "window_closed");
    assert.equal(rollback.restored, true);
    assert.equal(sends, beforeSends);
    assert.equal(row.windowIsOpen, true);
    assert.equal(row.windowExpiresAt?.toISOString(), windowExpiresAtAtRevalidation?.toISOString());
    assert.equal(row.chatbotNodeId, "menu");
    assert.equal(row.chatbotActive, true);
    assert.equal(row.mode, "BOT");
    assert.equal(await prisma.outboundMessage.count({ where: { clientId: f.client.id, status: "SENT" } }), 0);
    assert.equal(
      await prisma.event.count({
        where: { clientId: f.client.id, eventName: "chatbot.automation_participated.v1" },
      }),
      0,
    );
    assert.equal(await prisma.inboundMessage.count({ where: { clientId: f.client.id } }), 1);
    assert.deepEqual((row.answers as Record<string, unknown>).preserved, true);
  } finally {
    Date.now = originalDateNow;
    clearWebhookControllerTestHooks();
  }
});

test("API to WEB handler preserves human intervention when window expires before sender revalidation", async () => {
  const f = await fixture("expires-human");
  const beforeSends = sends;
  const rollbackFinished = deferred<{ restored: boolean; reason: string }>();
  let revalidationHits = 0;
  let humanInterventionApplied = false;
  setWebhookControllerTestHooks({
    beforePassiveWindowRevalidation: async (params: { clientId: string | null; waId: string; messageId: string }) => {
      if (params.clientId !== f.client.id || params.waId !== f.waId) return;
      revalidationHits += 1;
      await prisma.conversationRuntimeState.update({
        where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
        data: { windowIsOpen: false, windowExpiresAt: new Date(Date.now() - 1000) },
      });
    },
    beforeChatbotReplyProgressRollback: async (params: { clientId: string | null; waId: string; messageId: string; reason: string }) => {
      if (params.clientId !== f.client.id || params.waId !== f.waId) return;
      humanInterventionApplied = true;
      await prisma.conversationRuntimeState.update({
        where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
        data: {
          mode: "HUMAN",
          status: "WAITING",
          flow: null,
          flowStep: null,
          chatbotNodeId: null,
          chatbotActive: false,
          answers: { preserved: true, humanIntervention: true },
          version: { increment: 1 },
        },
      });
    },
    afterChatbotReplyProgressRollback: (params: { clientId: string | null; waId: string; messageId: string; reason: string; restored: boolean }) => {
      if (params.clientId === f.client.id && params.waId === f.waId) {
        rollbackFinished.resolve({ restored: params.restored, reason: params.reason });
      }
    },
  });
  try {
    await receiveWebhook(
      metaWebhook({ phoneNumberId: f.phoneNumberId, waId: f.waId, text: "1", timestamp: new Date() }),
      { requestId: "api-web-window-expire-human", route: "/webhook", method: "POST", rawBodyLength: 0 }
    );
    const rollback = await withTimeout(rollbackFinished.promise, "chatbot rollback CAS");
    const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
      where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
    });
    assert.equal(revalidationHits, 1);
    assert.equal(humanInterventionApplied, true);
    assert.equal(rollback.reason, "window_closed");
    assert.equal(rollback.restored, false);
    assert.equal(sends, beforeSends);
    assert.equal(row.mode, "HUMAN");
    assert.equal(row.status, "WAITING");
    assert.equal(row.chatbotNodeId, null);
    assert.equal(row.chatbotActive, false);
    assert.deepEqual(row.answers, { preserved: true, humanIntervention: true });
    assert.equal(await prisma.outboundMessage.count({ where: { clientId: f.client.id, status: "SENT" } }), 0);
    assert.equal(
      await prisma.event.count({
        where: { clientId: f.client.id, eventName: "chatbot.automation_participated.v1" },
      }),
      0,
    );
  } finally {
    clearWebhookControllerTestHooks();
  }
});

test("API to WEB handler advances chatbot node when window remains open", async () => {
  const f = await fixture("open");
  const beforeSends = sends;
  await receiveWebhook(
    metaWebhook({ phoneNumberId: f.phoneNumberId, waId: f.waId, text: "1", timestamp: new Date() }),
    { requestId: "api-web-window-open", route: "/webhook", method: "POST", rawBodyLength: 0 }
  );
  await waitForAsyncReply();
  const row = await prisma.conversationRuntimeState.findUniqueOrThrow({
    where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
  });
  assert.equal(sends, beforeSends + 1);
  assert.equal(row.chatbotNodeId, null);
  assert.equal(row.chatbotActive, false);
  assert.equal(await prisma.outboundMessage.count({ where: { clientId: f.client.id, status: "SENT" } }), 1);
});

test("Meta inbound confirms a department choice only after the committed runtime transition", async () => {
  const f = await fixture("department-choice-commit");
  await prisma.channelAccount.deleteMany({ where: { clientId: f.client.id, provider: "meta" } });
  await prisma.channelAccount.create({
    data: {
      clientId: f.client.id,
      provider: "meta",
      channel: "whatsapp",
      channelAccountId: f.phoneNumberId,
      enabled: true,
      runtimeEnabled: true,
      inboundPersistenceEnabled: true,
      outboundEnabled: true,
      automationEnabled: true,
      status: "connected",
      tokenStatus: "configured",
    },
  });
  const department = await prisma.department.create({
    data: {
      clientId: f.client.id,
      name: "Reporting choice",
      slug: `reporting-choice-${crypto.randomUUID()}`,
      isActive: true,
    },
  });
  await prisma.departmentBusinessHour.createMany({
    data: Array.from({ length: 7 }, (_, weekday) => ({
      clientId: f.client.id,
      departmentId: department.id,
      weekday,
      startMinute: 0,
      endMinute: 1440,
    })),
  });
  await prisma.tenantOperationalConfig.deleteMany({ where: { clientId: f.client.id } });
  await prisma.tenantOperationalConfig.create({
    data: {
      clientId: f.client.id,
      config: {
        timezone: "America/Fortaleza",
        baseConfig: {
          allowlist: [f.waId],
          handoffAttendantWaid: "5581888888888",
          defaultLanguage: "pt_BR",
          disableAutoReply: false,
        },
      },
    },
  });
  const definition = {
    start: "menu",
    nodes: {
      menu: {
        type: "menu",
        text: "Menu",
        options: [{ label: "Info", next: "info", departmentId: department.id }],
      },
      info: { type: "text", text: "Informacoes gerais." },
    },
  };
  const validated = validateChatbotFlowDefinition(definition);
  assert.equal(validated.ok, true);
  if (!validated.ok) throw new Error("invalid committed-choice definition");
  const flow = await prisma.chatbotFlow.findFirstOrThrow({ where: { clientId: f.client.id, entryPoint: true } });
  await prisma.chatbotFlow.update({
    where: { id: flow.id },
    data: { definition: validated.definition as unknown as Prisma.InputJsonValue },
  });
  await prisma.conversationRuntimeState.update({
    where: { clientId_waId: { clientId: f.client.id, waId: f.waId } },
    data: {
      answers: {
        preserved: true,
        chatbotRuntime: {
          flowStructureHash: getChatbotFlowStructureHash(validated.definition),
          flowStartNodeId: validated.definition.start,
        },
      },
    },
  });

  const payload = metaWebhook({ phoneNumberId: f.phoneNumberId, waId: f.waId, text: "1", timestamp: new Date() });
  await receiveWebhook(payload, {
    requestId: "api-web-department-choice-commit",
    route: "/webhook",
    method: "POST",
    rawBodyLength: 0,
  });
  let accepted: Awaited<ReturnType<typeof prisma.event.findMany>> = [];
  for (let attempt = 0; attempt < 50 && accepted.length === 0; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 20));
    accepted = await prisma.event.findMany({
      where: { clientId: f.client.id, eventName: "chatbot.department_choice.accepted.v1" },
    });
  }
  assert.equal(accepted.length, 1);
  assert.equal((accepted[0]?.payloadJson as Record<string, unknown>).departmentId, department.id);
  assert.equal(typeof (accepted[0]?.payloadJson as Record<string, unknown>).cycleId, "string");
  const operationalChoices = await prisma.event.findMany({ where: { clientId: f.client.id, eventName: "chatbot.operational_choice.accepted.v1" } });
  const automationParticipation = await prisma.event.findMany({ where: { clientId: f.client.id, eventName: "chatbot.automation_participated.v1" } });
  assert.equal(operationalChoices.length, 1);
  assert.equal(automationParticipation.length, 1);
  assert.equal((operationalChoices[0]?.payloadJson as Record<string, unknown>).cycleId, (accepted[0]?.payloadJson as Record<string, unknown>).cycleId);
  assert.equal((automationParticipation[0]?.payloadJson as Record<string, unknown>).automationProfile, "VISUAL_FLOW");
  const channelIdentity = await prisma.contactChannelIdentity.findFirstOrThrow({
    where: {
      clientId: f.client.id,
      channel: "whatsapp",
      provider: "meta",
      channelAccountId: f.phoneNumberId,
    },
  });
  assert.equal(channelIdentity.contactId, null);
  assert.equal(channelIdentity.legacyWaId, f.waId);
  await prisma.contactChannelIdentity.delete({ where: { id: channelIdentity.id } });
  await receiveWebhook(payload, { requestId: "api-web-department-choice-commit-replay", route: "/webhook", method: "POST", rawBodyLength: 0 });
  assert.equal(await prisma.contactChannelIdentity.count({ where: { clientId: f.client.id, provider: "meta", channelAccountId: f.phoneNumberId } }), 1);
  assert.equal(await prisma.inboundMessage.count({ where: { clientId: f.client.id } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: f.client.id, eventName: "chatbot.automation_participated.v1" } }), 1);
  assert.equal(await prisma.event.count({ where: { clientId: f.client.id, eventName: "chatbot.operational_choice.accepted.v1" } }), 1);
});

test("Inbox unsupported Meta keeps a visible placeholder until exact Web content is available", async () => {
  const scenario = await fixture("inbox-unsupported");
  const unrelated = await fixture("inbox-unsupported-other-tenant");
  const webAccount = await prisma.channelAccount.findFirstOrThrow({
    where: { clientId: scenario.client.id, provider: "web_session", channel: "whatsapp" },
  });
  const metaId = (stanza: string) => `wamid.${Buffer.from(`${scenario.waId}-${stanza}`).toString("base64")}`;
  const pushUnsupported = async (stanza: string, subtype: string, code: number) => {
    const event = metaWebhook({ ...scenario, text: "", timestamp: new Date(), messageId: metaId(stanza) });
    const [change] = event.entry[0]!.changes;
    const [message] = change!.value.messages;
    const { text: _text, ...envelope } = message!;
    await receiveWebhook({
      ...event,
      entry: [{ ...event.entry[0], changes: [{ ...change, value: {
        ...change!.value,
        messages: [{ ...envelope, type: "unsupported", unsupported: { type: subtype }, errors: [{ code }] }],
      } }] }],
    }, { requestId: `test-${subtype}-${stanza}`, route: "/webhook", method: "POST", rawBodyLength: 0 });
  };
  const admin = await prisma.user.create({ data: {
    clientId: scenario.client.id, name: "Inbox admin", email: `${scenario.client.clientKey}@example.test`, role: "ADMIN", isActive: true,
  } });
  const sessionId = `${admin.id}-session`;
  await prisma.appAuthSession.create({
    data: { id: sessionId, clientId: scenario.client.id, userId: admin.id, expiresAt: buildAppAuthSessionExpiresAt() },
  });
  const timeline = async () => {
    const response = await originalFetch(`${reportBaseUrl}/app/conversation/${scenario.waId}`, {
      headers: { authorization: `Bearer ${issueClientAuthToken(admin, sessionId)}` },
    });
    assert.equal(response.status, 200);
    const body = await response.json() as { items: Array<{ messageId: string; inboxContentIdentity?: { kind: string } }> };
    return body.items;
  };
  const operational = await prisma.tenantOperationalConfig.findUniqueOrThrow({ where: { clientId: scenario.client.id } });
  await prisma.tenantOperationalConfig.update({
    where: { clientId: scenario.client.id },
    data: { config: { ...(operational.config as Prisma.InputJsonObject), allowAutomationConversationsInInbox: true } },
  });
  const runtimeWhere = { clientId_waId: { clientId: scenario.client.id, waId: scenario.waId } };
  const runtimeBefore = await prisma.conversationRuntimeState.findUniqueOrThrow({ where: runtimeWhere });
  const sendsBefore = sends;
  const technical = "ABCDEF011111111111";
  const metaFirst = "ABCDEF022222222222";
  const webFirst = "ABCDEF033333333333";
  const concurrent = "ABCDEF044444444444";
  const unknown = "ABCDEF055555555555";

  await pushUnsupported(technical, "edit", 131051);
  await pushUnsupported(unknown, "unrecognized", 131060);
  await pushUnsupported(metaFirst, "media_placeholder", 131051);
  await pushUnsupported(metaFirst, "media_placeholder", 131051);
  assert.deepEqual(await prisma.conversationRuntimeState.findUniqueOrThrow({ where: runtimeWhere }), runtimeBefore);
  assert.equal(sends, sendsBefore);
  assert.equal(await prisma.event.count({ where: { clientId: scenario.client.id, eventName: HYBRID_INBOUND_CLAIM_EVENT } }), 0);
  assert.equal(await prisma.event.count({ where: { clientId: scenario.client.id, eventName: "billing.receptive_session.created" } }), 0);
  await prisma.inboundMessage.create({ data: {
    clientId: unrelated.client.id, waId: scenario.waId, waIdCanonical: scenario.waId,
    provider: "web_session", channel: "whatsapp", externalMessageId: metaFirst, messageId: "unrelated-counterpart",
    type: "TEXT", bodyText: "Outra organização", allowlistHit: true,
  } });
  assert.equal((await timeline()).filter((item) => item.messageId === metaId(metaFirst)).length, 1);
  const deliver = (stanzaId: string) => deliverWebWorkerInbound({
    client: scenario.client, account: webAccount, waId: scenario.waId, stanzaId,
  });
  await deliver(metaFirst);
  await deliver(webFirst);
  await pushUnsupported(webFirst, "media_placeholder", 131051);
  await Promise.all([pushUnsupported(concurrent, "media_placeholder", 131051), deliver(concurrent)]);
  await deliver(concurrent);

  const inboundMetric = async () => (await prisma.conversationMetrics.findFirst({
    where: { clientId: scenario.client.id }, select: { totalMessages: true },
  }))?.totalMessages ?? 0;
  const metricBeforeMeta = await inboundMetric();
  const submitMetaText = (stanza: string) => receiveWebhook(metaWebhook({
    ...scenario, text: "1", timestamp: new Date(), messageId: metaId(stanza),
  }), { requestId: `media-content-${stanza}`, route: "/webhook", method: "POST", rawBodyLength: 0 });
  for (const [stanza, order] of [
    ["ABCDEF066666666666", "placeholder-first"],
    ["ABCDEF077777777777", "content-first"],
    ["ABCDEF088888888888", "concurrent"],
  ] as const) {
    const placeholder = () => pushUnsupported(stanza, "media_placeholder", 131051);
    let originalRowId: string | undefined;
    if (order === "placeholder-first") {
      await placeholder();
      originalRowId = (await prisma.inboundMessage.findUniqueOrThrow({
        where: { clientId_messageId: { clientId: scenario.client.id, messageId: metaId(stanza) } },
      })).id;
      await submitMetaText(stanza);
    } else if (order === "content-first") {
      await submitMetaText(stanza);
      await placeholder();
    } else {
      await Promise.all([placeholder(), submitMetaText(stanza)]);
    }
    await Promise.all([placeholder(), submitMetaText(stanza)]);
    const matching = await prisma.inboundMessage.findMany({
      where: { clientId: scenario.client.id, messageId: metaId(stanza) },
    });
    assert.equal(matching.length, 1, order);
    if (originalRowId) assert.equal(matching[0]?.id, originalRowId);
    assert.equal(matching[0]?.type, "TEXT", order);
    assert.equal(matching[0]?.bodyText, "1", order);
    assert.notEqual((matching[0]?.rawPayload as Record<string, unknown>)?.inboxUnsupportedPlaceholder, true, order);
  }
  assert.equal(await inboundMetric(), metricBeforeMeta + 3, "each promoted or original Meta message increments activity once");
  const items = await timeline();
  assert.equal(items.some((item) => item.messageId === metaId(technical)), false);
  assert.equal(items.some((item) => item.messageId === metaId(unknown)), true);
  for (const stanza of [metaFirst, webFirst, concurrent]) {
    assert.equal(items.some((item) => item.messageId === metaId(stanza)), false);
    assert.equal(items.filter((item) => item.messageId.endsWith(stanza) &&
      item.inboxContentIdentity?.kind === "preserved").length, 1);
  }
});
