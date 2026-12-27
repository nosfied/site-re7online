import { persistCampaignProviderStatus } from "../campaigns/campaignProviderStatusPersistence.js";
import { campaignFailureDiagnostic } from "../campaigns/campaignFailureDiagnostic.js";
import { createReactiveBotTextOutboundMessage } from "./reactiveBotOutbound.js";
import { sanitizeHandoffConfirmationOutboundError } from "./handoffConfirmationOutbound.js";
import { updateRuntimeIfUnchanged } from "../conversation/runtimeWriteFence.js";
import { IncomingMessage, ServerResponse } from "node:http";
import crypto from "node:crypto";
import { Prisma, MessageStatus, MessageType } from "@prisma/client";
import { env, normalizeWaId } from "../config/env.js";
import { normalizeWebhook } from "../domain/whatsapp/normalizeWebhook.js";
import { NormalizedMessage } from "../domain/whatsapp/types.js";
import { logger } from "../logger/logger.js";
import { runtimeStorage as storage } from "../storage/runtimeStorage.js";
import { makeConversationKey } from "../storage/conversationKey.js";
import { StoredRecord } from "../storage/storage.js";
import { WhatsAppWebhookPayload } from "./whatsapp.types.js";
import { runFlowExecutor, runMidDemoFlowExecutor, runPostDemoFlowExecutor } from "./flowExecutor.js";
import { acquireConversationMutex } from "./conversationMutex.js";
import { sendTemplateMessage, sendTextMessage } from "./whatsapp.client.js";
import { getPrisma } from "../db.js";
import { resolveDepartmentOperationalQueue } from "../departments/operationalQueue.js";
import {
  applyAdminCommand,
  activateHumanHandoff,
  decideOutboundPolicy,
  detectIntent,
  getHandoffStatus,
  getOrCreateConversation,
  getOrCreateOutboundConversation,
  handleHandoff,
  logConversationIntent,
  logConversationWindow,
  markTemplateNeeded,
  shouldAutoReply,
  shouldRunLegacyHandoffAutomation,
  shouldStartQuoteSite,
  updateInbound,
  updateInboundMeta,
  updateOutbound,
  isWindowOpen,
} from "../conversation/conversation.service.js";
import { shouldResetClosedConversationForBotReentry } from "../conversation/automationRuntime.js";
import { persistAcceptedHandoffTransition } from "../conversation/acceptedHandoffTransition.js";
import {
  ensureActiveServiceCycle,
  getActiveServiceCycle,
  recordServiceCycleEvent,
  withServiceCycleSnapshot,
} from "../conversation/serviceCycle.js";
import { createAgentBrain } from "../agent/agent.factory.js";
import {
  buildHandoffConfirmationPrompt,
  buildAssistantLimitReachedReply,
  buildAiHandoffCrmArtifacts,
  buildContextualContinuationReply,
  buildContextualFallbackReply,
  buildSafeResponse,
  buildAssistantFallbackGuidance,
  buildTenantIntentCatalogReply,
  buildTenantIntentDetailCaptureReply,
  buildTenantIntentOrchestratorOutput,
  calculateHandoffScore,
  classifyAssistantFallback,
  classifyContextualFallback,
  classifyEducationalIntent,
  classifyPendingOfferResponse,
  canEvaluateHandoffRecommendation,
  classifyRisk,
  enrichCrmFromOrchestrator,
  generateControlledAssistantReply,
  getAiAssistantState,
  isContextualAck,
  resolveTenantIntent,
  resolveOrchestratorAction,
  resolveContextualContinuationTopic,
  shouldSendHandoffConfirmationPrompt,
  type ControlledAssistantResult,
  type ResolvedTenantIntent,
  updateAiMemory,
} from "../agent/controlledAssistant.js";
import {
  DEFAULT_MEDIA_QUALIFICATION_SLOT_VALUE,
  applyMediaHandoffToQualificationState,
  buildQualificationCrmArtifacts,
  getInitialQualificationState,
  handleQualificationTurn,
  type AiQualificationSchema,
} from "../agent/qualification.js";
import {
  parseTemplateCommand,
  resolveTemplateKey,
} from "./templateCommand.js";
import {
  isAiAssistantConfigured,
  normalizeTenantMediaHandoffPolicy,
  type TenantConfig,
} from "../config/tenantConfig.js";
import {
  resolveWhatsappMediaPolicy,
  isWhatsappMediaAllowed,
  isWhatsappMediaKind,
  type AutomationFlagsSettings,
  type PlanLimitsSettings,
} from "../config/tenantOperationalConfig.js";
import {
  resolveFallbackTemplate,
  resolveTemplateForIntent,
  sendTemplate,
  shouldRetryWithFallback,
} from "../services/outboundTemplateService.js";
import { resolveTenantOutboundCredentials } from "./tenantCredentials.js";
import { resolveWhatsappMetaTenantRuntimeConfig } from "./tenantMetaRuntimeConfig.js";
import {
  buildMetaUsageEventPayload,
  recordMetaUsageLedgerEvent,
} from "../billing/metaUsageLedger.js";
import { recordActiveMessageDeliveryIfNeeded } from "../billing/activeMessageBilling.js";
import { recordReceptiveSessionIfNeeded } from "../billing/receptiveSessionMeter.js";
import { parseProviderStatusTimestamp, shouldApplyProviderStatus } from "../campaigns/campaignDeliveryTruth.js";
import {
  ConversationIntent,
  ConversationState,
} from "../conversation/conversation.types.js";

import {
  claimHybridInboundLogicalMessage,
  extractUnderlyingWhatsAppStanzaId,
  evaluateHybridInboundAutomationEligibility,
  markHybridInboundLogicalMessageCompleted,
  markHybridInboundLogicalMessageFailedRetryable,
  markHybridInboundProviderIoStarted,
  markHybridInboundRuntimeEffectStarted,
} from "../channels/hybridInboundDedupe.js";
import { resolveTenant, TenantResolutionError } from "../tenancy/tenantResolver.js";
import { resolveEffectiveWhatsappOutboundTransport } from "../crm/crmConversationStart.js";
import { prepareAcceptedCampaignReturnConversation, resolveInboundConversationIdentity } from "../channels/inboundConversationIdentity.js";
import { ensureLeadForConversation, upsertLeadFromCapture } from "../crm/lead.service.js";
import { runWhatsAppDualReadShadow } from "../channels/whatsappDualReadShadow.js";
import {
  clearChatbotRuntime,
  extractChatbotFlowId,
  getInitialChatbotAwaitingNodeId,
  validateChatbotFlowDefinition,
  type ChatbotExecutionEvent,
  type ChatbotExecutionResult,
  type ChatbotPendingHandoff,
} from "../chatbot/chatbotFlow.js";
import {
  persistAcceptedDepartmentChoice,
  persistAutomationParticipation,
  persistFirstOperationalChoice,
} from "../chatbot/chatbotDepartmentChoiceLedger.js";
import { executeChatbotFlowWithConsent } from "../chatbot/chatbotConsentRuntime.js";
import { resolveDepartmentAwareHandoff } from "../chatbot/departmentAwareHandoff.js";
import {
  applyFlowIntentClassificationToContext,
  classifyFreeTextFlowIntent,
} from "../chatbot/intentClassifier.js";
import {
  getDefaultDepartment,
  persistConversationWindow,
  persistEvent,
  persistInboundMessage,
  persistOutboundMessage,
} from "../db/persist.js";
import { resolveOperationalDepartmentId } from "../bootstrap/defaultOperationalDepartment.js";
import { checkUsageGate } from "../usage/usageGate.js";
import { canonicalizeBrazilWaId } from "../utils/waid.js";
import { recordConversationInboundMetrics } from "../metrics/conversationMetrics.js";
import { buildInboxMessageMedia } from "../http/inboxMedia.js";
import { extractMessageLocation } from "../inbox/messageLocation.js";
import { INBOX_UNSUPPORTED_PLACEHOLDER, withInboxMessageVisibility, type InboxMessageVisibility } from "../inbox/messageVisibility.js";
import { publishRealtimeEvent } from "../realtime/hub.js";
import {
  buildWhatsAppMultichannelIdentity,
  buildWhatsAppMultichannelShadowPatch,
  isWhatsAppMultichannelShadowWriteEnabled,
  safeApplyWhatsAppMultichannelShadow,
} from "../channels/whatsappMultichannelShadowWrite.js";
import { ensureCampaignOutboundConversation } from "../campaigns/campaignOutboundConversation.js";
import { parseOutboundReturnDestination } from "../routing/outboundReturnDestination.js";
import { persistWhatsappContactChannelIdentity } from "../channels/whatsappContactIdentity.js";
import { withHybridConversationIdentityLock } from "../channels/hybridConversationIdentityLock.js";

type WebhookControllerTestHooks = {
  beforePassiveWindowRevalidation?: (params: {
    clientId: string | null;
    waId: string;
    messageId: string;
  }) => Promise<void> | void;
  beforeChatbotReplyProgressRollback?: (params: {
    clientId: string | null;
    waId: string;
    messageId: string;
    reason: string;
  }) => Promise<void> | void;
  afterChatbotReplyProgressRollback?: (params: {
    clientId: string | null;
    waId: string;
    messageId: string;
    reason: string;
    restored: boolean;
  }) => Promise<void> | void;
  beforeAiParticipationPersistence?: (params: { clientId: string; waId: string; conversationId: string; cycleId: string }) => Promise<void> | void;
  beforeMetaIdentityReconciliation?: (params: { clientId: string; waId: string; messageId: string }) => Promise<void> | void;
  beforeMetaContactIdentityPersistence?: (params: { clientId: string; waId: string; messageId: string }) => Promise<void> | void;
  beforeAiNoReplyStatePersistence?: (params: { clientId: string; waId: string; conversationId: string; cycleId: string }) => Promise<void> | void;
  generateControlledAssistantReply?: (input: Parameters<typeof generateControlledAssistantReply>[0]) => Promise<ControlledAssistantResult>;
};

function getWebhookControllerTestHooks(): WebhookControllerTestHooks | undefined {
  if (env.ENV !== "test") return undefined;
  return (globalThis as typeof globalThis & { __re7WebhookControllerTestHooks?: WebhookControllerTestHooks })
    .__re7WebhookControllerTestHooks;
}

const agentBrain = createAgentBrain();
const adminTemplateDedup = new Map<string, number>();
const ADMIN_TEMPLATE_TTL_MS = 10 * 60 * 1000;
const conversationVersionByWaId = new Map<string, { version: number; lastInboundAt?: string }>();
const DEFAULT_QUOTA_BLOCKED_TEXT =
  "No momento atingimos o limite de atendimentos automáticos do mês.\n" +
  "Para seguir com prioridade, fale com um atendente.";

function seedQualificationNameFromProfile(params: {
  state: ConversationState;
  schema?: AiQualificationSchema | null;
  profileName?: string | null;
  nowIso: string;
}) {
  const profileName = String(params.profileName ?? "").replace(/\s+/g, " ").trim().slice(0, 120);
  const nameSlot = params.schema?.slots?.find((slot) => slot.crmMapping?.leadField === "name");
  if (!profileName || !nameSlot) return params.state;
  const currentQualification =
    params.state.answers?.aiQualification ?? getInitialQualificationState(params.schema, params.nowIso);
  if (currentQualification.completedSlots?.includes(nameSlot.key)) return params.state;
  const completedSlots = Array.from(new Set([...(currentQualification.completedSlots ?? []), nameSlot.key]));
  return {
    ...params.state,
    answers: {
      ...(params.state.answers ?? {}),
      flowContext: {
        ...(params.state.answers?.flowContext ?? {}),
        [nameSlot.crmMapping?.flowContextKey ?? nameSlot.key]: profileName,
      },
      aiQualification: {
        ...currentQualification,
        slots: {
          ...(currentQualification.slots ?? {}),
          [nameSlot.key]: profileName,
        },
        completedSlots,
        missingSlots: (currentQualification.missingSlots ?? []).filter((slot) => slot !== nameSlot.key),
        currentSlot: currentQualification.currentSlot === nameSlot.key ? null : currentQualification.currentSlot,
        updatedAt: params.nowIso,
      },
    },
  };
}

function canTreatPersonalDataAsQualificationEmail(params: {
  schema?: AiQualificationSchema | null;
  state: ConversationState;
  text: string;
}) {
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/i.test(params.text.trim())) return false;
  const currentSlotKey = params.state.answers?.aiQualification?.currentSlot;
  if (!currentSlotKey) return false;
  const currentSlot = params.schema?.slots?.find((slot) => slot.key === currentSlotKey);
  return currentSlot?.crmMapping?.leadField === "email";
}

function canBypassQualificationForTenantIntent(
  intent: ResolvedTenantIntent | null,
  state: ConversationState,
  text?: string | null
) {
  if (intent?.preQualification !== true) return false;
  const currentSlotKey = state.answers?.aiQualification?.currentSlot;
  if (!currentSlotKey) return true;
  const normalizedText = String(text ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s?]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!normalizedText) return false;
  const explicitQuestion =
    normalizedText.includes("?") ||
    /^(onde|qual|como|quando|quanto|tem|fica|posso|pode)\b/.test(normalizedText) ||
    /\b(onde fica|qual endereco|endereco|localizacao|horario|pagamento|entrega|frete|catalogo|preco|valor|valores|atendente|vendedora|humano)\b/.test(
      normalizedText
    );
  return explicitQuestion;
}

type RequestMeta = {
  requestId: string;
  rawBodyLength: number;
  ip?: string;
  route: string;
  method: string;
};

type PartnerOnboardingPayload = {
  event: string | null;
  whatsappBusinessAccountId: string | null;
  businessPortfolioId: string | null;
  businessId: string | null;
  phoneNumberId: string | null;
  displayPhoneNumber: string | null;
  rawKeys: string[];
};

function parseWebhookTimestampToDate(rawTimestamp: string | null | undefined) {
  const parsed = Number(rawTimestamp);
  if (Number.isFinite(parsed) && parsed > 0) {
    return new Date(parsed * 1000);
  }
  return new Date();
}

function addHoursIso(timestamp: string, hours: number) {
  const parsed = Date.parse(timestamp);
  const base = Number.isFinite(parsed) ? parsed : Date.now();
  return new Date(base + hours * 60 * 60 * 1000).toISOString();
}

function collectStringCandidates(
  input: unknown,
  matchers: RegExp[],
  acc = new Set<string>(),
  depth = 0
): string[] {
  if (depth > 4 || input == null) return Array.from(acc);
  if (Array.isArray(input)) {
    for (const item of input) {
      collectStringCandidates(item, matchers, acc, depth + 1);
    }
    return Array.from(acc);
  }
  if (typeof input !== "object") return Array.from(acc);

  for (const [key, value] of Object.entries(input as Record<string, unknown>)) {
    if (typeof value === "string" && matchers.some((matcher) => matcher.test(key))) {
      const trimmed = value.trim();
      if (trimmed) acc.add(trimmed);
    }
    if (value && typeof value === "object") {
      collectStringCandidates(value, matchers, acc, depth + 1);
    }
  }
  return Array.from(acc);
}

function extractPartnerOnboardingPayload(value: unknown): PartnerOnboardingPayload {
  const typedValue = value && typeof value === "object" ? (value as Record<string, unknown>) : {};
  const rawKeys = Object.keys(typedValue).sort();

  const wabaCandidates = collectStringCandidates(value, [
    /^waba(_id)?$/i,
    /^whatsapp_?business_?account_?id$/i,
    /^whatsappBusinessAccountId$/i,
  ]);
  const businessPortfolioCandidates = collectStringCandidates(value, [
    /^business_?portfolio_?id$/i,
    /^businessPortfolioId$/i,
  ]);
  const businessIdCandidates = collectStringCandidates(value, [
    /^business_?id$/i,
    /^businessId$/i,
  ]);
  const phoneNumberCandidates = collectStringCandidates(value, [
    /^phone_?number_?id$/i,
    /^display_?phone_?number$/i,
    /^displayPhoneNumber$/i,
  ]);

  return {
    event:
      typeof typedValue.event === "string" && typedValue.event.trim()
        ? typedValue.event.trim()
        : null,
    whatsappBusinessAccountId: wabaCandidates[0] ?? null,
    businessPortfolioId: businessPortfolioCandidates[0] ?? null,
    businessId: businessIdCandidates[0] ?? null,
    phoneNumberId:
      (typeof typedValue.metadata === "object" &&
      typedValue.metadata &&
      typeof (typedValue.metadata as Record<string, unknown>).phone_number_id === "string"
        ? String((typedValue.metadata as Record<string, unknown>).phone_number_id)
        : null) ??
      phoneNumberCandidates.find((item) => /^\d+$/.test(item)) ??
      null,
    displayPhoneNumber:
      phoneNumberCandidates.find((item) => !/^\d+$/.test(item)) ?? null,
    rawKeys,
  };
}

export function verifyWebhook(
  req: IncomingMessage,
  res: ServerResponse,
  meta?: Pick<RequestMeta, "requestId" | "route" | "method">
) {
  const url = new URL(req.url ?? "", `http://${req.headers.host ?? "localhost"}`);
  const mode = url.searchParams.get("hub.mode");
  const token = url.searchParams.get("hub.verify_token");
  const challenge = url.searchParams.get("hub.challenge");
  const tokenPrefix = token ? token.slice(0, 3) : "";

  if (mode !== "subscribe") {
    logger.warn({
      event: "webhook.verify.fail",
      reason: "mode",
      receivedMode: mode,
      receivedTokenPrefix: tokenPrefix,
      requestId: meta?.requestId,
      route: meta?.route,
      method: meta?.method,
    });
    res.writeHead(403, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "forbidden", reason: "mode" }));
    return;
  }

  if (token !== env.WHATSAPP_VERIFY_TOKEN) {
    logger.warn({
      event: "webhook.verify.fail",
      reason: "token",
      receivedMode: mode,
      receivedTokenPrefix: tokenPrefix,
      requestId: meta?.requestId,
      route: meta?.route,
      method: meta?.method,
    });
    res.writeHead(403, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "forbidden", reason: "token" }));
    return;
  }

  logger.info({
    event: "webhook.verify.success",
    requestId: meta?.requestId,
    route: meta?.route,
    method: meta?.method,
  });
  res.writeHead(200, { "Content-Type": "text/plain" });
  res.end(challenge ?? "");
}

export async function receiveWebhook(payload: unknown, meta?: RequestMeta) {
  return logger.withContext(
    {
      correlationId: crypto.randomUUID(),
      clientKey: null,
      waId: null,
      conversationKey: null,
    },
    async () => {
      const prisma = getPrisma();
      logger.info({
        event: "webhook.received",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });

      let appliedTenantConfig: Partial<TenantConfig> = {};
      let hasResolvedTenantConfig = false;
      let tenantConfigReadinessReasons: string[] = [];
      let tenantMetaChannelEnabled = false;
      let tenantMetaRuntimeEnabled = false;
      let tenantMetaAutomationEnabled = false;
      let tenantMetaOutboundEnabled = false;
      let tenantMetaInboundPersistenceEnabled = false;
      let tenantAutomaticHandoffEnabled = false;
      let tenantReactiveAutomationEnabled = false;
      let tenantAllowlist = (env.WHATSAPP_ALLOWLIST ?? [])
        .map((value: string) => normalizeWaId(value))
        .filter(Boolean);
      let tenantDefaultLanguage =
        env.OUTBOUND_TEMPLATE_DEFAULT_LANG ||
        "pt_BR";

      const isTenantReactiveOutboundReady = () =>
        hasResolvedTenantConfig &&
        tenantMetaChannelEnabled &&
        tenantMetaRuntimeEnabled &&
        tenantMetaAutomationEnabled &&
        tenantMetaOutboundEnabled;

      const tenantReactiveOutboundBlockReason = () => {
        if (!hasResolvedTenantConfig) return "tenant_db_config_incomplete";
        if (!tenantMetaChannelEnabled) return "tenant_channel_disabled";
        if (!tenantMetaRuntimeEnabled) return "tenant_runtime_disabled";
        if (!tenantMetaAutomationEnabled) return "tenant_reactive_automation_disabled";
        if (!tenantMetaOutboundEnabled) return "tenant_reactive_outbound_disabled";
        return null;
      };

      const attemptTemplateFallback = async (params: {
    waId: string;
    toE164: string;
    intent: ConversationIntent | undefined;
    messageId: string;
    reasonIfSkip?: string;
  }) => {
    if (!isTenantReactiveOutboundReady()) {
      const reason = tenantReactiveOutboundBlockReason() ?? "tenant_reactive_outbound_not_ready";
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        templateLang: env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason,
      });
      return;
    }
    if (!env.OUTBOUND_TEMPLATE_FALLBACK) {
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        templateLang: env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason: "fallback_disabled",
      });
      return;
    }
    if (!env.outboundEnabled) {
      logger.error({
        event: "outbound.template.failed",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        template: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        reason: "outbound_disabled",
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
      });
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        templateLang: env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason: "outbound_disabled",
      });
      return;
    }
    if (params.reasonIfSkip) {
      logger.error({
        event: "outbound.template.failed",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        template: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        reason: params.reasonIfSkip,
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
      });
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        templateLang: env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason: params.reasonIfSkip,
      });
      return;
    }
    const resolvedIntent = params.intent && params.intent !== "unknown";
    if (!resolvedIntent) {
      logger.error({
        event: "outbound.template.failed",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        template: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        reason: "intent_unresolved",
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
      });
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: env.OUTBOUND_TEMPLATE_DEFAULT_NAME,
        templateLang: env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason: "intent_unresolved",
      });
      return;
    }
    const templateConfig = resolveTemplateForIntent(params.intent, tenantClientKey);
    if (!templateConfig.name) {
      logger.error({
        event: "outbound.template.failed",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        template: "missing",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        reason: "template_missing",
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
      });
      await persistOutboundBlockedSafe({
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        templateName: null,
        templateLang: null,
        reason: "template_missing",
      });
      return;
    }
    const primaryResult = await sendTemplate({
      toE164: params.toE164,
      waId: params.waId,
      intent: params.intent,
      templateName: templateConfig.name,
      lang: templateConfig.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
      isFallback: false,
      requestId: meta?.requestId,
      rid: params.messageId,
      messageId: params.messageId,
      clientId: tenantClientId,
      clientKey: tenantClientKey,
    });
    await persistOutboundTemplateSafe({
      waId: params.waId,
      messageId: params.messageId,
      templateName: templateConfig.name,
      templateLang: templateConfig.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
      status: primaryResult.ok ? MessageStatus.SENT : MessageStatus.FAILED,
      errorBody: primaryResult.errorBody ?? null,
      metaMessageId: primaryResult.metaMessageId ?? null,
    });
    await persistEventSafe(
      primaryResult.ok ? "outbound.template.sent" : "outbound.template.failed",
      {
        template: templateConfig.name,
        language: templateConfig.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        status: primaryResult.status,
        errorBody: primaryResult.errorBody,
      },
      params.waId,
      params.messageId
    );
    if (primaryResult.ok && params.intent === "pricing") {
      await persistEventSafe(
        "lead.template.sent",
        {
          intent: "pricing",
          templateName: templateConfig.name,
          templateLang: templateConfig.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        },
        params.waId,
        params.messageId
      );
    }
    if (!primaryResult.ok && env.OUTBOUND_TEMPLATE_FALLBACK) {
      const fallback = resolveFallbackTemplate();
      if (
        shouldRetryWithFallback({
          currentName: templateConfig.name,
          currentLang: templateConfig.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
          fallbackName: fallback.name,
          fallbackLang: fallback.language,
          status: primaryResult.status,
          errorBody: primaryResult.errorBody,
        })
      ) {
        const fallbackResult = await sendTemplate({
          toE164: params.toE164,
          waId: params.waId,
          intent: params.intent,
          templateName: fallback.name,
          lang: fallback.language,
          isFallback: true,
          fallbackReason: "primary_failed",
          requestId: meta?.requestId,
          rid: params.messageId,
          messageId: params.messageId,
          clientId: tenantClientId,
          clientKey: tenantClientKey,
        });
        await persistOutboundTemplateSafe({
          waId: params.waId,
          messageId: params.messageId,
          templateName: fallback.name,
          templateLang: fallback.language,
          status: fallbackResult.ok ? MessageStatus.SENT : MessageStatus.FAILED,
          errorBody: fallbackResult.errorBody ?? null,
          metaMessageId: fallbackResult.metaMessageId ?? null,
        });
        await persistEventSafe(
          fallbackResult.ok ? "outbound.template.sent" : "outbound.template.failed",
          {
            template: fallback.name,
            language: fallback.language,
            status: fallbackResult.status,
            errorBody: fallbackResult.errorBody,
            isFallback: true,
          },
          params.waId,
          params.messageId
        );
        if (fallbackResult.ok && params.intent === "pricing") {
          await persistEventSafe(
            "lead.template.sent",
            {
              intent: "pricing",
              templateName: fallback.name,
              templateLang: fallback.language,
            },
            params.waId,
            params.messageId
          );
        }
      }
    }
  };

  const shouldSendOutbound = (
    waId: string,
    guard?: { version: number; lastInboundAt?: string },
    messageId?: string
  ) => {
    if (!isTenantReactiveOutboundReady()) return false;
    if (!guard) return true;
    const current = conversationVersionByWaId.get(waId);
    const matchesVersion = current?.version === guard.version;
    const matchesInboundAt =
      !guard.lastInboundAt || current?.lastInboundAt === guard.lastInboundAt;
    const isE2E = messageId?.startsWith("wamid.e2e.") ?? false;
    if ((!matchesVersion || !matchesInboundAt) && isE2E) {
      logger.warn({
        event: "demo.guardrail.bypass",
        reason: "e2e",
        waId: maskNumber(waId),
        requestId: meta?.requestId,
        messageId,
        myVersion: guard.version,
        currentVersion: current?.version ?? 0,
      });
      return true;
    }
    if (!matchesVersion || !matchesInboundAt) {
      logger.warn({
        event: "demo.guardrail.drop_late_reply",
        waId: maskNumber(waId),
        requestId: meta?.requestId,
        reason: matchesVersion ? "inbound_changed" : "version_mismatch",
        myVersion: guard.version,
        currentVersion: current?.version ?? 0,
        lastInboundAt: guard.lastInboundAt,
        currentInboundAt: current?.lastInboundAt,
      });
      return false;
    }
    return true;
  };

  const resolveCurrentTenantCredentials = () => {
    if (!tenantClientId || !tenantClientKey) return Promise.resolve(null);
    if (!tenantCredentialsPromise) {
      tenantCredentialsPromise = resolveTenantOutboundCredentials({
        clientId: tenantClientId,
        clientKey: tenantClientKey,
      });
    }
    return tenantCredentialsPromise;
  };

  const sendOutboundText = async (params: {
    toE164: string;
    waId: string;
    intent: ConversationIntent | undefined;
    messageId: string;
    replyText: string;
    guard?: { version: number; lastInboundAt?: string };
    beforeProviderIo?: () => Promise<void>;
  }) => {
    if (!shouldSendOutbound(params.waId, params.guard, params.messageId)) {
      return { ok: false, errorBody: "late_reply_dropped" };
    }
    if (tenantClientId && tenantClientKey) {
      const usageGate = await checkUsageGate({
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        messageType: "text",
        requestId: meta?.requestId,
        waId: params.waId,
      });
      if (!usageGate.allowed) {
        logger.warn({
          event: "outbound.text.failed",
          waId: maskNumber(params.waId),
          to: maskNumber(params.toE164),
          intent: params.intent ?? "unknown",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          requestId: meta?.requestId,
          rid: params.messageId,
          messageId: params.messageId,
          reason: "usage_limit_reached",
          planName: usageGate.planName,
          messagesSent: usageGate.usage.messagesSent,
          messagesLimit: usageGate.usage.messagesLimit,
          period: usageGate.usage.period,
        });
        return {
          ok: false,
          status: 429,
          messageId: undefined,
          errorBody: "usage_limit_reached",
          blockedByUsage: true,
        };
      }
    }
    const credentials = await resolveCurrentTenantCredentials();
    const resolvedPhoneNumberId = credentials?.phoneNumberId || env.WHATSAPP_PHONE_NUMBER_ID;
    const credentialSource = credentials?.source ?? "env";
    logger.info({
      event: "outbound.text.sending",
      waId: maskNumber(params.waId),
      to: maskNumber(params.toE164),
      intent: params.intent ?? "unknown",
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      requestId: meta?.requestId,
      rid: params.messageId,
      messageId: params.messageId,
      resolvedPhoneNumberId,
      credentialSource,
    });
    await params.beforeProviderIo?.();
    const result = await sendTextMessage(params.toE164, params.replyText, credentials ?? undefined);
    if (result.ok) {
      logger.info({
        event: "outbound.text.sent",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
        metaMessageId: result.messageId,
        resolvedPhoneNumberId,
        credentialSource,
      });
      await storage.appendOutboundEvent({
        direction: "outbound",
        messageId: result.messageId ?? params.messageId,
        metaMessageId: result.messageId ?? undefined,
        from: params.toE164,
        to: params.toE164,
        timestamp: new Date().toISOString(),
        type: "text",
        text: params.replyText,
        intent: params.intent ?? undefined,
        clientKey: tenantClientKey,
        status: "sent",
        allowlist: { enabled: false, hit: false },
        raw: {
          senderPhoneNumberId: resolvedPhoneNumberId,
          requestId: meta?.requestId,
          rid: params.messageId,
          metaMessageId: result.messageId,
        },
      });
    } else {
      logger.error({
        event: "outbound.text.failed",
        waId: maskNumber(params.waId),
        to: maskNumber(params.toE164),
        intent: params.intent ?? "unknown",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
        rid: params.messageId,
        messageId: params.messageId,
        status: result.status,
        errorBody: result.errorBody,
        resolvedPhoneNumberId,
        credentialSource,
      });
      await storage.appendOutboundEvent({
        direction: "outbound",
        messageId: params.messageId,
        metaMessageId: undefined,
        from: params.toE164,
        to: params.toE164,
        timestamp: new Date().toISOString(),
        type: "text",
        text: params.replyText,
        intent: params.intent ?? undefined,
        clientKey: tenantClientKey,
        status: "failed",
        allowlist: { enabled: false, hit: false },
        raw: {
          senderPhoneNumberId: resolvedPhoneNumberId,
          requestId: meta?.requestId,
          rid: params.messageId,
          errorBody: result.errorBody,
        },
      });
    }
    await persistOutboundTextSafe({
      waId: params.waId,
      messageId: params.messageId,
      bodyText: params.replyText,
      status: result.ok ? MessageStatus.SENT : MessageStatus.FAILED,
      errorBody: result.errorBody ?? null,
      metaMessageId: result.messageId ?? null,
    });
    await persistEventSafe(
      result.ok ? "outbound.text.sent" : "outbound.text.failed",
      {
        status: result.status,
        errorBody: result.errorBody,
      },
      params.waId,
      params.messageId
    );
    return result;
  };

  const sendPassiveOutboundText = async (params: {
    toE164: string;
    waId: string;
    intent: ConversationIntent | undefined;
    messageId: string;
    replyText: string;
    runtimeWriteToken?: ConversationState["runtimeWriteToken"];
    guard?: { version: number; lastInboundAt?: string };
    inboxVisibility?: InboxMessageVisibility;
    inboxInteractionKind?: string | null;
    beforeProviderIo?: () => Promise<void>;
  }) => {
    if (!isTenantReactiveOutboundReady()) {
      return {
        ok: false,
        errorBody: tenantReactiveOutboundBlockReason() ?? "tenant_reactive_outbound_not_ready",
      };
    }
    if (tenantClientId && tenantClientKey && !env.WHATSAPP_SANDBOX) {
      const transport = await resolveEffectiveWhatsappOutboundTransport({
        prisma,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        clientStatus: tenantClientStatus,
        intent: "REACTIVE_AUTOMATION",
      });
      if (transport.status !== "ready") return { ok: false, errorBody: "whatsapp_transport_unavailable" };
      if (transport.status === "ready") {
        if (!shouldSendOutbound(params.waId, params.guard, params.messageId)) {
          return { ok: false, errorBody: "late_reply_dropped" };
        }
        await getWebhookControllerTestHooks()?.beforePassiveWindowRevalidation?.({
          clientId: tenantClientId,
          waId: params.waId,
          messageId: params.messageId,
        });
        const currentRuntime = await loadPersistedRuntimeForInbound(params.waId, new Date().toISOString());
        const runtimeWindowExpiresAt = currentRuntime?.window?.expiresAt;
        const runtimeWindowExpiresAtMs = runtimeWindowExpiresAt ? Date.parse(runtimeWindowExpiresAt) : NaN;
        const passiveWindowBlockReason = !currentRuntime
          ? "window_unavailable"
          : !runtimeWindowExpiresAt || !Number.isFinite(runtimeWindowExpiresAtMs)
            ? "window_invalid"
            : !isWindowOpen(currentRuntime, Date.now())
              ? "window_closed"
              : null;
        if (passiveWindowBlockReason) {
          logger.warn({
            event: "web_session.passive_outbound.window_blocked",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            waId: maskNumber(params.waId),
            requestId: meta?.requestId,
            rid: params.messageId,
            reason: passiveWindowBlockReason,
          });
          return { ok: false, errorBody: passiveWindowBlockReason };
        }
        await params.beforeProviderIo?.();
        const result = await createReactiveBotTextOutboundMessage({
          prisma,
          waId: params.waId,
          waIdCanonical: canonicalizeBrazilWaId(params.waId),
          text: params.replyText,
          clientKey: tenantClientKey,
          clientId: tenantClientId,
          requestId: `web-session-inbound:${params.messageId}`,
          outboundSource: "bot",
          runtimeWriteToken: params.runtimeWriteToken,
          skipAgentSignature: true,
          inboxVisibility: params.inboxVisibility,
          inboxInteractionKind: params.inboxInteractionKind,
          source: { channel: "whatsapp", provider: "web_session", channelAccountId: null },
        });
        if (!result.ok) {
          return {
            ok: false,
            status: result.statusCode,
            messageId: undefined,
            errorBody: result.error,
          };
        }
        return {
          ok: result.status === MessageStatus.SENT,
          status: result.status,
          messageId: result.metaMessageId ?? result.messageId,
          errorBody: result.status === MessageStatus.SENT ? undefined
            : result.provider === "meta" ? "meta_send_failed" : "web_session_send_failed",
        };
      }
    }
    return sendOutboundText(params);
  };

  const persistHandoffConfirmationOutboundFailure = async (params: {
    waId: string;
    inboundMessageId: string;
    idempotencyKey: string;
    errorBody?: unknown;
  }) => {
    const errorBody = sanitizeHandoffConfirmationOutboundError(params.errorBody);
    logger.warn({
      event: "ai.orchestrator.handoff_confirmation.outbound_failed",
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      requestId: meta?.requestId,
      inboundMessageId: params.inboundMessageId,
      idempotencyKey: params.idempotencyKey,
      errorBody,
    });
    await persistEventSafe(
      "ai.orchestrator.handoff_confirmation.outbound_failed",
      {
        action: "ai.orchestrator.handoff_confirmation.outbound_failed",
        clientId: tenantClientId || null,
        clientKey: tenantClientKey || null,
        requestId: meta?.requestId ?? null,
        inboundMessageId: params.inboundMessageId,
        idempotencyKey: params.idempotencyKey,
        errorBody,
      } as Prisma.InputJsonValue,
      params.waId,
      params.idempotencyKey
    );
  };

  const sendReactiveTemplateMessage = async (params: {
    toE164: string;
    waId: string;
    messageId: string;
    templateName: string;
    templateLanguage: string;
    guard?: { version: number; lastInboundAt?: string };
    beforeProviderIo?: () => Promise<void>;
  }) => {
    if (!isTenantReactiveOutboundReady()) {
      return {
        ok: false,
        errorBody: tenantReactiveOutboundBlockReason() ?? "tenant_reactive_outbound_not_ready",
      };
    }
    if (!shouldSendOutbound(params.waId, params.guard, params.messageId)) {
      return { ok: false, errorBody: "late_reply_dropped" };
    }
    await params.beforeProviderIo?.();
    return sendTemplateMessage(
      params.toE164,
      params.templateName,
      params.templateLanguage,
      (await resolveCurrentTenantCredentials()) ?? undefined
    );
  };

  const typedPayload = payload as WhatsAppWebhookPayload;
  const normalized = normalizeWebhook(typedPayload);
  const phoneNumberId =
    typedPayload.entry?.[0]?.changes?.[0]?.value?.metadata?.phone_number_id;
  const receivedChanges = (typedPayload.entry ?? []).flatMap((entry) => entry.changes ?? []);
  const partnerChangesToPersist: Array<{
    field: string;
    valueEvent: string | null;
    payload: PartnerOnboardingPayload;
  }> = [];

  for (const change of receivedChanges) {
    const typedChange = change as { field?: string; value?: unknown };
    const field = typeof typedChange.field === "string" ? typedChange.field : "unknown";
    const typedValue =
      typedChange.value && typeof typedChange.value === "object"
        ? (typedChange.value as Record<string, unknown>)
        : {};
    const valueEvent =
      typeof typedValue.event === "string" && typedValue.event.trim()
        ? typedValue.event.trim()
        : null;
    const changePhoneNumberId =
      typeof typedValue.metadata === "object" &&
      typedValue.metadata &&
      typeof (typedValue.metadata as Record<string, unknown>).phone_number_id === "string"
        ? String((typedValue.metadata as Record<string, unknown>).phone_number_id)
        : phoneNumberId ?? null;

    logger.info({
      event: "webhook.change.received",
      field,
      requestId: meta?.requestId,
      phoneNumberId: changePhoneNumberId,
      valueEvent,
    });

    if (field === "account_update" || field === "partner_solutions") {
      const partnerPayload = extractPartnerOnboardingPayload(typedChange.value);
      logger.info({
        event: "webhook.partner_event",
        field,
        valueEvent,
        requestId: meta?.requestId,
        phoneNumberId: partnerPayload.phoneNumberId ?? changePhoneNumberId,
        whatsappBusinessAccountId: partnerPayload.whatsappBusinessAccountId,
        businessPortfolioId: partnerPayload.businessPortfolioId,
        businessId: partnerPayload.businessId,
        displayPhoneNumber: partnerPayload.displayPhoneNumber,
        rawKeys: partnerPayload.rawKeys,
      });
      partnerChangesToPersist.push({
        field,
        valueEvent,
        payload: partnerPayload,
      });
    }
  }
  let tenantClientId = "";
  let tenantClientKey = env.CLIENT_ID;
  let tenantClientStatus: string | null = null;
  let handoffLeadNotificationSettings = {
    enabled: false,
    recipients: [] as Array<{ id: string; waId: string; label?: string; isActive: boolean }>,
  };
  let mediaHandoffPolicy = normalizeTenantMediaHandoffPolicy(undefined);
  let planLimitsSettings: PlanLimitsSettings = {
    planName: null,
    messagesLimit: null,
    quotaMonthlyConversations: null,
    quotaWarnAtPct: 0.8,
    quotaBlockedReplyText: null,
    quotaExcludeWaIds: [],
  };
  let automationFlags: AutomationFlagsSettings = {
    disableChatbot: false,
    disableAiFallback: false,
    disableIntentClassifier: false,
    disableLegacyFlows: true,
    disableChatbotFlowEditing: false,
  };
  let tenantCredentialsPromise:
    | Promise<Awaited<ReturnType<typeof resolveTenantOutboundCredentials>>>
    | null = null;
  try {
    const tenant = await resolveTenant(phoneNumberId, meta);
    tenantClientId = tenant.clientId;
    tenantClientKey = tenant.clientKey;
    tenantClientStatus =
      (await prisma.client.findUnique({
        where: { id: tenantClientId },
        select: { status: true },
      }))?.status ?? null;
    logger.updateContext({ clientKey: tenantClientKey });
    const runtimeConfig = await resolveWhatsappMetaTenantRuntimeConfig({
      prisma,
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      phoneNumberId: phoneNumberId ?? "",
    });
    appliedTenantConfig = runtimeConfig.tenant;
    hasResolvedTenantConfig = runtimeConfig.readiness.ready;
    tenantConfigReadinessReasons = runtimeConfig.readiness.reasons;
    tenantMetaChannelEnabled = runtimeConfig.channel.enabled;
    tenantMetaRuntimeEnabled = runtimeConfig.channel.runtimeEnabled;
    tenantMetaAutomationEnabled = runtimeConfig.channel.automationEnabled;
    tenantMetaOutboundEnabled = runtimeConfig.channel.outboundEnabled;
    tenantMetaInboundPersistenceEnabled = runtimeConfig.channel.inboundPersistenceEnabled;
    tenantAutomaticHandoffEnabled = runtimeConfig.channel.handoffEnabled;
    tenantReactiveAutomationEnabled = runtimeConfig.channel.enabled &&
      runtimeConfig.channel.runtimeEnabled && runtimeConfig.channel.automationEnabled;
    appliedTenantConfig.aiAssistantEnabled = appliedTenantConfig.aiAssistantEnabled === true &&
      runtimeConfig.channel.aiEnabled;
    handoffLeadNotificationSettings = runtimeConfig.handoffLeadNotification;
    mediaHandoffPolicy = runtimeConfig.mediaHandoffPolicy;
    planLimitsSettings = runtimeConfig.planLimits;
    automationFlags = runtimeConfig.automationFlags;
    tenantAllowlist = (
      appliedTenantConfig?.allowlist ?? env.WHATSAPP_ALLOWLIST
    )
      .map((value: string) => normalizeWaId(value))
      .filter(Boolean);
    tenantDefaultLanguage =
      appliedTenantConfig?.defaultLanguage ||
      env.OUTBOUND_TEMPLATE_DEFAULT_LANG ||
      "pt_BR";
  } catch (error) {
    const reason =
      error instanceof TenantResolutionError
        ? error.code
        : "tenant_resolution_failed";
    logger.error({
      event: "tenant.resolve.error",
      requestId: meta?.requestId,
      route: meta?.route,
      method: meta?.method,
      phoneNumberId,
      reason,
      message: (error as Error).message,
    });
    logger.warn({
      event: "webhook.message.discarded",
      requestId: meta?.requestId,
      route: meta?.route,
      method: meta?.method,
      phoneNumberId,
      reason,
    });
    return;
  }
  const persistEventSafe = async (
    eventName: string,
    payloadJson: Prisma.InputJsonValue,
    waId?: string,
    messageId?: string
  ) => {
    try {
      const requestId = meta?.requestId ?? messageId ?? null;
      const logContext = logger.getContext();
      if (!tenantClientId) return;
      await persistEvent({
        clientId: tenantClientId,
        waId: waId ?? null,
        messageId: messageId ?? null,
        requestId,
        eventName,
        payloadJson: {
          ...(payloadJson && typeof payloadJson === "object" && !Array.isArray(payloadJson)
            ? (payloadJson as Record<string, unknown>)
            : { value: payloadJson }),
          correlationId: logContext.correlationId ?? null,
          clientKey: logContext.clientKey ?? tenantClientKey ?? null,
          waId: logContext.waId ?? waId ?? null,
        },
      });
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "event",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };
  const toStoredIncomingMessage = (
    message: NormalizedMessage,
    status: "received" | "ignored" | "replied" | "sent" | "failed",
    allowlistHit: boolean
  ): StoredRecord => ({
    ...message,
    clientKey: tenantClientKey,
    status,
    allowlist: {
      enabled: tenantAllowlist.length > 0,
      hit: allowlistHit,
    },
  });
  let resolvedDefaultDepartment:
    | {
        id: string;
        name: string;
      }
    | null
    | undefined;
  const loadDefaultDepartment = async () => {
    if (!tenantClientId) return null;
    if (resolvedDefaultDepartment !== undefined) return resolvedDefaultDepartment;
    resolvedDefaultDepartment = await getDefaultDepartment(tenantClientId);
    return resolvedDefaultDepartment;
  };
  const resolveRuntimeDepartmentId = async (departmentId?: string | null) => {
    if (!tenantClientId) return departmentId ?? null;
    return resolveOperationalDepartmentId(prisma, tenantClientId, departmentId ?? null);
  };
  const loadDirectConversationForInbound = async (waId: string) => {
    if (!tenantClientId) return null;
    const conversation = await prisma.conversation.findUnique({
      where: {
        clientId_waId: {
          clientId: tenantClientId,
          waId,
        },
      },
      select: {
        id: true,
        clientId: true,
        channelAccountId: true,
        externalUserHash: true,
        legacyWaId: true,
        deletedAt: true,
        anonymizedAt: true,
      },
    });
    await runWhatsAppDualReadShadow({
      prisma,
      model: "Conversation",
      ownerId: tenantClientId,
      waId,
      phoneNumberId,
      phase: "before_persist",
      legacyRecord: conversation
        ? {
            id: conversation.id,
            ownerId: conversation.clientId,
            channelAccountId: conversation.channelAccountId,
            externalUserHash: conversation.externalUserHash,
            legacyWaId: conversation.legacyWaId,
          }
        : null,
    });
    return conversation;
  };
  const dateToIso = (value?: Date | null) => value?.toISOString();
  const normalizeRuntimeHandoffStatus = (status?: string | null) => {
    if (status === "PENDING") return "pending";
    if (status === "ACTIVE") return "active";
    return "none";
  };
  const loadPersistedRuntimeForInbound = async (
    waId: string,
    timestamp: string
  ): Promise<ConversationState | null> => {
    if (!tenantClientId) return null;
    const runtime = await prisma.conversationRuntimeState.findUnique({
      where: {
        clientId_waId: {
          clientId: tenantClientId,
          waId,
        },
      },
      select: {
        firstSeenAt: true,
        windowIsOpen: true,
        windowExpiresAt: true,
        lastInboundAt: true,
        lastOutboundAt: true,
        lastInboundMessageId: true,
        lastOutboundMessageId: true,
        intent: true,
        handoffStatus: true,
        handoffRequestedAt: true,
        handoffActivatedAt: true,
        handoffReleasedAt: true,
        flow: true,
        flowStep: true,
        chatbotNodeId: true,
        chatbotActive: true,
        answers: true,
        mode: true,
        assignedUserId: true,
        assignedTo: true,
        assignedAt: true,
        departmentId: true,
        queueId: true,
        status: true,
        closedAt: true,
      },
    });
    if (!runtime) return null;
    const inboundIso = parseWebhookTimestampToDate(timestamp).toISOString();
    const answers =
      runtime.answers && typeof runtime.answers === "object" && !Array.isArray(runtime.answers)
        ? runtime.answers
        : {};
    return {
      clientKey: tenantClientKey,
      conversationKey: makeConversationKey(tenantClientKey, waId),
      waId,
      waIdCanonical: canonicalizeBrazilWaId(waId),
      firstSeenAt: dateToIso(runtime.firstSeenAt) ?? inboundIso,
      lastInboundAt: dateToIso(runtime.lastInboundAt) ?? inboundIso,
      lastOutboundAt: dateToIso(runtime.lastOutboundAt),
      lastInboundMessageId: runtime.lastInboundMessageId ?? undefined,
      lastOutboundMessageId: runtime.lastOutboundMessageId ?? undefined,
      window: {
        isOpen: runtime.windowIsOpen,
        expiresAt: dateToIso(runtime.windowExpiresAt),
      },
      intent:
        runtime.intent === "pricing" || runtime.intent === "support" || runtime.intent === "handoff"
          ? runtime.intent
          : "unknown",
      handoff: {
        status: normalizeRuntimeHandoffStatus(runtime.handoffStatus),
        requestedAt: dateToIso(runtime.handoffRequestedAt),
        activatedAt: dateToIso(runtime.handoffActivatedAt),
        releasedAt: dateToIso(runtime.handoffReleasedAt),
      },
      flow: extractChatbotFlowId(runtime.flow) ? (runtime.flow as ConversationState["flow"]) : undefined,
      flowStep: runtime.flowStep ?? undefined,
      chatbotNodeId: runtime.chatbotNodeId ?? undefined,
      chatbotActive: runtime.chatbotActive,
      answers: answers as ConversationState["answers"],
      mode: runtime.mode === "BOT" ? "BOT" : "HUMAN",
      assignedUserId: runtime.assignedUserId ?? null,
      assignedTo: runtime.assignedTo ?? null,
      assignedAt: dateToIso(runtime.assignedAt) ?? null,
      departmentId: runtime.departmentId ?? null,
      queueId: runtime.queueId ?? null,
      status: runtime.status ?? null,
      closedAt: dateToIso(runtime.closedAt) ?? null,
    };
  };
  const resetConversationForBotReentry = (
    state: ConversationState,
    timestamp: string
  ): ConversationState => {
    const inboundIso = parseWebhookTimestampToDate(timestamp).toISOString();
    const baseState = clearChatbotRuntime({
      ...state,
      clientKey: tenantClientKey,
      conversationKey: makeConversationKey(tenantClientKey, state.waId),
      waIdCanonical: canonicalizeBrazilWaId(state.waId),
      firstSeenAt: inboundIso,
      lastInboundAt: inboundIso,
      lastOutboundAt: undefined,
      lastInboundMessageId: undefined,
      lastOutboundMessageId: undefined,
      window: { isOpen: true, expiresAt: addHoursIso(inboundIso, 24) },
      intent: "unknown",
      handoff: { status: "none" },
      templateNeeded: false,
      templateSuggested: undefined,
      lastNeedAt: undefined,
      lastIntent: undefined,
      leadRequestedAt: undefined,
      leadCapturedAt: undefined,
      demoStatus: "none",
      lastDemoRequestedAt: undefined,
      lastDemoScheduledAt: undefined,
      demoPreferredSchedule: undefined,
      lastHandoffDemoScheduledKey: undefined,
      lastHandoffDemoScheduledAt: undefined,
      flow: undefined,
      flowStep: undefined,
      chatbotNodeId: undefined,
      chatbotActive: false,
      answers: {},
      mode: "BOT",
      assignedUserId: null,
      assignedTo: null,
      assignedAt: null,
      departmentId: null,
      queueId: null,
      status: "WAITING",
      closedAt: null,
    });
    return {
      ...baseState,
      flow: undefined,
      flowStep: undefined,
      chatbotNodeId: undefined,
      chatbotActive: false,
    };
  };
  let resolvedEntryPointChatbotFlow:
    | {
        id: string;
        definition: Prisma.JsonValue;
      }
    | null
    | undefined;
  const loadEntryPointChatbotFlow = async () => {
    if (!tenantClientId) return null;
    if (resolvedEntryPointChatbotFlow !== undefined) return resolvedEntryPointChatbotFlow;
    resolvedEntryPointChatbotFlow = await prisma.chatbotFlow.findFirst({
      where: {
        clientId: tenantClientId,
        isActive: true,
        entryPoint: true,
      },
      orderBy: [{ updatedAt: "desc" }, { createdAt: "desc" }],
      select: {
        id: true,
        definition: true,
      },
    });
    return resolvedEntryPointChatbotFlow;
  };
  const isChatbotDisabledForTenant = () =>
    automationFlags.disableChatbot === true;
  const isAiFallbackDisabledForTenant = () =>
    !isAiAssistantConfigured(appliedTenantConfig) ||
    automationFlags.disableAiFallback === true;
  const isSupervisedAiHandoffEnabled = () =>
    tenantAutomaticHandoffEnabled &&
    env.AI_ASSISTANT_ENABLED &&
    env.WHATSAPP_AI_ENABLED &&
    appliedTenantConfig?.aiAssistantEnabled === true &&
    appliedTenantConfig?.aiAssistantFallbackToHandoff === true &&
    !isAiFallbackDisabledForTenant();
  const loadChatbotFlowForConversation = async (
    state: ConversationState,
    inboundText: string | null | undefined,
  ) => {
    if (!tenantClientId) return null;
    if (!hasResolvedTenantConfig || !tenantReactiveAutomationEnabled) return null;
    if (isChatbotDisabledForTenant()) return null;
    if (
      state.flow === "quote_site" ||
      (!automationFlags.disableLegacyFlows && shouldStartQuoteSite(inboundText))
    ) {
      return null;
    }
    const activeFlowId = extractChatbotFlowId(state.flow);
    if (state.chatbotActive && activeFlowId) {
      return prisma.chatbotFlow.findFirst({
        where: {
          id: activeFlowId,
          clientId: tenantClientId,
          isActive: true,
        },
        select: {
          id: true,
          definition: true,
        },
      });
    }
    return loadEntryPointChatbotFlow();
  };
  const ensurePendingHandoffRouting = async (state: ConversationState) => {
    if (!tenantClientId) return state;
    const departmentId = await resolveRuntimeDepartmentId(state.departmentId ?? null);
    const department = departmentId ? { id: departmentId } : await loadDefaultDepartment();
    let queueId = state.queueId ?? null;
    if (state.departmentId !== department?.id) {
      queueId = null;
    }
    if (department?.id && !queueId) {
      const resolved = await resolveDepartmentOperationalQueue(prisma, {
        clientId: tenantClientId,
        departmentId: department.id,
      });
      queueId = resolved.queue.id;
    }
    return {
      ...state,
      departmentId: department?.id ?? null,
      queueId,
      status: state.status === "CLOSED" ? "WAITING" : state.status ?? "WAITING",
      closedAt: null,
    };
  };
  const enrichQualificationFromInboundMedia = async (
    state: ConversationState,
    params: { receivedMedia: boolean; messageId: string; nowIso: string }
  ) => {
    if (!params.receivedMedia || !tenantClientId || !appliedTenantConfig?.aiQualification) return state;
    if (
      !mediaHandoffPolicy.enabled ||
      !mediaHandoffPolicy.channels.includes("whatsapp") ||
      mediaHandoffPolicy.behavior === "ignore"
    ) {
      return state;
    }
    const mediaQualification = applyMediaHandoffToQualificationState({
      schema: appliedTenantConfig.aiQualification,
      state: state.answers?.aiQualification,
      nowIso: params.nowIso,
      slotValue: DEFAULT_MEDIA_QUALIFICATION_SLOT_VALUE,
    });
    if (!mediaQualification.changed) return state;

    let nextState: ConversationState = {
      ...state,
      answers: {
        ...(state.answers ?? {}),
        aiQualification: mediaQualification.state,
      },
    };
    const qualificationCrm = buildQualificationCrmArtifacts({
      state: mediaQualification.state,
      schema: appliedTenantConfig.aiQualification,
      answers: nextState.answers,
      nowIso: params.nowIso,
    });
    const currentTags = Array.isArray(nextState.answers?.flowTags)
      ? nextState.answers.flowTags
      : [];
    const nextTags = [...currentTags];
    for (const tag of qualificationCrm.flowTagsToAdd ?? []) {
      if (!nextTags.includes(tag)) nextTags.push(tag);
    }
    nextState = {
      ...nextState,
      answers: {
        ...(nextState.answers ?? {}),
        flowContext: {
          ...(nextState.answers?.flowContext ?? {}),
          ...(qualificationCrm.flowContextPatch ?? {}),
        },
        flowTags: nextTags,
      },
    };
    if (qualificationCrm.leadPatch) {
      await upsertLeadFromCapture({
        tenantId: tenantClientId,
        waId: state.waId,
        name: qualificationCrm.leadPatch.name,
        email: qualificationCrm.leadPatch.email,
        company: qualificationCrm.leadPatch.company,
        service: qualificationCrm.leadPatch.service,
        phoneNumberId: phoneNumberId ?? undefined,
      });
    }
    const safePayload = {
      action: "ai.qualification.media_handoff_enriched",
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      waId: maskNumber(state.waId),
      messageId: params.messageId,
      slot: mediaQualification.slot,
      changedFields: Object.keys(qualificationCrm.flowContextPatch ?? {}),
      leadFields: Object.keys(qualificationCrm.leadPatch ?? {}),
      conflicts: qualificationCrm.conflicts ?? [],
    };
    logger.info({
      event: "ai.qualification.media_handoff_enriched",
      requestId: meta?.requestId,
      ...safePayload,
    });
    await persistEventSafe(
      "ai.qualification.media_handoff_enriched",
      safePayload as Prisma.InputJsonValue,
      state.waId,
      params.messageId
    );
    return nextState;
  };
  const routeConversationToHumanQueue = async (
    state: ConversationState,
    params: {
      reason: "automation_layers_disabled" | "no_automation_reply_configured";
      timestamp: string;
      messageId: string;
      toE164: string;
      allowlistHit: boolean;
      receivedMedia: boolean;
      replyAlreadyPlanned?: boolean;
      guard?: { version: number; lastInboundAt?: string };
    }
  ) => {
    if (!tenantAutomaticHandoffEnabled) {
      logger.info({
        event: "handoff.automatic.skipped",
        reason: "tenant_handoff_disabled",
        source: params.reason,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(state.waId),
        messageId: params.messageId,
        requestId: meta?.requestId,
      });
      return state;
    }
    state = await enrichQualificationFromInboundMedia(state, {
      receivedMedia: params.receivedMedia,
      messageId: params.messageId,
      nowIso: parseWebhookTimestampToDate(params.timestamp).toISOString(),
    });
    const previousState = state;
    const activatedHandoff = activateHumanHandoff(
      clearChatbotRuntime(state),
      params.timestamp,
      ""
    );
    let routedConversation = await ensurePendingHandoffRouting({
      ...activatedHandoff.state,
      mode: "HUMAN" as const,
      assignedUserId: null,
      assignedTo: null,
      assignedAt: null,
    });
    routedConversation = await upsertConversationSafe(routedConversation);
    await persistConversationSafe({
      waId: routedConversation.waId,
      windowIsOpen: routedConversation.window.isOpen,
      windowExpiresAt: routedConversation.window.expiresAt,
      lastInboundAt: routedConversation.lastInboundAt ?? null,
      lastOutboundAt: routedConversation.lastOutboundAt ?? null,
      departmentId: routedConversation.departmentId ?? null,
    });
    logger.info({
      event: "conversation.routed_human",
      reason: params.reason,
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      waId: maskNumber(routedConversation.waId),
      messageId: params.messageId,
      mode: routedConversation.mode,
      handoffStatus: routedConversation.handoff.status,
      departmentId: routedConversation.departmentId ?? null,
      requestId: meta?.requestId,
    });
    if (tenantClientId) {
      publishRealtimeEvent({
        type: "conversation.handoff.updated",
        clientId: tenantClientId,
        waId: routedConversation.waId,
        waIdCanonical: canonicalizeBrazilWaId(routedConversation.waId),
        mode: "HUMAN",
        handoffStatus:
          routedConversation.handoff.status === "pending" ||
          routedConversation.handoff.status === "active"
            ? routedConversation.handoff.status
            : "active",
        assignedUserId: routedConversation.assignedUserId ?? null,
        departmentId: routedConversation.departmentId ?? null,
        updatedAt: parseWebhookTimestampToDate(params.timestamp).toISOString(),
      });
    }
    await notifyHandoffLeadArrivalOnRuntimeTransition({
      previousState,
      nextState: routedConversation,
      messageId: params.messageId,
      receivedMedia: params.receivedMedia,
      reason: params.reason,
    });
    routedConversation = await sendRuntimeHandoffMediaNotice({
      previousState,
      nextState: routedConversation,
      messageId: params.messageId,
      toE164: params.toE164,
      allowlistHit: params.allowlistHit,
      receivedMedia: params.receivedMedia,
      replyAlreadyPlanned: params.replyAlreadyPlanned,
      guard: params.guard,
    });
    return routedConversation;
  };
  const upsertConversationSafe = async (state: ConversationState) => {
    const currentState = await storage.getConversation(state.waId, tenantClientKey);
    const stateLastInboundAt = Date.parse(state.lastInboundAt ?? "");
    const currentClosedAt = Date.parse(currentState?.closedAt ?? "");
    const shouldReopenClosedConversation =
      currentState?.status === "CLOSED" &&
      Number.isFinite(stateLastInboundAt) &&
      (!Number.isFinite(currentClosedAt) || stateLastInboundAt > currentClosedAt);
    const shouldResolveDepartment =
      state.mode === "HUMAN" ||
      currentState?.mode === "HUMAN" ||
      state.handoff?.status !== "none" ||
      currentState?.handoff?.status !== "none" ||
      Boolean(state.status ?? currentState?.status);
    const resolvedDepartmentId = shouldResolveDepartment
      ? await resolveRuntimeDepartmentId(state.departmentId ?? currentState?.departmentId ?? null)
      : state.departmentId ?? null;
    const departmentChanged = (currentState?.departmentId ?? null) !== resolvedDepartmentId;
    const baseState = {
      ...state,
      departmentId: resolvedDepartmentId,
      queueId: departmentChanged ? null : state.queueId ?? currentState?.queueId ?? null,
      status: shouldReopenClosedConversation
        ? "WAITING"
        : state.status ?? currentState?.status ?? null,
      closedAt: shouldReopenClosedConversation
        ? null
        : state.closedAt ?? currentState?.closedAt ?? null,
    };
    const nextStateCandidate =
      currentState?.mode === "HUMAN" && state.mode !== "HUMAN"
        ? {
            ...baseState,
            mode: "HUMAN" as const,
            assignedUserId: currentState.assignedUserId ?? null,
            assignedTo: currentState.assignedTo ?? null,
            assignedAt: currentState.assignedAt ?? null,
          }
        : baseState;
    const nextState = {
      ...nextStateCandidate,
      status:
        nextStateCandidate.assignedUserId && nextStateCandidate.status === "WAITING"
          ? "IN_PROGRESS"
          : nextStateCandidate.status,
    };
    const revision = await storage.upsertConversation(nextState, state.runtimeWriteToken);
    if (state.runtimeWriteToken && revision === null) {
      logger.info({ event: "automation.runtime.stale_write_skipped", clientId: tenantClientId });
      return await storage.getConversation(state.waId, tenantClientKey) ?? currentState ?? state;
    }
    if (revision) nextState.runtimeWriteToken = revision;
    if (
      tenantClientId &&
      isWhatsAppMultichannelShadowWriteEnabled() &&
      nextState.provider !== "web_session"
    ) {
      const identity = buildWhatsAppMultichannelIdentity({ waId: nextState.waId, phoneNumberId });
      if (nextState.runtimeWriteToken && identity) {
        // This own identity projection must earn its receipt too: raw shadow SQL does not bump updatedAt.
        const shadowRevision = await updateRuntimeIfUnchanged({
          prisma, clientId: tenantClientId, waId: nextState.waId,
          expected: nextState.runtimeWriteToken, data: buildWhatsAppMultichannelShadowPatch(identity),
        });
        if (!shadowRevision) {
          logger.info({ event: "automation.runtime.stale_write_skipped", clientId: tenantClientId, phase: "identity_projection" });
          return await storage.getConversation(state.waId, tenantClientKey) ?? currentState ?? state;
        }
        nextState.runtimeWriteToken = shadowRevision;
      } else {
        await safeApplyWhatsAppMultichannelShadow({
          prisma: getPrisma(), model: "ConversationRuntimeState", clientId: tenantClientId,
          waId: nextState.waId, phoneNumberId: phoneNumberId ?? undefined,
        });
      }
    }
    if (departmentChanged && resolvedDepartmentId) {
      logger.info({
        event: "conversation.department.assigned_default",
        clientId: tenantClientId,
        conversationId: state.waId,
        waId: state.waId,
        departmentId: resolvedDepartmentId,
        requestId: meta?.requestId ?? null,
      });
    }
    return nextState;
  };
  const persistOutboundConversation = async (
    state: ConversationState,
    messageId?: string
  ) => {
    const nextState = updateOutbound(
      state,
      messageId,
      new Date().toISOString()
    );
    return upsertConversationSafe(nextState);
  };

  await persistEventSafe(
    "webhook.received",
    { route: meta?.route, method: meta?.method } as Prisma.InputJsonValue,
    undefined,
    undefined
  );

  for (const partnerEvent of partnerChangesToPersist) {
    await persistEventSafe(
      "webhook.partner_event",
      {
        field: partnerEvent.field,
        valueEvent: partnerEvent.valueEvent,
        ...partnerEvent.payload,
      } as Prisma.InputJsonValue,
      undefined,
      undefined
    );
  }

  const reconcileMetaContactIdentityForPersistedInbound = async (params: { waId: string; messageId: string; occurredAt?: Date }) => {
    if (!tenantClientId) return { message: null, conversationId: null, winningWaId: null };
    const persistedMessage = await getPrisma().inboundMessage.findUnique({
      where: { clientId_messageId: { clientId: tenantClientId, messageId: params.messageId } },
      select: { id: true, createdAt: true, waIdCanonical: true, provider: true, channelAccountId: true },
    });
    if (persistedMessage?.provider !== "meta" || persistedMessage.channelAccountId !== (phoneNumberId ?? null) || persistedMessage.waIdCanonical !== canonicalizeBrazilWaId(params.waId)) {
      return { message: persistedMessage, conversationId: null, winningWaId: null };
    }
    const channelIdentity = buildWhatsAppMultichannelIdentity({ waId: persistedMessage.waIdCanonical, phoneNumberId });
    if (!channelIdentity) return { message: persistedMessage, conversationId: null, winningWaId: null };
    let resolvedConversationId: string | null = null;
    let winningWaId: string | null = null;
    try {
      await getWebhookControllerTestHooks()?.beforeMetaIdentityReconciliation?.({ clientId: tenantClientId, waId: persistedMessage.waIdCanonical, messageId: params.messageId });
      await withHybridConversationIdentityLock(getPrisma(), { clientId: tenantClientId, waId: persistedMessage.waIdCanonical }, async (tx) => {
        const authoritativeInbound = await tx.inboundMessage.findUnique({ where: { id: persistedMessage.id }, select: { waIdCanonical: true, provider: true, channelAccountId: true } });
        const authoritativeWaId = authoritativeInbound?.waIdCanonical;
        if (!authoritativeWaId || authoritativeWaId !== persistedMessage.waIdCanonical || authoritativeInbound?.provider !== "meta" || authoritativeInbound.channelAccountId !== persistedMessage.channelAccountId) return;
        const resolvedIdentity = await resolveInboundConversationIdentity(tx, {
          clientId: tenantClientId,
          waId: authoritativeWaId,
          provider: "meta",
          channelAccountId: persistedMessage.channelAccountId!,
        });
        if (resolvedIdentity.reason !== "resolved") return;
        resolvedConversationId = resolvedIdentity.conversationId;
        winningWaId = resolvedIdentity.waId;
        let conversation = await tx.conversation.findUnique({
          where: { id: resolvedIdentity.conversationId },
          select: {
            id: true,
            channel: true,
            provider: true,
            channelAccountId: true,
            externalUserHash: true,
            externalUserRef: true,
            legacyWaId: true,
            anonymizedAt: true,
          },
        });
        if (!conversation || conversation.anonymizedAt) return;
        const hasCompleteHistoricalIdentity = Boolean(
          conversation.channel &&
          conversation.provider &&
          conversation.channelAccountId &&
          conversation.externalUserHash
        );
        if (!hasCompleteHistoricalIdentity) {
          const metaIdentityCompatible =
            (conversation.channel === null || conversation.channel === channelIdentity.channel) &&
            (conversation.provider === null || conversation.provider === channelIdentity.provider) &&
            (conversation.channelAccountId === null || conversation.channelAccountId === channelIdentity.channelAccountId) &&
            (conversation.externalUserHash === null || conversation.externalUserHash === channelIdentity.externalUserHash);
          if (!metaIdentityCompatible) return;
          const projected = await tx.conversation.updateMany({
            where: {
              id: conversation.id,
              anonymizedAt: null,
              AND: [
                { OR: [{ channel: null }, { channel: channelIdentity.channel }] },
                { OR: [{ provider: null }, { provider: channelIdentity.provider }] },
                { OR: [{ channelAccountId: null }, { channelAccountId: channelIdentity.channelAccountId }] },
                { OR: [{ externalUserHash: null }, { externalUserHash: channelIdentity.externalUserHash }] },
              ],
            },
            data: {
              channel: channelIdentity.channel,
              provider: channelIdentity.provider,
              channelAccountId: channelIdentity.channelAccountId,
              externalUserHash: channelIdentity.externalUserHash,
              externalUserRef: conversation.externalUserRef ?? channelIdentity.externalUserRef,
              legacyWaId: conversation.legacyWaId ?? channelIdentity.legacyWaId,
            },
          });
          if (projected.count !== 1) return;
          conversation = await tx.conversation.findUnique({
            where: { id: conversation.id },
            select: {
              id: true,
              channel: true,
              provider: true,
              channelAccountId: true,
              externalUserHash: true,
              externalUserRef: true,
              legacyWaId: true,
              anonymizedAt: true,
            },
          });
        }
        if (
          !conversation || conversation.anonymizedAt ||
          conversation.channel !== "whatsapp" ||
          (conversation.provider !== "meta" && conversation.provider !== "web_session") ||
          !conversation.channelAccountId || !conversation.externalUserHash
        ) return;
        await getWebhookControllerTestHooks()?.beforeMetaContactIdentityPersistence?.({ clientId: tenantClientId, waId: authoritativeWaId, messageId: params.messageId });
        await persistWhatsappContactChannelIdentity({
          delegate: tx.contactChannelIdentity,
          clientId: tenantClientId,
          contactId: null,
          provider: conversation.provider,
          channelAccountId: conversation.channelAccountId,
          externalUserHash: conversation.externalUserHash,
          externalUserRef: conversation.externalUserRef,
          legacyWaId: conversation.legacyWaId,
          seenAt: params.occurredAt ?? persistedMessage.createdAt,
        });
      });
    } catch (error) {
      logger.error({ event: "whatsapp.meta.contact_channel_identity.persistence_failed", clientId: tenantClientId, provider: "meta", channelAccountId: phoneNumberId, externalUserHash: channelIdentity.externalUserHash.slice(0, 16), message: (error as Error).message, requestId: meta?.requestId });
    }
    return { message: persistedMessage, conversationId: resolvedConversationId, winningWaId };
  };

  const persistInboundSafe = async (params: {
    waId: string;
    messageId: string;
    type: MessageType;
    bodyText?: string | null;
    allowlistHit: boolean;
    occurredAt?: Date;
    rawPayload?: Prisma.InputJsonValue;
  }) => {
    try {
      if (!tenantClientId) return;
      if (!tenantMetaInboundPersistenceEnabled) {
        logger.info({
          event: "inbound.persistence.skipped",
          reason: "tenant_inbound_persistence_disabled",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(params.waId),
          messageId: params.messageId,
          requestId: meta?.requestId,
        });
        return;
      }
      const inserted = await persistInboundMessage({
        clientId: tenantClientId,
        phoneNumberId: phoneNumberId ?? undefined,
        waId: params.waId,
        messageId: params.messageId,
        type: params.type,
        bodyText: params.bodyText,
        allowlistHit: params.allowlistHit,
        requestId: meta?.requestId,
        rawPayload: params.rawPayload,
      });
      const identityResolution = await reconcileMetaContactIdentityForPersistedInbound(params);
      await recordConversationInboundMetrics({
        prisma: getPrisma(),
        clientId: tenantClientId,
        waId: params.waId,
        conversationId: identityResolution.conversationId,
        occurredAt: params.occurredAt ?? new Date(),
        wasInserted: inserted,
      });
      const insertedMessage = identityResolution.message;
      if (inserted) {
        const managementOnly = Boolean(
          params.rawPayload &&
          typeof params.rawPayload === "object" &&
          !Array.isArray(params.rawPayload) &&
          (params.rawPayload as Record<string, unknown>).inboxVisibility === "management_only"
        );
        if (insertedMessage) {
          const meterResult = await recordReceptiveSessionIfNeeded({
            prisma: getPrisma(),
            input: {
              clientId: tenantClientId,
              channel: "whatsapp",
              provider: "meta",
              channelAccountId: phoneNumberId ?? null,
              waId: params.waId,
              waIdCanonical: insertedMessage.waIdCanonical,
              sourceInboundMessageId: insertedMessage.id,
              providerMessageId: params.messageId,
              occurredAt: insertedMessage.createdAt,
              rawPayload: params.rawPayload,
            },
          });
          if (meterResult.ok === false) {
            logger.warn({
              event: "billing.receptive_session.meter.failed",
              clientId: tenantClientId,
              waId: canonicalizeBrazilWaId(params.waId),
              messageId: params.messageId,
              reason: meterResult.reason,
              error: meterResult.error,
              requestId: meta?.requestId ?? null,
            });
          }
        }
        const createdAt = (params.occurredAt ?? new Date()).toISOString();
        const realtimeConversation = await storage.getConversation(params.waId, tenantClientKey);
        const realtimeHandoffStatus =
          realtimeConversation?.handoff?.status === "pending" ||
          realtimeConversation?.handoff?.status === "active"
            ? realtimeConversation.handoff.status
            : "none";
        const realtimeServiceCycle = getActiveServiceCycle(realtimeConversation);
        publishRealtimeEvent({
          type: "message.created",
          clientId: tenantClientId,
          waId: params.waId,
          waIdCanonical: canonicalizeBrazilWaId(params.waId),
          mode: realtimeConversation?.mode === "HUMAN" ? "HUMAN" : "BOT",
          handoffStatus: realtimeHandoffStatus,
          humanInboxVisible: !managementOnly,
          assignedUserId: realtimeConversation?.assignedUserId ?? null,
          departmentId: realtimeConversation?.departmentId ?? null,
          protocol: realtimeServiceCycle?.protocol ?? null,
          cycleId: realtimeServiceCycle?.cycleId ?? null,
          message: {
            inboxVisibility: managementOnly ? "management_only" : "human_timeline",
            protocol: realtimeServiceCycle?.protocol ?? null,
            cycleId: realtimeServiceCycle?.cycleId ?? null,
            internalMessageId: insertedMessage?.id ?? null,
            messageKind: "inbound",
            direction: "INBOUND",
            type: params.type,
            status: "RECEIVED",
            intent: null,
            bodyText: params.bodyText ?? null,
            location: extractMessageLocation(params.rawPayload),
            media: buildInboxMessageMedia({
              type: params.type,
              rawPayload: params.rawPayload,
              downloadUrl: buildRealtimeMessageDownloadPath(params.waId, params.messageId),
            }),
            templateName: null,
            templateLang: null,
            requestId: meta?.requestId ?? null,
            messageId: params.messageId,
            metaMessageId: null,
            errorBody: null,
            createdAt,
          },
        });
      }
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "inbound",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const saveIncomingMessageSafe = async (
    record: Parameters<typeof storage.saveIncomingMessage>[0]
  ) => {
    if (!tenantMetaInboundPersistenceEnabled) return;
    await storage.saveIncomingMessage(record);
  };

  const persistedConversationAuthorityIds = new Map<string, string>();
  const persistConversationSafe = async (state: {
    waId: string;
    windowIsOpen: boolean;
    windowExpiresAt?: string;
    lastInboundAt?: string | null;
    lastOutboundAt?: string | null;
    departmentId?: string | null;
    reopenClosed?: boolean;
  }) => {
    try {
      if (!tenantClientId) return;
      const persistedIdentity = await getPrisma().conversation.findUnique({
        where: { clientId_waId: { clientId: tenantClientId, waId: state.waId } },
        select: {
          waIdCanonical: true,
          phoneNumberId: true,
          channel: true,
          provider: true,
          channelAccountId: true,
          externalUserHash: true,
          externalUserRef: true,
          legacyWaId: true,
          anonymizedAt: true,
        },
      });
      const hasPersistedIdentityAuthority = Boolean(
        persistedIdentity &&
        !persistedIdentity.anonymizedAt &&
        persistedIdentity.channel &&
        persistedIdentity.provider &&
        persistedIdentity.channelAccountId &&
        persistedIdentity.externalUserHash
      );
      const conversationId = await persistConversationWindow({
        clientId: tenantClientId,
        waId: state.waId,
        waIdCanonical: hasPersistedIdentityAuthority ? persistedIdentity?.waIdCanonical : undefined,
        phoneNumberId: hasPersistedIdentityAuthority ? persistedIdentity?.phoneNumberId ?? undefined : phoneNumberId ?? undefined,
        channel: hasPersistedIdentityAuthority ? persistedIdentity?.channel : undefined,
        provider: hasPersistedIdentityAuthority ? persistedIdentity?.provider : undefined,
        channelAccountId: hasPersistedIdentityAuthority ? persistedIdentity?.channelAccountId : undefined,
        externalUserHash: hasPersistedIdentityAuthority ? persistedIdentity?.externalUserHash : undefined,
        externalUserRef: hasPersistedIdentityAuthority ? persistedIdentity?.externalUserRef : undefined,
        legacyWaId: hasPersistedIdentityAuthority ? persistedIdentity?.legacyWaId : undefined,
        departmentId: state.departmentId ?? null,
        windowIsOpen: state.windowIsOpen,
        windowExpiresAt: state.windowExpiresAt ? new Date(state.windowExpiresAt) : null,
        lastInboundAt: state.lastInboundAt ? new Date(state.lastInboundAt) : null,
        lastOutboundAt: state.lastOutboundAt ? new Date(state.lastOutboundAt) : null,
        reopenClosed: state.reopenClosed,
        requestId: meta?.requestId,
      });
      if (conversationId) {
        persistedConversationAuthorityIds.set(state.waId, conversationId);
      }
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "conversation",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const persistOutboundTemplateSafe = async (params: {
    waId: string;
    messageId: string;
    templateName: string;
    templateLang: string;
    status: MessageStatus;
    errorBody: string | null;
    metaMessageId: string | null;
  }) => {
    try {
      if (!tenantClientId) return;
      const metaUsage = buildMetaUsageEventPayload({
        outboundMessageId: params.messageId,
        source: "bot",
        messageKind: "template",
        templateName: params.templateName,
        templateCategory: "utility",
        status: params.status,
        windowOpenAtSend: false,
        waId: params.waId,
      });
      await persistOutboundMessage({
        clientId: tenantClientId,
        phoneNumberId: phoneNumberId ?? undefined,
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEMPLATE,
        status: params.status,
        templateName: params.templateName,
        templateLang: params.templateLang,
        requestId: meta?.requestId,
        metaMessageId: params.metaMessageId,
        errorBody: params.errorBody,
        rawPayload: {
          templateName: params.templateName,
          templateLang: params.templateLang,
          metaUsage,
        },
      });
      await recordMetaUsageLedgerEvent({
        prisma,
        clientId: tenantClientId,
        waId: params.waId,
        waIdCanonical: canonicalizeBrazilWaId(params.waId),
        messageId: params.messageId,
        requestId: `meta-usage:${params.messageId}:${metaUsage.deliveryStatus}`,
        eventName: metaUsage.deliveryStatus === "sent" ? "meta.usage.estimated" : "meta.usage.updated",
        input: {
          outboundMessageId: params.messageId,
          source: "bot",
          messageKind: "template",
          templateName: params.templateName,
          templateCategory: "utility",
          status: params.status,
          windowOpenAtSend: false,
          waId: params.waId,
        },
      });
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "outbound_template",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const persistOutboundBlockedSafe = async (params: {
    waId: string;
    messageId: string;
    type: MessageType;
    templateName?: string | null;
    templateLang?: string | null;
    reason: string;
    policy?: string;
  }) => {
    try {
      if (!tenantClientId) return;
      const errorBody = JSON.stringify({
        reason: params.reason,
        policy: params.policy,
      });
      const metaUsage = buildMetaUsageEventPayload({
        outboundMessageId: params.messageId,
        source: "bot",
        messageKind: params.type === MessageType.TEMPLATE ? "template" : "free_text",
        templateName: params.templateName ?? null,
        templateCategory: params.type === MessageType.TEMPLATE ? "utility" : "service",
        status: MessageStatus.FAILED,
        windowOpenAtSend: params.type === MessageType.TEMPLATE ? false : null,
        waId: params.waId,
      });
      await persistOutboundMessage({
        clientId: tenantClientId,
        phoneNumberId: phoneNumberId ?? undefined,
        waId: params.waId,
        messageId: params.messageId,
        type: params.type,
        status: MessageStatus.FAILED,
        templateName: params.templateName ?? undefined,
        templateLang: params.templateLang ?? undefined,
        requestId: meta?.requestId,
        errorBody,
        rawPayload: {
          reason: params.reason,
          policy: params.policy,
          templateName: params.templateName ?? undefined,
          templateLang: params.templateLang ?? undefined,
          metaUsage,
        },
      });
      await recordMetaUsageLedgerEvent({
        prisma,
        clientId: tenantClientId,
        waId: params.waId,
        waIdCanonical: canonicalizeBrazilWaId(params.waId),
        messageId: params.messageId,
        requestId: `meta-usage:${params.messageId}:${metaUsage.deliveryStatus}`,
        eventName: "meta.usage.updated",
        input: {
          outboundMessageId: params.messageId,
          source: "bot",
          messageKind: params.type === MessageType.TEMPLATE ? "template" : "free_text",
          templateName: params.templateName ?? null,
          templateCategory: params.type === MessageType.TEMPLATE ? "utility" : "service",
          status: MessageStatus.FAILED,
          windowOpenAtSend: params.type === MessageType.TEMPLATE ? false : null,
          waId: params.waId,
        },
      });
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "outbound_blocked",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const persistOutboundTextSafe = async (params: {
    waId: string;
    messageId: string;
    bodyText: string;
    status: MessageStatus;
    errorBody: string | null;
    metaMessageId: string | null;
  }) => {
    try {
      if (!tenantClientId) return;
      const metaUsage = buildMetaUsageEventPayload({
        outboundMessageId: params.messageId,
        source: "bot",
        messageKind: "free_text",
        templateCategory: "service",
        status: params.status,
        windowOpenAtSend: true,
        waId: params.waId,
      });
      await persistOutboundMessage({
        clientId: tenantClientId,
        phoneNumberId: phoneNumberId ?? undefined,
        waId: params.waId,
        messageId: params.messageId,
        type: MessageType.TEXT,
        status: params.status,
        bodyText: params.bodyText,
        requestId: meta?.requestId,
        metaMessageId: params.metaMessageId,
        errorBody: params.errorBody,
        rawPayload: {
          bodyText: params.bodyText,
          metaUsage,
        },
      });
      await recordMetaUsageLedgerEvent({
        prisma,
        clientId: tenantClientId,
        waId: params.waId,
        waIdCanonical: canonicalizeBrazilWaId(params.waId),
        messageId: params.messageId,
        requestId: `meta-usage:${params.messageId}:${metaUsage.deliveryStatus}`,
        eventName: metaUsage.deliveryStatus === "sent" ? "meta.usage.estimated" : "meta.usage.updated",
        input: {
          outboundMessageId: params.messageId,
          source: "bot",
          messageKind: "free_text",
          templateCategory: "service",
          status: params.status,
          windowOpenAtSend: true,
          waId: params.waId,
        },
      });
    } catch (error) {
      logger.error({
        event: "db.persist.error",
        target: "outbound_text",
        message: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const persistAiHandoffLeadNotes = async (params: {
    clientId: string;
    clientKey: string;
    waId: string;
    conversationKey: string | null;
    messageId: string;
    promptReason: string;
    promptScore: number;
    state: ConversationState;
    qualificationSchema?: AiQualificationSchema | null;
  }) => {
    const prisma = getPrisma();
    const summaryRequestId = [
      "ai-handoff-summary",
      params.clientId,
      params.waId,
      params.messageId,
    ].join(":");
    const suggestedReplyRequestId = [
      "ai-handoff-suggested-reply",
      params.clientId,
      params.waId,
      params.messageId,
    ].join(":");
    const lead = await ensureLeadForConversation({
      tenantId: params.clientId,
      waId: params.waId,
      phoneNumberId: phoneNumberId ?? undefined,
    });
    const createEventAndNote = async (input: {
      requestId: string;
      eventName: "flow.handoff.summary.created" | "flow.handoff.suggested_reply.created";
      noteBody?: string;
      payload: Record<string, unknown>;
    }) => {
      const existing = await prisma.event.findUnique({
        where: {
          clientId_eventName_requestId: {
            clientId: params.clientId,
            eventName: input.eventName,
            requestId: input.requestId,
          },
        },
        select: { id: true },
      });
      if (existing) {
        logger.info({
          event:
            input.eventName === "flow.handoff.summary.created"
              ? "flow.handoff.summary.deduped"
              : "flow.handoff.suggested_reply.deduped",
          clientId: params.clientId,
          clientKey: params.clientKey,
          eventId: existing.id,
          waId: maskNumber(params.waId),
          requestId: meta?.requestId,
        });
        return;
      }
      const event = await prisma.event.create({
        data: {
          clientId: params.clientId,
          waId: params.waId,
          waIdCanonical: canonicalizeBrazilWaId(params.waId),
          messageId: params.messageId,
          requestId: input.requestId,
          eventName: input.eventName,
          payloadJson: input.payload as Prisma.InputJsonValue,
        },
      });
      if (input.noteBody) {
        await prisma.leadNote.create({
          data: {
            tenantId: params.clientId,
            leadId: lead.id,
            body: input.noteBody,
          },
        });
      }
      logger.info({
        event: input.eventName,
        clientId: params.clientId,
        clientKey: params.clientKey,
        eventId: event.id,
        leadId: lead.id,
        waId: maskNumber(params.waId),
        requestId: meta?.requestId,
      });
    };
    try {
      const crmArtifacts = buildAiHandoffCrmArtifacts({
        state: params.state,
        reason: params.promptReason,
        score: params.promptScore,
        qualificationSchema: params.qualificationSchema,
      });
      await createEventAndNote({
        requestId: summaryRequestId,
        eventName: "flow.handoff.summary.created",
        noteBody: crmArtifacts.summaryNote,
        payload: {
          action: "ai_handoff_summary_created",
          clientId: params.clientId,
          clientKey: params.clientKey,
          conversationKey: params.conversationKey,
          reason: params.promptReason,
          score: params.promptScore,
          timestamp: new Date().toISOString(),
        },
      });
      await createEventAndNote({
        requestId: suggestedReplyRequestId,
        eventName: "flow.handoff.suggested_reply.created",
        payload: {
          action: "ai_handoff_suggested_reply_created",
          clientId: params.clientId,
          clientKey: params.clientKey,
          conversationKey: params.conversationKey,
          reason: params.promptReason,
          score: params.promptScore,
          timestamp: new Date().toISOString(),
        },
      });
    } catch (error) {
      logger.error({
        event: "ai.orchestrator.handoff_notes.failed",
        clientId: params.clientId,
        clientKey: params.clientKey,
        waId: maskNumber(params.waId),
        error: (error as Error).message,
        requestId: meta?.requestId,
      });
    }
  };

  const getHandoffLeadNotificationRecipients = () =>
    handoffLeadNotificationSettings.recipients.filter((recipient) => recipient.isActive && recipient.waId);

  const cleanHandoffNotificationText = (value?: string | null) => {
    if (!value) return null;
    const cleaned = value
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter((line) => {
        if (!line) return true;
        if (/^\[?(resumo automatico|resumo automático|sugest[aã]o de resposta)\]?$/i.test(line)) {
          return false;
        }
        if (/^-{3,}$/.test(line)) return false;
        if (/^origem:\s*(ia controlada|fluxo automatico|fluxo automático)$/i.test(line)) {
          return false;
        }
        if (/^est[aá]gio:\s*(clarification|triage|qualification|waiting_user|handoff_recommended)$/i.test(line)) {
          return false;
        }
        return true;
      })
      .join("\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return cleaned || null;
  };

  const buildHandoffLeadNotificationSummary = (state: ConversationState, source: string) => {
    const answers = state.answers ?? {};
    const flowContext =
      answers.flowContext && typeof answers.flowContext === "object" && !Array.isArray(answers.flowContext)
        ? (answers.flowContext as Record<string, unknown>)
        : {};
    const aiMemory =
      answers.aiMemory && typeof answers.aiMemory === "object" && !Array.isArray(answers.aiMemory)
        ? (answers.aiMemory as Record<string, unknown>)
        : {};
    const aiOrchestrator =
      answers.aiOrchestrator &&
      typeof answers.aiOrchestrator === "object" &&
      !Array.isArray(answers.aiOrchestrator)
        ? (answers.aiOrchestrator as Record<string, unknown>)
        : {};
    const pickText = (...values: unknown[]) =>
      values.find((value) => typeof value === "string" && value.trim()) as string | undefined;
    const formatValue = (value?: string) =>
      value
        ? value
            .replace(/[_-]+/g, " ")
            .replace(/\s+/g, " ")
            .trim()
            .slice(0, 120)
        : null;
    const area = formatValue(pickText(flowContext.area, aiMemory.facts && (aiMemory.facts as Record<string, unknown>).area));
    const servico = formatValue(
      pickText(flowContext.servico, flowContext.intent, aiOrchestrator.goal)
    );
    const prioridade = formatValue(pickText(flowContext.prioridade, flowContext.lead_temp));
    const summary = source === "ai_orchestrator" ? formatValue(pickText(aiMemory.summary)) : null;
    return [
      `Origem: ${source === "ai_orchestrator" ? "IA controlada" : "Fluxo automatico"}`,
      area ? `Area: ${area}` : null,
      servico ? `Interesse: ${servico}` : null,
      prioridade ? `Prioridade: ${prioridade}` : null,
      summary ? `Resumo: ${summary}` : null,
    ]
      .filter(Boolean)
      .join("\n");
  };

  const notifyHandoffLeadArrival = async (params: {
    state: ConversationState;
    source: "ai_orchestrator" | "flow" | "runtime_transition";
    messageId: string;
    reason?: string | null;
    score?: number | null;
    crmSummary?: string | null;
  }) => {
    if (!tenantClientId || !tenantClientKey) return;
    const prisma = getPrisma();
    const eventRequestId = `handoff.lead_notification.${tenantClientId}.${params.state.waId}.${params.messageId}.${params.source}`;
    if (handoffLeadNotificationSettings.enabled !== true) {
      logger.info({
        event: "handoff.lead_notification.skipped",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.state.waId),
        reason: "disabled",
        source: params.source,
        requestId: meta?.requestId,
      });
      return;
    }
    const recipients = getHandoffLeadNotificationRecipients();
    if (!recipients.length) {
      logger.info({
        event: "handoff.lead_notification.skipped",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.state.waId),
        reason: "no_active_recipients",
        source: params.source,
        requestId: meta?.requestId,
      });
      return;
    }
    const existing = await prisma.event.findFirst({
      where: {
        clientId: tenantClientId,
        OR: [
          { requestId: eventRequestId },
          {
            waId: params.state.waId,
            messageId: params.messageId,
          },
        ],
        eventName: {
          in: [
            "handoff.lead_notification.sent",
            "handoff.lead_notification.failed",
            "handoff.lead_notification.pending",
          ],
        },
      },
      select: { id: true },
    });
    if (existing) {
      logger.info({
        event: "handoff.lead_notification.skipped",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.state.waId),
        reason: "already_attempted",
        source: params.source,
        requestId: meta?.requestId,
      });
      return;
    }
    const sentCount = await prisma.event.count({
      where: {
        clientId: tenantClientId,
        eventName: {
          in: ["handoff.lead_notification.sent", "handoff.lead_notification.pending_sent"],
        },
      },
    });
    const startIndex = recipients.length ? sentCount % recipients.length : 0;
    const tenantDisplayName =
      appliedTenantConfig?.name?.trim() ||
      (tenantClientKey && tenantClientKey !== "default" ? tenantClientKey : "Re7Online");
    const buildTextBody = (input: {
      leadWaId: string;
      summary?: string | null;
      pending?: boolean;
    }) => {
      const summaryBlock = cleanHandoffNotificationText(input.summary);
      return [
        input.pending ? "Lead pendente no Converta" : "Novo lead no Converta",
        `Tenant: ${tenantDisplayName}`,
        `Lead: ${input.leadWaId}`,
        `Link: https://wa.me/${input.leadWaId}`,
        "",
        "Resumo do CRM",
        summaryBlock || "Atendimento encaminhado para humano. Revise o inbox para ver o historico completo.",
        "",
        "Acesse o inbox para assumir ou acompanhar o atendimento.",
      ]
        .filter((line): line is string => line !== null && line !== undefined)
        .join("\n");
    };
    const findOpenRecipient = async () => {
      for (let offset = 0; offset < recipients.length; offset += 1) {
        const recipientIndex = (startIndex + offset) % recipients.length;
        const recipient = recipients[recipientIndex];
        const recipientState = await storage.getConversation(recipient.waId, tenantClientKey);
        if (recipientState && isWindowOpen(recipientState, Date.now())) {
          return { recipient, recipientIndex };
        }
        logger.info({
          event: "handoff.lead_notification.recipient_skipped",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          recipientWaId: maskNumber(recipient.waId),
          recipientIndex,
          reason: recipientState ? "window_closed" : "recipient_state_missing",
          source: params.source,
          requestId: meta?.requestId,
        });
      }
      return null;
    };
    const openRecipient = await findOpenRecipient();
    const summary =
      cleanHandoffNotificationText(params.crmSummary) ??
      buildHandoffLeadNotificationSummary(params.state, params.source);
    if (!openRecipient) {
      await prisma.event.create({
        data: {
          clientId: tenantClientId,
          waId: params.state.waId,
          waIdCanonical: canonicalizeBrazilWaId(params.state.waId),
          messageId: params.messageId,
          requestId: eventRequestId,
          eventName: "handoff.lead_notification.pending",
          payloadJson: {
            action: "handoff.lead_notification.pending",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            source: params.source,
            reason: params.reason ?? null,
            score: params.score ?? null,
            leadWaId: params.state.waId,
            originalMessageId: params.messageId,
            summary,
            recipientCount: recipients.length,
            pendingReason: "no_active_recipient_window_open",
          } as Prisma.InputJsonValue,
        },
      });
      logger.info({
        event: "handoff.lead_notification.pending",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.state.waId),
        reason: "no_active_recipient_window_open",
        recipientCount: recipients.length,
        source: params.source,
        requestId: meta?.requestId,
      });
      return;
    }

    const sendNotification = async (input: {
      requestId: string;
      eventName:
        | "handoff.lead_notification.sent"
        | "handoff.lead_notification.pending_sent"
        | "handoff.lead_notification.pending_digest_sent";
      leadWaId: string;
      messageId: string | null;
      source: string;
      reason?: string | null;
      score?: number | null;
      summary?: string | null;
      pending?: boolean;
    }) => {
      const textBody = buildTextBody({
        leadWaId: input.leadWaId,
        summary: input.summary,
        pending: input.pending,
      });
      const credentials = await resolveCurrentTenantCredentials();
      const result = await sendTextMessage(openRecipient.recipient.waId, textBody, credentials ?? undefined);
      const eventName = result.ok ? input.eventName : "handoff.lead_notification.failed";
      await prisma.event.create({
        data: {
          clientId: tenantClientId,
          waId: input.leadWaId,
          waIdCanonical: canonicalizeBrazilWaId(input.leadWaId),
          messageId: input.messageId,
          requestId: input.requestId,
          eventName,
          payloadJson: {
            action: eventName,
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            source: input.source,
            reason: input.reason ?? null,
            score: input.score ?? null,
            recipientId: openRecipient.recipient.id,
            recipientLabel: openRecipient.recipient.label ?? null,
            recipientWaId: maskNumber(openRecipient.recipient.waId),
            recipientIndex: openRecipient.recipientIndex,
            recipientCount: recipients.length,
            pending: input.pending === true,
            hasSummary: Boolean(input.summary),
            status: result.status ?? null,
            metaMessageId: result.messageId ?? null,
            errorBody: result.ok ? null : result.errorBody ?? null,
          } as Prisma.InputJsonValue,
        },
      });
      logger.info({
        event: eventName,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(input.leadWaId),
        recipientWaId: maskNumber(openRecipient.recipient.waId),
        recipientIndex: openRecipient.recipientIndex,
        recipientCount: recipients.length,
        status: result.status,
        source: input.source,
        pending: input.pending === true,
        requestId: meta?.requestId,
      });
    };

    const markPendingSkipped = async (input: {
      pendingEvent: { requestId: string | null; messageId: string | null };
      leadWaId: string;
      reason: string;
      assignedUserId?: string | null;
    }) => {
      if (!input.pendingEvent.requestId) return;
      await prisma.event.create({
        data: {
          clientId: tenantClientId,
          waId: input.leadWaId,
          waIdCanonical: canonicalizeBrazilWaId(input.leadWaId),
          messageId: input.pendingEvent.messageId,
          requestId: input.pendingEvent.requestId,
          eventName: "handoff.lead_notification.pending_skipped",
          payloadJson: {
            action: "handoff.lead_notification.pending_skipped",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            reason: input.reason,
            assignedUserId: input.assignedUserId ?? null,
          } as Prisma.InputJsonValue,
        },
      });
      logger.info({
        event: "handoff.lead_notification.pending_skipped",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(input.leadWaId),
        reason: input.reason,
        requestId: meta?.requestId,
      });
    };

    const pendingEvents = await prisma.event.findMany({
      where: {
        clientId: tenantClientId,
        eventName: "handoff.lead_notification.pending",
      },
      orderBy: { createdAt: "asc" },
      take: 50,
    });
    const pendingCandidates: Array<{
      event: (typeof pendingEvents)[number];
      leadWaId: string;
      payload: Record<string, unknown>;
    }> = [];
    const pendingByLeadWaId = new Map<string, (typeof pendingCandidates)[number]>();
    for (const pendingEvent of pendingEvents) {
      if (pendingEvent.requestId === eventRequestId) continue;
      if (!pendingEvent.requestId) continue;
      const resolvedPending = await prisma.event.findFirst({
        where: {
          clientId: tenantClientId,
          requestId: pendingEvent.requestId,
          eventName: {
            in: [
              "handoff.lead_notification.pending_sent",
              "handoff.lead_notification.pending_skipped",
              "handoff.lead_notification.failed",
            ],
          },
        },
        select: { id: true },
      });
      if (resolvedPending) continue;
      const payload =
        pendingEvent.payloadJson &&
        typeof pendingEvent.payloadJson === "object" &&
        !Array.isArray(pendingEvent.payloadJson)
          ? (pendingEvent.payloadJson as Record<string, unknown>)
          : {};
      const leadWaId =
        typeof payload.leadWaId === "string" && payload.leadWaId.trim()
          ? payload.leadWaId
          : pendingEvent.waId ?? "";
      if (!leadWaId) continue;
      const currentLeadState = await storage.getConversation(leadWaId, tenantClientKey);
      if (currentLeadState?.assignedUserId) {
        await markPendingSkipped({
          pendingEvent,
          leadWaId,
          reason: "lead_already_assigned",
          assignedUserId: currentLeadState.assignedUserId,
        });
        continue;
      }
      const previousPendingForLead = pendingByLeadWaId.get(leadWaId);
      if (previousPendingForLead) {
        await markPendingSkipped({
          pendingEvent: previousPendingForLead.event,
          leadWaId,
          reason: "superseded_by_newer_pending_for_same_lead",
        });
      }
      pendingByLeadWaId.set(leadWaId, { event: pendingEvent, leadWaId, payload });
    }
    pendingCandidates.push(...pendingByLeadWaId.values());

    if (pendingCandidates.length > 5) {
      const digestRequestId = `handoff.lead_notification.pending_digest.${tenantClientId}.${Date.now()}.${params.messageId}`;
      const digestSummary = [
        `Resumo: ${pendingCandidates.length} leads ficaram pendentes de notificacao porque os numeros ativos estavam sem janela aberta.`,
        "Eles ainda nao foram assumidos diretamente na plataforma.",
        "Acesse o inbox do Converta para revisar e distribuir os atendimentos.",
      ].join("\n");
      await sendNotification({
        requestId: digestRequestId,
        eventName: "handoff.lead_notification.pending_digest_sent",
        leadWaId: params.state.waId,
        messageId: params.messageId,
        source: "pending_digest",
        summary: digestSummary,
        pending: true,
      });
      for (const pending of pendingCandidates) {
        await markPendingSkipped({
          pendingEvent: pending.event,
          leadWaId: pending.leadWaId,
          reason: "covered_by_pending_digest",
        });
      }
      logger.info({
        event: "handoff.lead_notification.pending_digest_queued",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        pendingCount: pendingCandidates.length,
        recipientWaId: maskNumber(openRecipient.recipient.waId),
        requestId: meta?.requestId,
      });
    } else {
      for (const pending of pendingCandidates) {
        await sendNotification({
          requestId: pending.event.requestId!,
          eventName: "handoff.lead_notification.pending_sent",
          leadWaId: pending.leadWaId,
          messageId: pending.event.messageId,
          source: typeof pending.payload.source === "string" ? pending.payload.source : "pending",
          reason: typeof pending.payload.reason === "string" ? pending.payload.reason : null,
          score: typeof pending.payload.score === "number" ? pending.payload.score : null,
          summary: typeof pending.payload.summary === "string" ? pending.payload.summary : null,
          pending: true,
        });
      }
    }

    await sendNotification({
      requestId: eventRequestId,
      eventName: "handoff.lead_notification.sent",
      leadWaId: params.state.waId,
      messageId: params.messageId,
      source: params.source,
      reason: params.reason,
      score: params.score,
      summary,
      pending: false,
    });
  };

  const notifyHandoffLeadArrivalOnRuntimeTransition = async (params: {
    previousState: ConversationState;
    nextState: ConversationState;
    messageId: string;
    receivedMedia?: boolean;
    reason: string;
    crmSummary?: string | null;
  }) => {
    const previousIsHuman =
      params.previousState.mode === "HUMAN" ||
      getHandoffStatus(params.previousState) === "active";
    const nextIsHuman =
      params.nextState.mode === "HUMAN" ||
      getHandoffStatus(params.nextState) === "active";
    if (previousIsHuman || !nextIsHuman) return;
    const includeMediaSummary =
      params.receivedMedia === true &&
      mediaHandoffPolicy.enabled &&
      mediaHandoffPolicy.channels.includes("whatsapp") &&
      (mediaHandoffPolicy.behavior === "notify_and_reply" || mediaHandoffPolicy.behavior === "notify_only");
    await notifyHandoffLeadArrival({
      state: params.nextState,
      source: "runtime_transition",
      messageId: params.messageId,
      reason: params.reason,
      crmSummary:
        params.crmSummary ??
        [
          "Origem: Transicao operacional para atendimento humano",
          includeMediaSummary ? mediaHandoffPolicy.attendantSummaryText : null,
          "Atendimento entrou na fila humana. Revise o inbox para ver o historico completo.",
        ]
          .filter(Boolean)
          .join("\n"),
    });
  };

  const sendRuntimeHandoffMediaNotice = async (params: {
    previousState: ConversationState;
    nextState: ConversationState;
    messageId: string;
    toE164: string;
    allowlistHit: boolean;
    receivedMedia: boolean;
    replyAlreadyPlanned?: boolean;
    guard?: { version: number; lastInboundAt?: string };
  }) => {
    if (!params.receivedMedia) return params.nextState;
    if (params.replyAlreadyPlanned) return params.nextState;
    if (!params.allowlistHit || !env.outboundEnabled || !isTenantReactiveOutboundReady()) {
      return params.nextState;
    }
    if (!tenantClientId) return params.nextState;
    const shouldReply =
      mediaHandoffPolicy.enabled &&
      mediaHandoffPolicy.channels.includes("whatsapp") &&
      (mediaHandoffPolicy.behavior === "notify_and_reply" || mediaHandoffPolicy.behavior === "reply_only");
    if (!shouldReply) return params.nextState;
    const previousIsHuman =
      params.previousState.mode === "HUMAN" ||
      getHandoffStatus(params.previousState) === "active";
    const nextIsHuman =
      params.nextState.mode === "HUMAN" ||
      getHandoffStatus(params.nextState) === "active";
    if (previousIsHuman || !nextIsHuman) return params.nextState;

    const noticeMessageId = `handoff.runtime.media_notice.${params.messageId}`;
    const existingNotice = await getPrisma().outboundMessage.findFirst({
      where: {
        clientId: tenantClientId,
        messageId: noticeMessageId,
      },
      select: { id: true },
    });
    if (existingNotice) {
      logger.info({
        event: "handoff.runtime.media_notice.skipped",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.nextState.waId),
        reason: "already_sent",
        requestId: meta?.requestId,
      });
      return params.nextState;
    }

    const replyText = mediaHandoffPolicy.customerNoticeText;
    const result = await sendPassiveOutboundText({
      runtimeWriteToken: params.nextState.runtimeWriteToken,
      toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || params.nextState.waId : params.toE164,
      waId: params.nextState.waId,
      intent: params.nextState.intent,
      messageId: noticeMessageId,
      replyText,
      guard: params.guard,
    });
    if (!result.ok) {
      logger.warn({
        event: "handoff.runtime.media_notice.failed",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(params.nextState.waId),
        status: result.status,
        errorBody: result.errorBody,
        requestId: meta?.requestId,
      });
      return params.nextState;
    }
    logger.info({
      event: "handoff.runtime.media_notice.sent",
      clientId: tenantClientId,
      clientKey: tenantClientKey,
      waId: maskNumber(params.nextState.waId),
      metaMessageId: result.messageId,
      requestId: meta?.requestId,
    });
    return persistOutboundConversation(params.nextState, result.messageId);
  };

  const serializeWebhookStatuses = (input: unknown) => {
    if (!Array.isArray(input)) return [];
    return input.map((item) => {
      const status =
        item && typeof item === "object" ? (item as Record<string, unknown>) : {};
      return {
        id: typeof status.id === "string" ? status.id : null,
        status: typeof status.status === "string" ? status.status : null,
        timestamp:
          typeof status.timestamp === "string" || typeof status.timestamp === "number"
            ? String(status.timestamp)
            : null,
        conversation:
          status.conversation && typeof status.conversation === "object"
            ? (status.conversation as Record<string, unknown>)
            : null,
        pricing:
          status.pricing && typeof status.pricing === "object"
            ? (status.pricing as Record<string, unknown>)
            : null,
        errors: Array.isArray(status.errors) ? status.errors : null,
        status_detail:
          typeof status.status_detail === "string" ? status.status_detail : null,
        error_data:
          status.error_data && typeof status.error_data === "object"
            ? (status.error_data as Record<string, unknown>)
            : null,
      };
    });
  };

  const summarizeWebhookStatuses = (
    statuses: Array<{
      id: string | null;
      status: string | null;
      timestamp: string | null;
      conversation: Record<string, unknown> | null;
      pricing: Record<string, unknown> | null;
      errors: unknown[] | null;
      status_detail: string | null;
      error_data: Record<string, unknown> | null;
    }>
  ) => {
    const metaMessageIds = Array.from(
      new Set(statuses.map((item) => item.id).filter((value): value is string => Boolean(value)))
    );
    const pricingCategories = Array.from(
      new Set(
        statuses
          .map((item) =>
            typeof item.pricing?.category === "string" ? item.pricing.category : null
          )
          .filter((value): value is string => Boolean(value))
      )
    );
    const pricingModels = Array.from(
      new Set(
        statuses
          .map((item) =>
            typeof item.pricing?.pricing_model === "string" ? item.pricing.pricing_model : null
          )
          .filter((value): value is string => Boolean(value))
      )
    );
    const conversationIds = Array.from(
      new Set(
        statuses
          .map((item) =>
            typeof item.conversation?.id === "string" ? item.conversation.id : null
          )
          .filter((value): value is string => Boolean(value))
      )
    );
    const conversationOriginTypes = Array.from(
      new Set(
        statuses
          .map((item) => {
            const origin = item.conversation?.origin;
            if (!origin || typeof origin !== "object") return null;
            return typeof (origin as Record<string, unknown>).type === "string"
              ? String((origin as Record<string, unknown>).type)
              : null;
          })
          .filter((value): value is string => Boolean(value))
      )
    );
    const billableValues = Array.from(
      new Set(
        statuses
          .map((item) =>
            typeof item.pricing?.billable === "boolean" ? item.pricing.billable : null
          )
          .filter((value): value is boolean => value !== null)
      )
    );

    return {
      metaMessageIds,
      pricingCategories,
      pricingBillable:
        billableValues.length === 1 ? billableValues[0] : billableValues.length === 0 ? null : billableValues,
      pricingModels,
      conversationIds,
      conversationOriginTypes,
    };
  };

  const correlateOutboundMetaStatuses = async (
    statuses: Array<{
      id: string | null;
      status: string | null;
      timestamp: string | null;
      conversation: Record<string, unknown> | null;
      pricing: Record<string, unknown> | null;
      errors: unknown[] | null;
      status_detail: string | null;
      error_data: Record<string, unknown> | null;
    }>
  ) => {
    if (!tenantClientId || statuses.length === 0) return;
    const prisma = getPrisma();
    const normalizeRealtimeStatus = (status: string | null) => {
      switch ((status || "").trim().toLowerCase()) {
        case "sent":
          return "SENT" as const;
        case "delivered":
          return "DELIVERED" as const;
        case "read":
          return "READ" as const;
        case "failed":
          return "FAILED" as const;
        default:
          return null;
      }
    };
    const stringifyStatusError = (value: unknown) => {
      if (!value) return null;
      if (typeof value === "string") return value;
      try {
        return JSON.stringify(value);
      } catch {
        return null;
      }
    };
    const normalizeStatusTimestamp = (timestamp: string | null) =>
      parseProviderStatusTimestamp(timestamp)?.toISOString() ?? new Date().toISOString();

    for (const item of statuses) {
      if (!item.id) continue;
      const normalizedStatus = normalizeRealtimeStatus(item.status);
      if (!normalizedStatus) continue;
      try {
        const outbound = await prisma.outboundMessage.findFirst({
          where: {
            clientId: tenantClientId,
            metaMessageId: item.id,
          },
          select: {
            id: true,
            clientId: true,
            phoneNumberId: true,
            waId: true,
            waIdCanonical: true,
            messageId: true,
            metaMessageId: true,
            type: true,
            status: true,
            templateName: true,
            errorBody: true,
            rawPayload: true,
            createdAt: true,
          },
        });
        if (!outbound) {
          await persistEvent({
            clientId: tenantClientId,
            messageId: item.id,
            requestId: `webhook-status-orphaned:${tenantClientId}:${item.id}:${normalizedStatus}`,
            eventName: "webhook.status.orphaned",
            payloadJson: {
              metaMessageId: item.id,
              status: item.status,
              normalizedStatus,
              timestamp: item.timestamp,
              conversation: item.conversation,
              pricing: item.pricing,
              statusDetail: item.status_detail,
              errorData: item.error_data,
              errors: item.errors,
              reason: "outbound_message_not_found",
            } as Prisma.InputJsonValue,
          });
          continue;
        }

        const currentRaw =
          outbound.rawPayload && typeof outbound.rawPayload === "object" && !Array.isArray(outbound.rawPayload)
            ? (outbound.rawPayload as Record<string, unknown>)
            : outbound.rawPayload !== null && outbound.rawPayload !== undefined
              ? { value: outbound.rawPayload }
              : {};
        const currentMetaStatus =
          currentRaw.metaStatus &&
          typeof currentRaw.metaStatus === "object" &&
          !Array.isArray(currentRaw.metaStatus)
            ? (currentRaw.metaStatus as Record<string, unknown>)
            : null;
        const currentStatus =
          typeof currentMetaStatus?.lastStatus === "string" ? currentMetaStatus.lastStatus : null;
        if (!shouldApplyProviderStatus({
          currentStatus,
          currentStatusAt: currentMetaStatus?.lastStatusAt,
          incomingStatus: item.status,
          incomingStatusAt: item.timestamp,
        })) {
          continue;
        }

        const origin = item.conversation?.origin;
        const conversationOriginType =
          origin && typeof origin === "object" && typeof (origin as Record<string, unknown>).type === "string"
            ? String((origin as Record<string, unknown>).type)
            : null;
        const pricingCategory =
          typeof item.pricing?.category === "string" ? item.pricing.category : null;
        const pricingBillable =
          typeof item.pricing?.billable === "boolean" ? item.pricing.billable : null;
        const pricingModel =
          typeof item.pricing?.pricing_model === "string" ? item.pricing.pricing_model : null;
        const statusErrorBody =
          item.status_detail ||
          stringifyStatusError(item.error_data) ||
          stringifyStatusError(item.errors) ||
          outbound.errorBody ||
          null;

        let nextRawPayload = {
          ...currentRaw,
          metaStatus: {
            lastStatus: item.status,
            conversationId:
              typeof item.conversation?.id === "string" ? item.conversation.id : null,
            conversationOriginType,
            pricingCategory,
            pricingBillable,
            pricingModel,
            lastStatusAt: parseProviderStatusTimestamp(item.timestamp)?.toISOString() ?? null,
            statusDetail: item.status_detail,
            errorData: item.error_data,
            errors: item.errors,
            metaMessageId: item.id,
          },
        };
        const currentMetaUsage =
          currentRaw.metaUsage &&
          typeof currentRaw.metaUsage === "object" &&
          !Array.isArray(currentRaw.metaUsage)
            ? (currentRaw.metaUsage as Record<string, unknown>)
            : null;
        const rawSource = typeof currentRaw.source === "string" ? currentRaw.source : null;
        const source =
          rawSource === "admin_inbox"
            ? "inbox_text"
            : rawSource === "campaign_test_send"
              ? "manual_campaign_send"
            : rawSource ?? (typeof currentMetaUsage?.source === "string" ? currentMetaUsage.source : "unknown");
        const templateCategory =
          pricingCategory ||
          (typeof currentRaw.templateCategory === "string"
            ? currentRaw.templateCategory
            : typeof currentMetaUsage?.metaCategory === "string"
              ? currentMetaUsage.metaCategory
              : null);
        const conversationId =
          typeof currentRaw.conversationId === "string" ? currentRaw.conversationId : null;
        const campaignId =
          typeof currentRaw.campaignId === "string" ? currentRaw.campaignId : null;
        // Status truth must survive a later CRM error. This does not complete
        // campaign persistence, clean the provider task or authorize continuation.
        let durableStatusRaw: Prisma.JsonValue | undefined;
        let durableStatus = outbound.status;
        let durableErrorBody = outbound.errorBody;
        if (campaignId) {
          if (typeof phoneNumberId !== "string" || !phoneNumberId) {
            throw new Error("campaign_provider_status_account_required");
          }
          const durable = await persistCampaignProviderStatus(prisma, {
            id: outbound.id, clientId: outbound.clientId, metaMessageId: item.id,
            phoneNumberId: outbound.phoneNumberId, webhookPhoneNumberId: phoneNumberId,
            incomingStatus: item.status, incomingTimestamp: item.timestamp,
            normalizedStatus, errorBody: statusErrorBody,
            metaStatus: nextRawPayload.metaStatus as Prisma.InputJsonObject,
          });
          if (!durable) continue;
          durableStatusRaw = durable.rawPayload;
          durableStatus = durable.status;
          durableErrorBody = durable.errorBody;
          nextRawPayload = { ...nextRawPayload, ...(durable.rawPayload as Record<string, unknown>),
            metaStatus: nextRawPayload.metaStatus };
        }
        let materializedCampaignConversationId = conversationId;
        if (
          campaignId &&
          (normalizedStatus === "DELIVERED" || normalizedStatus === "READ") &&
          !conversationId
        ) {
          const campaignRunId =
            typeof currentRaw.campaignRunId === "string" ? currentRaw.campaignRunId : `webhook:${outbound.messageId}`;
          const client = await prisma.client.findUnique({
            where: { id: outbound.clientId },
            select: { clientKey: true },
          });
          const returnDestination = parseOutboundReturnDestination(currentRaw.returnDestination);
          const submitStarted = await prisma.event.findFirst({
            where: {
              clientId: outbound.clientId,
              eventName: "campaign.message.submit_started",
              messageId: outbound.messageId,
            },
            select: { payloadJson: true },
          });
          const submitPayload = submitStarted?.payloadJson &&
            typeof submitStarted.payloadJson === "object" && !Array.isArray(submitStarted.payloadJson)
              ? submitStarted.payloadJson as Record<string, unknown>
              : null;
          const runtimeVersion = submitPayload?.runtimeVersionAtSubmission;
          const conversationUpdatedAt = submitPayload?.conversationUpdatedAtAtSubmission;
          try {
            const materialized = client
              ? await ensureCampaignOutboundConversation(prisma, {
                  clientId: outbound.clientId,
                  clientKey: client.clientKey,
                  waId: outbound.waId,
                  waIdCanonical: outbound.waIdCanonical,
                  phoneNumberId: outbound.phoneNumberId,
                  messageId: outbound.messageId ?? item.id,
                  campaignId,
                  campaignRunId,
                  templateName: outbound.templateName ?? "",
                  sentAt: new Date(normalizeStatusTimestamp(item.timestamp)),
                  submissionRuntimeVersion: runtimeVersion === null ||
                    (typeof runtimeVersion === "number" && Number.isInteger(runtimeVersion) && runtimeVersion >= 0)
                      ? runtimeVersion : undefined,
                  submissionConversationUpdatedAt: conversationUpdatedAt === null
                    ? null
                    : typeof conversationUpdatedAt === "string" && !Number.isNaN(Date.parse(conversationUpdatedAt))
                      ? new Date(conversationUpdatedAt) : undefined,
                  source: "campaign",
                  conversationId: typeof currentRaw.previousConversationId === "string" ? currentRaw.previousConversationId : null,
                  returnDestination,
                  materializationTrigger: "provider_receipt",
                })
              : null;
            materializedCampaignConversationId = materialized?.conversationId ?? null;
          } catch (error) {
            const diagnostic = campaignFailureDiagnostic(error);
            await persistEvent({
              clientId: outbound.clientId, messageId: outbound.messageId,
              requestId: `webhook-campaign-crm-pending:${outbound.id}:${normalizedStatus}:${item.timestamp ?? "unknown"}`,
              eventName: "webhook.campaign.crm_pending",
              payloadJson: { campaignId, campaignRunId, outboundMessageId: outbound.id,
                metaMessageId: item.id, status: item.status, timestamp: item.timestamp,
                stage: "crm_materialization", providerStatusDurable: true,
                materialized: false, retryAllowed: false, ...diagnostic,
              },
            });
            logger.warn({ event: "webhook.campaign.crm_pending", clientId: outbound.clientId,
              outboundMessageId: outbound.id, ...diagnostic });
            continue;
          }
        }
        const metaUsage = buildMetaUsageEventPayload({
          outboundMessageId: outbound.messageId,
          conversationId: materializedCampaignConversationId,
          campaignId,
          source,
          messageKind: outbound.type === MessageType.TEMPLATE ? "template" : source === "canned_reply" ? "canned_reply" : "free_text",
          templateName: outbound.templateName,
          templateCategory,
          sentAt: null,
          deliveredAt: normalizeStatusTimestamp(item.timestamp),
          status: item.status,
          windowOpenAtSend:
            typeof currentRaw.windowOpenAtSend === "boolean" ? currentRaw.windowOpenAtSend : null,
          waId: outbound.waId,
          waIdCanonical: outbound.waIdCanonical,
        });

        const enrichment = {
            status: normalizedStatus === "FAILED" ? MessageStatus.FAILED : durableStatus,
            errorBody: normalizedStatus === "FAILED" ? statusErrorBody : durableErrorBody,
            rawPayload: {
              ...nextRawPayload,
              metaStatus: {
                ...nextRawPayload.metaStatus,
                providerConversationId: nextRawPayload.metaStatus.conversationId,
                conversationId: materializedCampaignConversationId,
              },
              metaUsage,
              conversationId: materializedCampaignConversationId,
            } as Prisma.InputJsonValue,
        };
        if (campaignId) {
          const updated = await prisma.outboundMessage.updateMany({
            where: { id: outbound.id, clientId: outbound.clientId, metaMessageId: item.id,
              rawPayload: { equals: durableStatusRaw as Prisma.InputJsonValue } },
            data: enrichment,
          });
          if (updated.count !== 1) continue;
        } else {
          await prisma.outboundMessage.update({ where: { id: outbound.id }, data: enrichment });
        }
        await recordMetaUsageLedgerEvent({
          prisma,
          clientId: outbound.clientId,
          conversationId: materializedCampaignConversationId,
          waId: outbound.waId,
          waIdCanonical: outbound.waIdCanonical ?? canonicalizeBrazilWaId(outbound.waId),
          messageId: outbound.messageId,
          requestId: `meta-usage:${outbound.messageId ?? item.id}:${metaUsage.deliveryStatus}`,
          eventName: "meta.usage.updated",
          input: {
            outboundMessageId: outbound.messageId,
            conversationId: materializedCampaignConversationId,
            campaignId,
            source,
            messageKind: outbound.type === MessageType.TEMPLATE ? "template" : source === "canned_reply" ? "canned_reply" : "free_text",
            templateName: outbound.templateName,
            templateCategory,
            deliveredAt: normalizeStatusTimestamp(item.timestamp),
            status: item.status,
            windowOpenAtSend:
              typeof currentRaw.windowOpenAtSend === "boolean" ? currentRaw.windowOpenAtSend : null,
            waId: outbound.waId,
            waIdCanonical: outbound.waIdCanonical,
          },
        });
        const activeBilling = await recordActiveMessageDeliveryIfNeeded({
          prisma,
          input: {
            outbound,
            deliveryStatus: item.status ?? "",
            deliveredAt: normalizeStatusTimestamp(item.timestamp)
              ? new Date(normalizeStatusTimestamp(item.timestamp) as string)
              : new Date(),
            pricingCategory,
            providerMessageId: item.id ?? undefined,
          },
        });
        if (!activeBilling.ok) {
          logger.warn({
            event: "billing.active_message.meter.failed",
            clientId: outbound.clientId,
            messageId: outbound.messageId,
            metaMessageId: outbound.metaMessageId ?? item.id,
            reason: activeBilling.reason,
            error: activeBilling.error,
          });
        }
        publishRealtimeEvent({
          type: "message.status.updated",
          clientId: outbound.clientId,
          waId: outbound.waId,
          waIdCanonical: outbound.waIdCanonical ?? canonicalizeBrazilWaId(outbound.waId),
          messageId: outbound.messageId,
          metaMessageId: outbound.metaMessageId ?? item.id,
          status: normalizedStatus,
          errorBody: normalizedStatus === "FAILED" ? statusErrorBody : null,
          updatedAt: normalizeStatusTimestamp(item.timestamp),
        });
      } catch (error) {
        logger.error({
          event: "db.persist.error",
          target: "outbound_meta_status",
          message: (error as Error).message,
          requestId: meta?.requestId,
          metaMessageId: item.id,
        });
      }
    }
  };

      const statuses = typedPayload.entry?.[0]?.changes?.[0]?.value?.statuses;
      const hasStatuses = Array.isArray(statuses) && statuses.length > 0;
      if (hasStatuses) {
        const serializedStatuses = serializeWebhookStatuses(statuses);
        const statusSummary = summarizeWebhookStatuses(serializedStatuses);
        logger.info({
          event: "webhook.status.received",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
          phone_number_id: phoneNumberId,
          count: statuses.length,
        });
        await persistEventSafe(
          "webhook.status.received",
          {
            phone_number_id: phoneNumberId,
            count: statuses.length,
            statuses: serializedStatuses,
            ...statusSummary,
          } as Prisma.InputJsonValue,
          undefined,
          undefined
        );
        await correlateOutboundMetaStatuses(serializedStatuses);
      }

      for (const diagnostic of normalized.unsupportedDiagnostics ?? []) {
        logger.info({
          event: "whatsapp.meta.inbound.unsupported",
          stage: "normalize",
          ...diagnostic,
          requestId: meta?.requestId,
        });
      }

      if (normalized.messages.length === 0) {
        if (!hasStatuses) {
          logger.warn({
            event: "webhook.no_messages",
            reason: normalized.reason ?? "unknown",
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
            phone_number_id: phoneNumberId,
          });
        }
        return;
      }

      logger.info({
        event: "webhook.inbound",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
        phone_number_id: phoneNumberId,
        count: normalized.messages.length,
      });
      await persistEventSafe(
        "webhook.inbound",
        { phone_number_id: phoneNumberId, count: normalized.messages.length },
        undefined,
        undefined
      );

      for (let message of normalized.messages) {
        // Keep the provider address distinct from the canonical conversation key.
        const inboundProviderWaId = message.from;
        let normalizedFrom = normalizeWaId(message.from);
        let canonicalWaId = canonicalizeBrazilWaId(normalizedFrom);
        const logicalSenderWaIdCanonical = canonicalWaId;
        const identity = tenantClientId && phoneNumberId
          ? await resolveInboundConversationIdentity(prisma, {
              clientId: tenantClientId,
              waId: normalizedFrom,
              provider: "meta",
              channelAccountId: phoneNumberId,
            })
          : { waId: normalizedFrom, reason: "unchanged" as const };
        if (identity.reason === "ambiguous" || identity.reason === "unconfirmed_account") {
          logger.warn({ event: "whatsapp.meta.inbound.conversation_identity_unresolved", clientId: tenantClientId, reason: identity.reason, requestId: meta?.requestId });
        }
        if (canonicalWaId !== normalizedFrom) {
          logger.info({
            event: "waid.canonical.generated",
            clientKey: tenantClientKey,
            waId: normalizedFrom,
            waIdCanonical: canonicalWaId,
            requestId: meta?.requestId,
          });
        }
        logger.updateContext({
          correlationId: crypto.randomUUID(),
          clientKey: tenantClientKey,
          waId: normalizedFrom,
          conversationKey: makeConversationKey(tenantClientKey, normalizedFrom),
        });
        const releaseConversationMutex = await acquireConversationMutex(tenantClientKey, identity.waId);
        let logicalClaimForProcessing: Awaited<ReturnType<typeof claimHybridInboundLogicalMessage>> | null = null;
        let logicalProcessingFailed = false;
        let logicalRuntimeEffectStarted = false;
        let logicalProviderIoStarted = false;
        const markLogicalProcessingCompleted = async () => {
          if (!tenantClientId || !logicalClaimForProcessing?.claimed || !logicalClaimForProcessing.key) return;
          try {
            await markHybridInboundLogicalMessageCompleted({
              prisma,
              clientId: tenantClientId,
              senderWaIdCanonical: logicalSenderWaIdCanonical,
              provider: "meta",
              providerMessageId: message.messageId,
              requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
            });
          } catch (error) {
            logger.warn({
              event: "whatsapp.hybrid.inbound.logical_message.completed_marker_failed",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              provider: "meta",
              requestId: meta?.requestId,
              errorName: error instanceof Error ? error.name : "unknown_error",
              errorCode: error instanceof Prisma.PrismaClientKnownRequestError ? error.code : undefined,
            });
          }
        };
        const markLogicalProcessingFailedRetryable = async (reason: string) => {
          if (!tenantClientId || !logicalClaimForProcessing?.claimed || !logicalClaimForProcessing.key) return;
          logicalProcessingFailed = true;
          try {
            await markHybridInboundLogicalMessageFailedRetryable({
              prisma,
              clientId: tenantClientId,
              senderWaIdCanonical: logicalSenderWaIdCanonical,
              provider: "meta",
              providerMessageId: message.messageId,
              requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
              reason,
              phase: logicalProviderIoStarted
                ? "provider_io"
                : logicalRuntimeEffectStarted
                  ? "runtime_effect"
                  : "pre_effect",
            });
          } catch (error) {
            logger.warn({
              event: "whatsapp.hybrid.inbound.logical_message.failed_retryable_marker_failed",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              provider: "meta",
              requestId: meta?.requestId,
              reason,
              errorName: error instanceof Error ? error.name : "unknown_error",
              errorCode: error instanceof Prisma.PrismaClientKnownRequestError ? error.code : undefined,
            });
          }
        };
        try {
      const existing = await storage.findByMessageId(message.messageId);
      if (existing?.status === "replied") {
        const repliedAt = existing.repliedAt ? Date.parse(existing.repliedAt) : 0;
        const now = Date.now();
        const withinWindow =
          repliedAt > 0 &&
          now - repliedAt <= env.WHATSAPP_DEDUP_WINDOW_SECONDS * 1000;

        if (withinWindow) {
          await reconcileMetaContactIdentityForPersistedInbound({ waId: normalizedFrom, messageId: message.messageId, occurredAt: new Date(message.timestamp) });
          logger.warn({
            event: "webhook.duplicate",
            messageId: message.messageId,
            from: maskNumber(message.from),
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
          continue;
        }
      }

    logger.info({
      event: "tenant.resolved",
      tenantId: appliedTenantConfig?.id ?? "default",
      clientKey: tenantClientKey,
      hasTenantConfig: hasResolvedTenantConfig,
      waId: maskNumber(normalizedFrom),
      requestId: meta?.requestId,
    });
    const allowlistEnabled = tenantAllowlist.length > 0;
    const allowlistHit = allowlistEnabled
      ? tenantAllowlist.includes(normalizedFrom)
      : true;
    const status = allowlistHit ? "received" : "ignored";
    if (tenantClientId && await isInboundMediaBlockedByPolicy({
      clientId: tenantClientId,
      waId: message.from,
      messageId: message.messageId,
      type: message.type,
      requestId: meta?.requestId,
    })) {
      continue;
    }
    if (tenantClientId && phoneNumberId && allowlistHit && message.raw?.unsupported && !message.text &&
      identity.reason === "resolved" &&
      extractUnderlyingWhatsAppStanzaId({
        provider: "meta",
        providerMessageId: message.messageId,
        senderWaIdCanonical: logicalSenderWaIdCanonical,
      })) {
      // A placeholder must not win the hybrid claim against real content.
      // The normal tenant/privacy-aware writer retains it for history when
      // no authorized Web Session counterpart becomes available.
      if (tenantMetaInboundPersistenceEnabled) {
        await persistInboundMessage({
          clientId: tenantClientId,
          phoneNumberId,
          waId: identity.waId,
          waIdCanonical: logicalSenderWaIdCanonical,
          messageId: message.messageId,
          type: "UNKNOWN",
          allowlistHit: false,
          requestId: meta?.requestId,
          rawPayload: { ...message.raw, [INBOX_UNSUPPORTED_PLACEHOLDER]: true } as Prisma.InputJsonObject,
        });
      }
      continue;
    }
    const quotaExcludeWaIds = new Set(
      planLimitsSettings.quotaExcludeWaIds
        .map((waId) => waId.replace(/\D/g, ""))
        .filter(Boolean)
    );
    const isQuotaExcludedWaId = quotaExcludeWaIds.has(normalizedFrom);

    logger.info({
      event: "allowlist.check",
      from: normalizedFrom,
      allowlistEnabled,
      allowlistCount: tenantAllowlist.length,
      hit: allowlistHit,
      route: meta?.route,
      method: meta?.method,
      requestId: meta?.requestId,
    });
    await persistEventSafe(
      "allowlist.check",
      { from: normalizedFrom, allowlistEnabled, allowlistCount: tenantAllowlist.length, hit: allowlistHit },
      normalizedFrom,
      message.messageId
    );

    if (tenantClientId) {
      const automationEligibility = evaluateHybridInboundAutomationEligibility({
        tenantActive: tenantClientStatus === "ACTIVE",
        channelAccountPresent: !tenantConfigReadinessReasons.includes("channel_account_missing"),
        channelEnabled: tenantMetaChannelEnabled,
        runtimeEnabled: tenantMetaRuntimeEnabled,
        automationEnabled: tenantMetaAutomationEnabled,
        outboundEnabled: tenantMetaOutboundEnabled,
        providerReady: hasResolvedTenantConfig,
        identityCompatible: identity.reason !== "ambiguous" && identity.reason !== "unconfirmed_account",
      });
      const logicalClaim = await claimHybridInboundLogicalMessage({
        prisma,
        clientId: tenantClientId,
        senderWaIdCanonical: logicalSenderWaIdCanonical,
        provider: "meta",
        providerMessageId: message.messageId,
        requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
        eligibility: automationEligibility,
      });
      logicalClaimForProcessing = logicalClaim;
      if (logicalClaim.reason === "provider_ineligible") {
        await persistInboundSafe({
          waId: message.from,
          messageId: message.messageId,
          type: mapMessageType(message.type),
          bodyText: message.text,
          allowlistHit,
          occurredAt: parseWebhookTimestampToDate(message.timestamp),
          rawPayload: { ...message.raw, text: message.text, timestamp: message.timestamp },
        });
        await saveIncomingMessageSafe(toStoredIncomingMessage(message, status, allowlistHit));
        logger.info({
          event: "whatsapp.meta.inbound.automation_skipped",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          reason: automationEligibility.reason,
          requestId: meta?.requestId,
        });
        continue;
      }
      if (!logicalClaim.claimed) {
        await reconcileMetaContactIdentityForPersistedInbound({ waId: normalizedFrom, messageId: message.messageId, occurredAt: new Date(message.timestamp) });
        logger.info({
          event: "whatsapp.meta.inbound.duplicate",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          reason: "hybrid_logical_message_exists",
          logicalInboundKeyHash: logicalClaim.key.hash,
          winningProvider: logicalClaim.winningProvider,
          duplicateProvider: "meta",
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "whatsapp.meta.inbound.duplicate",
          {
            reason: "hybrid_logical_message_exists",
            logicalInboundKeyHash: logicalClaim.key.hash,
            winningProvider: logicalClaim.winningProvider,
            duplicateProvider: "meta",
          },
          normalizedFrom,
          message.messageId
        );
        continue;
      }
      if (logicalClaim.key) {
        const runtimeFence = await markHybridInboundRuntimeEffectStarted({
          prisma,
          clientId: tenantClientId,
          senderWaIdCanonical: logicalSenderWaIdCanonical,
          provider: "meta",
          providerMessageId: message.messageId,
          requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
        });
        if (!runtimeFence.marked && runtimeFence.reason !== "already_marked") {
          throw new Error(`hybrid_inbound_runtime_fence_denied:${runtimeFence.reason}`);
        }
      }
      logicalRuntimeEffectStarted = true;
    }
    if (identity.reason === "resolved") {
      normalizedFrom = identity.waId;
      canonicalWaId = canonicalizeBrazilWaId(identity.waId);
      message = { ...message, from: identity.waId };
    }

    if (
      allowlistHit &&
      !isQuotaExcludedWaId &&
      tenantClientId &&
      typeof planLimitsSettings.quotaMonthlyConversations === "number" &&
      planLimitsSettings.quotaMonthlyConversations >= 0
    ) {
      const { period, from, to } = getMonthRangeUtc(new Date());
      let quotaBlocked = false;
      let quotaUsed = 0;

      try {
        const distinctInboundWaIds = await prisma.inboundMessage.groupBy({
          by: ["waId"],
          where: {
            clientId: tenantClientId,
            allowlistHit: true,
            createdAt: { gte: from, lt: to },
          },
          _count: { waId: true },
        });
        quotaUsed = distinctInboundWaIds
          .map((row) => normalizeWaId(row.waId))
          .filter((waId) => !quotaExcludeWaIds.has(waId)).length;
        const existingThisMonth = await prisma.inboundMessage.findFirst({
          where: {
            clientId: tenantClientId,
            waId: normalizedFrom,
            allowlistHit: true,
            createdAt: { gte: from, lt: to },
          },
          select: { id: true },
        });
        const isNewThisMonth = !existingThisMonth;

        if (quotaUsed >= planLimitsSettings.quotaMonthlyConversations && isNewThisMonth) {
          quotaBlocked = true;
          logger.info({
            event: "quota.blocked",
            tenantId: appliedTenantConfig.id,
            clientKey: tenantClientKey,
            limit: planLimitsSettings.quotaMonthlyConversations,
            used: quotaUsed,
            period,
            waId: maskNumber(normalizedFrom),
            requestId: meta?.requestId,
          });
        } else {
          logger.info({
            event: "quota.checked",
            tenantId: appliedTenantConfig.id,
            clientKey: tenantClientKey,
            limit: planLimitsSettings.quotaMonthlyConversations,
            used: quotaUsed,
            period,
            isNewThisMonth,
            waId: maskNumber(normalizedFrom),
            requestId: meta?.requestId,
          });
        }
      } catch (error) {
        logger.error({
          event: "quota.calc_error",
          tenantId: appliedTenantConfig.id,
          clientKey: tenantClientKey,
          period,
          message: (error as Error).message,
          requestId: meta?.requestId,
        });
      }

      if (quotaBlocked) {
        await persistInboundSafe({
          waId: message.from,
          messageId: message.messageId,
          type: mapMessageType(message.type),
          bodyText: message.text,
          allowlistHit,
          occurredAt: parseWebhookTimestampToDate(message.timestamp),
          rawPayload: {
            ...message.raw,
            text: message.text,
            timestamp: message.timestamp,
          },
        });

        await saveIncomingMessageSafe(
          toStoredIncomingMessage(message, status, allowlistHit)
        );

        logger.info({
          event: "webhook.message",
          messageId: message.messageId,
          from: maskNumber(message.from),
          type: message.type,
          status,
          allowlistHit,
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "webhook.message",
          { messageId: message.messageId, from: message.from, type: message.type, status, allowlistHit },
          message.from,
          message.messageId
        );

        const quotaReplyTo = env.WHATSAPP_SANDBOX
          ? env.WHATSAPP_SANDBOX_TO || normalizedFrom
          : inboundProviderWaId;
        const quotaLimit = planLimitsSettings.quotaMonthlyConversations;
        const rawQuotaTemplate =
          typeof planLimitsSettings.quotaBlockedReplyText === "string" &&
          planLimitsSettings.quotaBlockedReplyText.trim()
            ? planLimitsSettings.quotaBlockedReplyText.trim()
            : DEFAULT_QUOTA_BLOCKED_TEXT;
        const replyText = renderQuotaBlockedText(rawQuotaTemplate, {
          tenantName: appliedTenantConfig.name || tenantClientKey || "nosso time",
          period,
          used: quotaUsed,
          limit: quotaLimit,
          attendantWaidMasked: appliedTenantConfig.handoffAttendantWaid
            ? maskNumber(appliedTenantConfig.handoffAttendantWaid)
            : "",
        });
        await sendPassiveOutboundText({
          toE164: quotaReplyTo,
          waId: normalizedFrom,
          intent: undefined,
          messageId: message.messageId,
          replyText,
          guard: undefined,
        });
        continue;
      }
    }

    if (
      allowlistHit &&
      isQuotaExcludedWaId &&
      typeof planLimitsSettings.quotaMonthlyConversations === "number" &&
      planLimitsSettings.quotaMonthlyConversations >= 0
    ) {
      logger.info({
        event: "quota.excluded",
        tenantId: appliedTenantConfig.id,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        requestId: meta?.requestId,
      });
    }

    if (tenantClientId && phoneNumberId) {
      const prepared = await prepareAcceptedCampaignReturnConversation(prisma, {
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: normalizedFrom,
        provider: "meta",
        channelAccountId: phoneNumberId,
        inboundAt: parseWebhookTimestampToDate(message.timestamp),
      });
      if (prepared.reason === "resolved") {
        normalizedFrom = prepared.waId;
        canonicalWaId = canonicalizeBrazilWaId(prepared.waId);
        message = { ...message, from: prepared.waId };
      }
    }
    const existingRuntimeForInbound = await storage.getConversation(normalizedFrom, tenantClientKey);
    const persistedRuntimeForInbound =
      existingRuntimeForInbound ? null : await loadPersistedRuntimeForInbound(normalizedFrom, message.timestamp);
    const directConversationForInbound = await loadDirectConversationForInbound(normalizedFrom);
    let currentConversation =
      existingRuntimeForInbound ??
      persistedRuntimeForInbound ??
      (await getOrCreateConversation(
        storage,
        tenantClientKey,
        normalizedFrom,
        message.timestamp
      ));
    if (!currentConversation.channel || !currentConversation.provider || !currentConversation.channelAccountId) {
      currentConversation = {
        ...currentConversation,
        channel: currentConversation.channel ?? "whatsapp",
        provider: currentConversation.provider ?? "meta",
        channelAccountId: currentConversation.channelAccountId ?? phoneNumberId ?? null,
      };
    }
    const inboundDate = parseWebhookTimestampToDate(message.timestamp);
    const shouldResetClosedConversation = shouldResetClosedConversationForBotReentry({
      status: existingRuntimeForInbound?.status ?? null,
      closedAt: existingRuntimeForInbound?.closedAt ?? null,
      inboundAt: inboundDate,
    });
    const shouldResetForBotReentry =
      Boolean(directConversationForInbound?.deletedAt) ||
      Boolean(existingRuntimeForInbound && !directConversationForInbound) ||
      shouldResetClosedConversation;
    if (shouldResetForBotReentry) {
      currentConversation = resetConversationForBotReentry(currentConversation, message.timestamp);
      await storage.upsertConversation(currentConversation);
      currentConversation = await storage.getConversation(currentConversation.waId, tenantClientKey) ?? currentConversation;
      const resetReason = directConversationForInbound?.deletedAt
        ? "inbound_after_soft_delete"
        : shouldResetClosedConversation
          ? "inbound_after_closed_conversation"
          : "stale_runtime_without_active_conversation";
      logger.info({
        event: "conversation.reentry.reset_to_bot",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        conversationId: directConversationForInbound?.id ?? null,
        waId: maskNumber(normalizedFrom),
        reason: resetReason,
        requestId: meta?.requestId,
      });
    }
    const activeCycleResult = ensureActiveServiceCycle(currentConversation, inboundDate, "meta_cloud");
    currentConversation = activeCycleResult.state;
    if (activeCycleResult.created) {
      await storage.upsertConversation(currentConversation);
      currentConversation = await storage.getConversation(currentConversation.waId, tenantClientKey) ?? currentConversation;
      await recordServiceCycleEvent({
        prisma,
        clientId: tenantClientId,
        conversationId: directConversationForInbound?.id ?? null,
        waId: normalizedFrom,
        waIdCanonical: canonicalizeBrazilWaId(normalizedFrom),
        requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
        action: "started",
        cycle: activeCycleResult.cycle,
      });
    }
    const persistedInbound = await prisma.inboundMessage.findUnique({
      where: {
        clientId_messageId: {
          clientId: tenantClientId,
          messageId: message.messageId,
        },
      },
      select: { rawPayload: true },
    });
    if (persistedInbound) {
      await prisma.inboundMessage.update({
        where: {
          clientId_messageId: {
            clientId: tenantClientId,
            messageId: message.messageId,
          },
        },
        data: {
          rawPayload: withServiceCycleSnapshot(persistedInbound.rawPayload, activeCycleResult.cycle),
        },
      });
    }
    const isAdmin =
      env.WHATSAPP_ADMIN_ALLOWLIST.length > 0 &&
      env.WHATSAPP_ADMIN_ALLOWLIST.includes(normalizedFrom);
    const debugCommand = parseDebugCloseWindowCommand(message.text);
    if (debugCommand && isAdmin && !env.DISABLE_DEBUG_COMMANDS) {
      const targetWaId = normalizeWaId(debugCommand.waId);
      const targetConversation = await getOrCreateOutboundConversation(
        storage,
        tenantClientKey,
        targetWaId,
        message.timestamp
      );
      const pastIso = new Date(Date.now() - 48 * 60 * 60 * 1000).toISOString();
      const closedWindowState = {
        ...targetConversation,
        lastInboundAt: pastIso,
        window: { isOpen: false, expiresAt: pastIso },
      };
      await upsertConversationSafe(closedWindowState);
      logger.info({
        event: "admin.debug.closewindow",
        waId: maskNumber(targetWaId),
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      const updatedMeta = updateInboundMeta(
        currentConversation,
        message.messageId,
        message.timestamp
      );
      await upsertConversationSafe(updatedMeta);
      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      if (env.outboundEnabled && !env.WHATSAPP_SANDBOX) {
        const credentials = await resolveCurrentTenantCredentials();
        await sendTextMessage(
          normalizedFrom,
          `Janela 24h fechada para ${targetWaId}.`,
          credentials ?? undefined
        );
      }
      continue;
    }

    if (tenantClientId) {
      await ensureLeadForConversation({
        tenantId: tenantClientId,
        waId: normalizedFrom,
        name: message.profileName ?? undefined,
        phoneNumberId: phoneNumberId ?? undefined,
      });
    }

    const templateCommand = parseTemplateCommand(message.text);
    if (templateCommand) {
      const now = Date.now();
      const existingExpiry = adminTemplateDedup.get(message.messageId);
      if (existingExpiry && existingExpiry > now) {
        logger.warn({
          event: "admin.template.duplicate",
          waId: maskNumber(normalizedFrom),
          from: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        continue;
      }
      adminTemplateDedup.set(message.messageId, now + ADMIN_TEMPLATE_TTL_MS);
      for (const [key, expiry] of adminTemplateDedup.entries()) {
        if (expiry <= now) {
          adminTemplateDedup.delete(key);
        }
      }

      if (!isAdmin) {
        logger.warn({
          event: "admin.template.denied",
          waId: maskNumber(normalizedFrom),
          from: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        const updatedMeta = updateInboundMeta(
          currentConversation,
          message.messageId,
          message.timestamp
        );
        await upsertConversationSafe(updatedMeta);
        await saveIncomingMessageSafe(
          toStoredIncomingMessage(message, status, allowlistHit)
        );
        continue;
      }

      const templateConfig = resolveTemplateKey(templateCommand.templateKey);
      if (!templateConfig) {
        logger.error({
          event: "admin.template.error",
          waId: maskNumber(normalizedFrom),
          from: maskNumber(normalizedFrom),
          targetWaId: maskNumber(normalizedFrom),
          templateKey: templateCommand.templateKey || "missing",
          errorMessage: "template_key_not_found",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        const updatedMeta = updateInboundMeta(
          currentConversation,
          message.messageId,
          message.timestamp
        );
        await upsertConversationSafe(updatedMeta);
        await saveIncomingMessageSafe(
          toStoredIncomingMessage(message, status, allowlistHit)
        );
        continue;
      }

      const targetWaId = normalizeWaId(
        templateCommand.targetWaId ?? normalizedFrom
      );
      logger.info({
        event: "admin.template.requested",
        waId: maskNumber(targetWaId),
        from: maskNumber(normalizedFrom),
        targetWaId: maskNumber(targetWaId),
        templateKey: templateConfig.key,
        templateName: templateConfig.name,
        language: templateConfig.language,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });

      if (!env.outboundEnabled) {
        logger.error({
          event: "admin.template.error",
          waId: maskNumber(targetWaId),
          from: maskNumber(normalizedFrom),
          targetWaId: maskNumber(targetWaId),
          templateKey: templateConfig.key,
          templateName: templateConfig.name,
          language: templateConfig.language,
          errorMessage: "outbound_disabled",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        const updatedMeta = updateInboundMeta(
          currentConversation,
          message.messageId,
          message.timestamp
        );
        await upsertConversationSafe(updatedMeta);
        await saveIncomingMessageSafe(
          toStoredIncomingMessage(message, status, allowlistHit)
        );
        continue;
      }

      logger.info({
        event: "admin.template.sending",
        waId: maskNumber(targetWaId),
        from: maskNumber(normalizedFrom),
        targetWaId: maskNumber(targetWaId),
        templateKey: templateConfig.key,
        templateName: templateConfig.name,
        language: templateConfig.language,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });

      const result = await sendTemplateMessage(
        targetWaId,
        templateConfig.name,
        templateConfig.language,
        (await resolveCurrentTenantCredentials()) ?? undefined
      );

      if (result.ok) {
        logger.info({
          event: "admin.template.sent",
          waId: maskNumber(targetWaId),
          from: maskNumber(normalizedFrom),
          targetWaId: maskNumber(targetWaId),
          templateKey: templateConfig.key,
          templateName: templateConfig.name,
          language: templateConfig.language,
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        const sentAt = new Date();
        await prisma.conversationRuntimeState.upsert({
          where: { clientId_waId: { clientId: tenantClientId, waId: targetWaId } },
          create: {
            clientId: tenantClientId,
            waId: targetWaId,
            waIdCanonical: canonicalizeBrazilWaId(targetWaId),
            conversationKey: makeConversationKey(tenantClientKey, targetWaId),
            channel: "whatsapp",
            provider: "meta",
            firstSeenAt: sentAt,
            windowIsOpen: false,
            windowExpiresAt: null,
            lastInboundAt: null,
            lastOutboundAt: sentAt,
            lastOutboundMessageId: result.messageId ?? null,
            templateNeeded: false,
            answers: {},
          },
          update: {
            lastOutboundAt: sentAt,
            lastOutboundMessageId: result.messageId ?? null,
            templateNeeded: false,
            templateSuggested: null,
            lastNeedAt: null,
            lastIntent: null,
          },
        });
      } else {
        logger.error({
          event: "admin.template.error",
          waId: maskNumber(targetWaId),
          from: maskNumber(normalizedFrom),
          targetWaId: maskNumber(targetWaId),
          templateKey: templateConfig.key,
          templateName: templateConfig.name,
          language: templateConfig.language,
          errorMessage: result.errorBody ?? "send_failed",
          errorCode: result.status,
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }

      const updatedMeta = updateInboundMeta(
        currentConversation,
        message.messageId,
        message.timestamp
      );
      await upsertConversationSafe(updatedMeta);
      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      continue;
    }

    const adminResult = isAdmin
      ? applyAdminCommand(currentConversation, message.text)
      : { handled: false, state: currentConversation };
    if (isAdmin && adminResult.handled) {
      const updatedByAdmin = updateInboundMeta(
        adminResult.state,
        message.messageId,
        message.timestamp
      );
      await upsertConversationSafe(updatedByAdmin);
      if (adminResult.action === "pause") {
        logger.info({
          event: "bot.pause",
          waId: maskNumber(normalizedFrom),
          reason: "admin",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (adminResult.action === "resume") {
        logger.info({
          event: "bot.resume",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "admin_command",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    const currentHandoffStatus = getHandoffStatus(currentConversation);
    const supervisedAiHandoffEnabled = isSupervisedAiHandoffEnabled();
    if (currentHandoffStatus === "active") {
      let blockedState = updateInboundMeta(
        currentConversation,
        message.messageId,
        message.timestamp
      );
      if (blockedState.mode !== "HUMAN") {
        logger.warn({
          event: "ai.orchestrator.invalid_state_detected",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(normalizedFrom),
          reason: "active_handoff_without_human_mode",
          mode: blockedState.mode,
          handoffStatus: blockedState.handoff.status,
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "ai.orchestrator.invalid_state_detected",
          {
            action: "ai.orchestrator.invalid_state_detected",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
            reason: "active_handoff_without_human_mode",
            mode: blockedState.mode,
            handoffStatus: blockedState.handoff.status,
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
        blockedState = clearChatbotRuntime({
          ...blockedState,
          mode: "HUMAN",
          status: blockedState.status ?? "WAITING",
          assignedUserId: blockedState.assignedUserId ?? null,
          assignedTo: blockedState.assignedTo ?? null,
          assignedAt: blockedState.assignedAt ?? null,
        });
      }
      await upsertConversationSafe(blockedState);
      await persistConversationSafe({
        waId: blockedState.waId,
        windowIsOpen: blockedState.window.isOpen,
        windowExpiresAt: blockedState.window.expiresAt,
        lastInboundAt: blockedState.lastInboundAt ?? null,
        lastOutboundAt: blockedState.lastOutboundAt ?? null,
        departmentId: blockedState.departmentId ?? null,
      });
      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      await persistInboundSafe({
        waId: message.from,
        messageId: message.messageId,
        type: mapMessageType(message.type),
        bodyText: message.text,
        allowlistHit,
        occurredAt: parseWebhookTimestampToDate(message.timestamp),
        rawPayload: {
          ...message.raw,
          text: message.text,
          timestamp: message.timestamp,
        },
      });
      logger.info({
        event: "handoff.blocked",
        waId: maskNumber(normalizedFrom),
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "handoff_active",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    if (
      currentHandoffStatus === "pending" &&
      tenantAutomaticHandoffEnabled &&
      shouldRunLegacyHandoffAutomation({
        disableLegacyFlows: automationFlags.disableLegacyFlows,
        supervisedAiHandoffEnabled,
        wasPending: true,
        hasConfigurableChatbotFlow: false,
      })
    ) {
      const pendingState = updateInboundMeta(
        currentConversation,
        message.messageId,
        message.timestamp
      );
      const handoffResult = handleHandoff(
        pendingState,
        message.text,
        message.timestamp
      );
      let updatedConversation = handoffResult.state;

      if (handoffResult.outcome === "requested") {
        logger.info({
          event: "handoff.pending_invalid_reply",
          waId: maskNumber(normalizedFrom),
          textLength: message.text ? message.text.length : 0,
          hasText: Boolean(message.text),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (handoffResult.outcome === "accepted") {
        if (updatedConversation.mode !== "HUMAN") {
          logger.warn({
            event: "ai.orchestrator.invalid_state_detected",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            waId: maskNumber(normalizedFrom),
            reason: "legacy_pending_handoff_acceptance_without_human_mode",
            mode: updatedConversation.mode,
            handoffStatus: updatedConversation.handoff.status,
            requestId: meta?.requestId,
          });
          await persistEventSafe(
            "ai.orchestrator.invalid_state_detected",
            {
              action: "ai.orchestrator.invalid_state_detected",
              clientId: tenantClientId || null,
              clientKey: tenantClientKey || null,
              reason: "legacy_pending_handoff_acceptance_without_human_mode",
              mode: updatedConversation.mode,
              handoffStatus: updatedConversation.handoff.status,
            } as Prisma.InputJsonValue,
            normalizedFrom,
            message.messageId
          );
        }
        updatedConversation = await ensurePendingHandoffRouting({
          ...clearChatbotRuntime(updatedConversation),
          mode: "HUMAN" as const,
          assignedUserId: null,
          assignedTo: null,
          assignedAt: null,
          status: "WAITING",
          closedAt: null,
        });
        logger.info({
          event: "handoff.confirm.accepted",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "bot.pause",
          waId: maskNumber(normalizedFrom),
          reason: "handoff_confirmed",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (handoffResult.outcome === "declined") {
        logger.info({
          event: "handoff.confirm.declined",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "bot.resume",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }

      updatedConversation = await upsertConversationSafe(updatedConversation);
      logConversationWindow(updatedConversation, meta);
      logConversationIntent(updatedConversation, meta);
      await persistEventSafe(
        "conversation.window",
        {
          waId: updatedConversation.waId,
          isOpen: updatedConversation.window.isOpen,
          expiresAt: updatedConversation.window.expiresAt,
        },
        updatedConversation.waId,
        message.messageId
      );
      await persistEventSafe(
        "conversation.intent",
        { waId: updatedConversation.waId, intent: updatedConversation.intent ?? "unknown" },
        updatedConversation.waId,
        message.messageId
      );
      await persistConversationSafe({
        waId: updatedConversation.waId,
        windowIsOpen: updatedConversation.window.isOpen,
        windowExpiresAt: updatedConversation.window.expiresAt,
        lastInboundAt: updatedConversation.lastInboundAt ?? null,
        lastOutboundAt: updatedConversation.lastOutboundAt ?? null,
      });

      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      await persistInboundSafe({
        waId: message.from,
        messageId: message.messageId,
        type: mapMessageType(message.type),
        bodyText: message.text,
        allowlistHit,
        occurredAt: parseWebhookTimestampToDate(message.timestamp),
        rawPayload: {
          ...message.raw,
          text: message.text,
          timestamp: message.timestamp,
        },
      });
      await notifyHandoffLeadArrivalOnRuntimeTransition({
        previousState: currentConversation,
        nextState: updatedConversation,
        messageId: message.messageId,
        receivedMedia: isWhatsAppInboundMediaMessage(message.type),
        reason: "legacy_pending_handoff_runtime_transition",
      });
      updatedConversation = await sendRuntimeHandoffMediaNotice({
        previousState: currentConversation,
        nextState: updatedConversation,
        messageId: message.messageId,
        toE164: inboundProviderWaId,
        allowlistHit,
        receivedMedia: isWhatsAppInboundMediaMessage(message.type),
        replyAlreadyPlanned: Boolean(handoffResult.replyText?.trim()),
      });

      logger.info({
        event: "webhook.message",
        messageId: message.messageId,
        from: maskNumber(message.from),
        type: message.type,
        status,
        allowlistHit,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });

      if (!allowlistHit || !handoffResult.replyText || !env.outboundEnabled) {
        continue;
      }

      const decision = decideOutboundPolicy({
        state: updatedConversation,
        now: Date.now(),
        isSandbox: env.WHATSAPP_SANDBOX,
        outOfWindowTemplate: env.WHATSAPP_OUT_OF_WINDOW_TEMPLATE,
        sandboxTemplate: "hello_world",
      });

      if (decision.action === "block") {
        const nowIso = new Date().toISOString();
        const resolvedTemplate = resolveTemplateForIntent(
          updatedConversation.intent,
          tenantClientKey
        );
        const blockedConversation = markTemplateNeeded(updatedConversation, {
          templateSuggested: resolvedTemplate.name,
          atIso: nowIso,
          intent: updatedConversation.intent,
          lastInboundMessageId: message.messageId,
        });
        await upsertConversationSafe(blockedConversation);
        for (const event of decision.events ?? []) {
          if (event.event === "outbound.blocked.window_closed") {
            logger.warn({
              event: "outbound.blocked.window_closed",
              messageId: message.messageId,
              waId: maskNumber(normalizedFrom),
              intent: updatedConversation.intent ?? "unknown",
              policy: decision.policy,
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              route: meta?.route,
              method: meta?.method,
              requestId: meta?.requestId,
            });
          }
          if (event.event === "outbound.needs_template") {
            logger.warn({
              event: "outbound.needs_template",
              messageId: message.messageId,
              waId: maskNumber(normalizedFrom),
              intent: updatedConversation.intent ?? "unknown",
              suggestedTemplate: resolvedTemplate.name,
              language: resolvedTemplate.language,
              suggestedLanguage: resolvedTemplate.language,
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              route: meta?.route,
              method: meta?.method,
              requestId: meta?.requestId,
            });
          }
        }
        await persistOutboundBlockedSafe({
          waId: normalizedFrom,
          messageId: message.messageId,
          type: MessageType.TEMPLATE,
          templateName: resolvedTemplate.name,
          templateLang: resolvedTemplate.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
          reason: "window_closed",
          policy: decision.policy,
        });
        await attemptTemplateFallback({
          waId: normalizedFrom,
          toE164: inboundProviderWaId,
          intent: updatedConversation.intent,
          messageId: message.messageId,
        });
        continue;
      }

      const replyType = decision.replyType ?? "text";
      if (replyType === "text" && !env.OUTBOUND_TEXT_ENABLED) {
        logger.error({
          event: "outbound.text.failed",
          waId: maskNumber(normalizedFrom),
          to: maskNumber(message.from),
          intent: updatedConversation.intent ?? "unknown",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          requestId: meta?.requestId,
          rid: message.messageId,
          messageId: message.messageId,
          reason: "disabled",
        });
        await attemptTemplateFallback({
          waId: normalizedFrom,
          toE164: inboundProviderWaId,
          intent: updatedConversation.intent,
          messageId: message.messageId,
        });
        continue;
      }
      const toForReply = env.WHATSAPP_SANDBOX
        ? env.WHATSAPP_SANDBOX_TO || normalizedFrom
        : inboundProviderWaId;

      if (replyType === "text" && !env.OUTBOUND_TEXT_ENABLED) {
        logger.error({
          event: "outbound.text.failed",
          waId: maskNumber(normalizedFrom),
          to: maskNumber(toForReply),
          intent: updatedConversation.intent ?? "unknown",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          requestId: meta?.requestId,
          rid: message.messageId,
          messageId: message.messageId,
          reason: "disabled",
        });
        await attemptTemplateFallback({
          waId: normalizedFrom,
          toE164: inboundProviderWaId,
          intent: updatedConversation.intent,
          messageId: message.messageId,
        });
        continue;
      }

      logger.info({
        event: "reply.sending",
        messageId: message.messageId,
        replyType,
        to: maskNumber(message.from),
        toResolved: maskNumber(toForReply),
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });

      const sendPromise =
        replyType === "template"
          ? sendReactiveTemplateMessage({
              toE164: toForReply,
              waId: normalizedFrom,
              messageId: message.messageId,
              templateName: decision.templateName ?? env.WHATSAPP_OUT_OF_WINDOW_TEMPLATE,
              templateLanguage: decision.templateLanguage ?? "pt_BR",
            })
          : sendPassiveOutboundText({
              runtimeWriteToken: updatedConversation.runtimeWriteToken,
              toE164: toForReply,
              waId: normalizedFrom,
              intent: updatedConversation.intent,
              messageId: message.messageId,
              replyText: handoffResult.replyText,
              guard: undefined,
            });

      void sendPromise
        .then(async (result) => {
          if (result.ok) {
            await storage.updateMessage(message.messageId, {
              status: "replied",
              repliedAt: new Date().toISOString(),
              replyType,
            });
            await persistOutboundConversation(
              updatedConversation,
              result.messageId
            );
            logger.info({
              event: "reply.sent",
              messageId: message.messageId,
              replyType,
              status: result.status,
              route: meta?.route,
              method: meta?.method,
              requestId: meta?.requestId,
            });
          } else {
            logger.error({
              event: "reply.error",
              messageId: message.messageId,
              replyType,
              status: result.status,
              errorBody: result.errorBody,
              route: meta?.route,
              method: meta?.method,
              requestId: meta?.requestId,
            });
          }
        })
        .catch((error) => {
          logger.error({
            event: "reply.error",
            messageId: message.messageId,
            replyType,
            error: (error as Error).message,
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
        });
      continue;
    }

    const inboundConversation = updateInbound(
      currentConversation,
      message.messageId,
      message.timestamp,
      message.text
    );
    const nextVersion = (conversationVersionByWaId.get(normalizedFrom)?.version ?? 0) + 1;
    conversationVersionByWaId.set(normalizedFrom, {
      version: nextVersion,
      lastInboundAt: inboundConversation.lastInboundAt,
    });
    const inboundGuard = {
      version: nextVersion,
      lastInboundAt: inboundConversation.lastInboundAt,
    };
    let updatedConversation = inboundConversation;
    if (
      supervisedAiHandoffEnabled &&
      updatedConversation.handoff.status === "pending"
    ) {
      logger.info({
        event: "ai.orchestrator.handoff_legacy_blocked",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        reason: "legacy_pending_replaced_by_supervised_handoff",
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_legacy_blocked",
        {
          action: "ai.orchestrator.handoff_legacy_blocked",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          reason: "legacy_pending_replaced_by_supervised_handoff",
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
      updatedConversation = {
        ...updatedConversation,
        mode: "BOT",
        handoff: {
          ...updatedConversation.handoff,
          status: "none",
          releasedAt: message.timestamp,
        },
      };
      logger.info({
        event: "ai.orchestrator.handoff_unified",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        reason: "legacy_pending_cleared",
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_unified",
        {
          action: "ai.orchestrator.handoff_unified",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          reason: "legacy_pending_cleared",
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
    }
    const pendingOffer = updatedConversation.answers?.aiOrchestrator?.pendingOffer;
    const activePrompt = updatedConversation.answers?.aiOrchestrator?.activePrompt;
    const aiHandoffPrompt =
      (activePrompt?.type === "handoff_confirmation"
        ? {
            prompted: true,
            promptedAt: activePrompt.createdAt,
            messageId: activePrompt.messageId,
            reason: "active_prompt_handoff_confirmation",
            score: 3,
            awaitingConfirmation: true,
            confirmationRetryCount: activePrompt.retryCount ?? 0,
          }
        : undefined) ??
      updatedConversation.answers?.aiOrchestrator?.handoffPrompt ??
      (pendingOffer?.type === "handoff"
        ? {
            prompted: true,
            promptedAt: pendingOffer.promptedAt,
            messageId: pendingOffer.messageId,
            reason: "pending_offer_handoff",
            score: 3,
            awaitingConfirmation: true,
            confirmationRetryCount: pendingOffer.retryCount ?? 0,
          }
        : undefined);
    if (
      tenantAutomaticHandoffEnabled &&
      aiHandoffPrompt?.awaitingConfirmation === true &&
      updatedConversation.mode !== "HUMAN" &&
      updatedConversation.handoff.status === "none"
    ) {
      const normalizedConfirmation = normalizeHandoffConfirmationText(message.text);
      const previousAiOrchestrator = updatedConversation.answers?.aiOrchestrator;
      const persistCurrentInboundForHandoff = async (state: ConversationState) => {
        const persistedState = await upsertConversationSafe(state);
        await persistConversationSafe({
          waId: persistedState.waId,
          windowIsOpen: persistedState.window.isOpen,
          windowExpiresAt: persistedState.window.expiresAt,
          lastInboundAt: persistedState.lastInboundAt ?? null,
          lastOutboundAt: persistedState.lastOutboundAt ?? null,
          departmentId: persistedState.departmentId ?? null,
        });
        await saveIncomingMessageSafe(
          toStoredIncomingMessage(message, status, allowlistHit)
        );
        await persistInboundSafe({
          waId: message.from,
          messageId: message.messageId,
          type: mapMessageType(message.type),
          bodyText: message.text,
          allowlistHit,
          occurredAt: parseWebhookTimestampToDate(message.timestamp),
          rawPayload: {
            ...message.raw,
            text: message.text,
            timestamp: message.timestamp,
          },
        });
        logger.info({
          event: "webhook.message",
          messageId: message.messageId,
          from: maskNumber(message.from),
          type: message.type,
          status,
          allowlistHit,
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        // persistConversationWindow may legitimately assign the newly accepted handoff
        // and therefore advance the runtime revision. Refresh only when the same inbound
        // still owns an active HUMAN handoff; later inbound, close or BOT re-entry stays
        // fenced by the stale token returned above.
        const postPersistenceState = await storage.getConversation(
          persistedState.waId,
          tenantClientKey
        );
        const sameAcceptedInbound =
          postPersistenceState?.lastInboundMessageId === message.messageId &&
          postPersistenceState.mode === "HUMAN" &&
          postPersistenceState.handoff.status === "active" &&
          (postPersistenceState.status === "WAITING" ||
            postPersistenceState.status === "IN_PROGRESS");
        return sameAcceptedInbound ? postPersistenceState : persistedState;
      };
      logger.info({
        event: "ai.orchestrator.handoff_confirmation.received",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        messageId: message.messageId,
        decision: normalizedConfirmation,
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_confirmation.received",
        {
          action: "ai.orchestrator.handoff_confirmation.received",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          decision: normalizedConfirmation,
          promptMessageId: aiHandoffPrompt.messageId,
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );

      if (normalizedConfirmation === "accepted") {
        const clearedAnswers: ConversationState["answers"] = {
          ...(updatedConversation.answers ?? {}),
          aiOrchestrator: {
            ...(previousAiOrchestrator ?? {}),
            handoffPrompt: {
              ...aiHandoffPrompt,
              awaitingConfirmation: false,
              confirmationRetryCount: aiHandoffPrompt.confirmationRetryCount ?? 0,
            },
            pendingOffer: {
              type: "none",
              promptedAt: new Date().toISOString(),
              messageId: message.messageId,
              retryCount: pendingOffer?.retryCount ?? 0,
            },
            activePrompt: undefined,
            handoffRecommended: true,
            lastMessageId: message.messageId,
            lastNextActionAt: new Date().toISOString(),
          },
        };
        const handoffReply =
          "Perfeito. Vou encaminhar seu atendimento para uma pessoa da equipe.";
        const transition = await persistAcceptedHandoffTransition({
          sourceState: {
            ...updatedConversation,
            answers: clearedAnswers,
            mode: "BOT",
            handoff: {
              ...updatedConversation.handoff,
              status: "none",
            },
          },
          buildActivatedState: async (sourceState) => {
            const activatedHandoff = activateHumanHandoff(
              clearChatbotRuntime({
                ...sourceState,
                answers: clearedAnswers,
              }),
              message.timestamp,
              handoffReply
            );
            return ensurePendingHandoffRouting({
              ...activatedHandoff.state,
              mode: "HUMAN" as const,
              assignedUserId: null,
              assignedTo: null,
              assignedAt: null,
              status: "WAITING",
              closedAt: null,
            });
          },
          persistActivation: persistCurrentInboundForHandoff,
        });
        updatedConversation = transition.state;
        if (!transition.persisted) {
          logger.error({
            event: "ai.orchestrator.handoff_activation.persistence_failed",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            waId: maskNumber(normalizedFrom),
            mode: updatedConversation.mode,
            handoffStatus: updatedConversation.handoff.status,
            status: updatedConversation.status ?? null,
            requestId: meta?.requestId,
          });
          await persistEventSafe(
            "ai.orchestrator.handoff_activation.persistence_failed",
            {
              action: "ai.orchestrator.handoff_activation.persistence_failed",
              clientId: tenantClientId || null,
              clientKey: tenantClientKey || null,
              mode: updatedConversation.mode ?? null,
              handoffStatus: updatedConversation.handoff.status,
              status: updatedConversation.status ?? null,
            } as Prisma.InputJsonValue,
            normalizedFrom,
            message.messageId
          );
          continue;
        }
        if (tenantClientId) {
          const aiCrmArtifacts = buildAiHandoffCrmArtifacts({
            state: updatedConversation,
            reason: aiHandoffPrompt.reason,
            score: aiHandoffPrompt.score,
            qualificationSchema: appliedTenantConfig?.aiQualification,
          });
          await persistAiHandoffLeadNotes({
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            waId: updatedConversation.waId,
            conversationKey: updatedConversation.conversationKey ?? null,
            messageId: message.messageId,
            promptReason: aiHandoffPrompt.reason,
            promptScore: aiHandoffPrompt.score,
            state: updatedConversation,
            qualificationSchema: appliedTenantConfig?.aiQualification,
          });
          await notifyHandoffLeadArrival({
            state: updatedConversation,
            source: "ai_orchestrator",
            messageId: message.messageId,
            reason: aiHandoffPrompt.reason,
            score: aiHandoffPrompt.score,
            crmSummary: aiCrmArtifacts.summaryNote,
          });
          publishRealtimeEvent({
            type: "conversation.handoff.updated",
            clientId: tenantClientId,
            waId: updatedConversation.waId,
            waIdCanonical: canonicalizeBrazilWaId(updatedConversation.waId),
            mode: "HUMAN",
            handoffStatus:
              updatedConversation.handoff.status === "pending" ||
              updatedConversation.handoff.status === "active"
                ? updatedConversation.handoff.status
                : "active",
            assignedUserId: updatedConversation.assignedUserId ?? null,
            departmentId: updatedConversation.departmentId ?? null,
            updatedAt: parseWebhookTimestampToDate(message.timestamp).toISOString(),
          });
        }
        logger.info({
          event: "ai.orchestrator.handoff_confirmation.accepted",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(normalizedFrom),
          mode: updatedConversation.mode,
          handoffStatus: updatedConversation.handoff.status,
          status: updatedConversation.status ?? null,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "ai.orchestrator.handoff_activated",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(normalizedFrom),
          mode: updatedConversation.mode,
          handoffStatus: updatedConversation.handoff.status,
          status: updatedConversation.status ?? null,
          departmentId: updatedConversation.departmentId ?? null,
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "ai.orchestrator.handoff_confirmation.accepted",
          {
            action: "ai.orchestrator.handoff_confirmation.accepted",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
            mode: updatedConversation.mode,
            handoffStatus: updatedConversation.handoff.status,
            status: updatedConversation.status ?? null,
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
        await persistEventSafe(
          "ai.orchestrator.handoff_activated",
          {
            action: "ai.orchestrator.handoff_activated",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
            mode: updatedConversation.mode,
            handoffStatus: updatedConversation.handoff.status,
            status: updatedConversation.status ?? null,
            departmentId: updatedConversation.departmentId ?? null,
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
        if (allowlistHit && env.outboundEnabled && env.OUTBOUND_TEXT_ENABLED) {
          const idempotencyKey = `ai.handoff.confirmation.${message.messageId}`;
          const result = await sendPassiveOutboundText({
            runtimeWriteToken: updatedConversation.runtimeWriteToken,
            toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || inboundProviderWaId : inboundProviderWaId,
            waId: normalizedFrom,
            intent: updatedConversation.intent,
            messageId: idempotencyKey,
            replyText: handoffReply,
            guard: inboundGuard,
          });
          if (result.ok) {
            updatedConversation = await persistOutboundConversation(
              updatedConversation,
              result.messageId
            );
          } else {
            await persistHandoffConfirmationOutboundFailure({
              waId: normalizedFrom,
              inboundMessageId: message.messageId,
              idempotencyKey,
              errorBody: result.errorBody,
            });
          }
        }
        continue;
      }

      if (normalizedConfirmation === "declined") {
        updatedConversation = {
          ...updatedConversation,
          handoff: {
            ...updatedConversation.handoff,
            status: "none",
            releasedAt: message.timestamp,
          },
          mode: "BOT",
          answers: {
            ...(updatedConversation.answers ?? {}),
            aiOrchestrator: {
              ...(previousAiOrchestrator ?? {}),
              handoffPrompt: {
                ...aiHandoffPrompt,
                awaitingConfirmation: false,
                confirmationRetryCount: aiHandoffPrompt.confirmationRetryCount ?? 0,
              },
              pendingOffer: {
                type: "none",
                promptedAt: new Date().toISOString(),
                messageId: message.messageId,
                retryCount: pendingOffer?.retryCount ?? 0,
              },
              activePrompt: undefined,
              handoffRecommended: false,
              lastMessageId: message.messageId,
              lastNextActionAt: new Date().toISOString(),
            },
          },
        };
        await persistCurrentInboundForHandoff(updatedConversation);
        logger.info({
          event: "ai.orchestrator.handoff_confirmation.declined",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(normalizedFrom),
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "ai.orchestrator.handoff_confirmation.declined",
          {
            action: "ai.orchestrator.handoff_confirmation.declined",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
        if (allowlistHit && env.outboundEnabled && env.OUTBOUND_TEXT_ENABLED) {
          const result = await sendPassiveOutboundText({
            runtimeWriteToken: updatedConversation.runtimeWriteToken,
            toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || inboundProviderWaId : inboundProviderWaId,
            waId: normalizedFrom,
            intent: updatedConversation.intent,
            messageId: `ai.handoff.declined.${message.messageId}`,
            replyText: "Tudo bem. Posso continuar te orientando por aqui.",
            guard: inboundGuard,
          });
          if (result.ok) {
            updatedConversation = await persistOutboundConversation(
              updatedConversation,
              result.messageId
            );
          }
        }
        continue;
      }

      if (isUsefulTextForAiContinuation(message.text)) {
        updatedConversation = {
          ...updatedConversation,
          handoff: {
            ...updatedConversation.handoff,
            status: "none",
            releasedAt: message.timestamp,
          },
          mode: "BOT",
          answers: {
            ...(updatedConversation.answers ?? {}),
            aiOrchestrator: {
              ...(previousAiOrchestrator ?? {}),
              handoffPrompt: {
                ...aiHandoffPrompt,
                awaitingConfirmation: false,
                confirmationRetryCount: aiHandoffPrompt.confirmationRetryCount ?? 0,
              },
              pendingOffer: {
                type: "none",
                promptedAt: new Date().toISOString(),
                messageId: message.messageId,
                retryCount: pendingOffer?.retryCount ?? 0,
              },
              activePrompt: undefined,
              handoffRecommended: false,
              lastNextActionAt: new Date().toISOString(),
            },
          },
        };
        logger.info({
          event: "ai.orchestrator.handoff_confirmation.cancelled_by_useful_text",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          waId: maskNumber(normalizedFrom),
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "ai.orchestrator.handoff_confirmation.cancelled_by_useful_text",
          {
            action: "ai.orchestrator.handoff_confirmation.cancelled_by_useful_text",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
      } else {
      const nextRetryCount = (aiHandoffPrompt.confirmationRetryCount ?? 0) + 1;
      const shouldClosePrompt = nextRetryCount >= 2;
      updatedConversation = {
        ...updatedConversation,
        answers: {
          ...(updatedConversation.answers ?? {}),
          aiOrchestrator: {
            ...(previousAiOrchestrator ?? {}),
            handoffPrompt: {
              ...aiHandoffPrompt,
              awaitingConfirmation: !shouldClosePrompt,
              confirmationRetryCount: nextRetryCount,
            },
            pendingOffer: {
              type: shouldClosePrompt ? "none" : "handoff",
              promptedAt: pendingOffer?.promptedAt ?? aiHandoffPrompt.promptedAt,
              messageId: pendingOffer?.messageId ?? aiHandoffPrompt.messageId,
              retryCount: nextRetryCount,
            },
            activePrompt: shouldClosePrompt
              ? undefined
              : {
                  type: "handoff_confirmation",
                  expected: "yes_no",
                  createdAt: activePrompt?.createdAt ?? aiHandoffPrompt.promptedAt,
                  messageId: activePrompt?.messageId ?? aiHandoffPrompt.messageId,
                  retryCount: nextRetryCount,
                },
            handoffRecommended: !shouldClosePrompt,
            lastMessageId: message.messageId,
            lastNextActionAt: new Date().toISOString(),
          },
        },
      };
      await persistCurrentInboundForHandoff(updatedConversation);
      logger.info({
        event: "ai.orchestrator.handoff_confirmation.invalid",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        retryCount: nextRetryCount,
        awaitingConfirmation: !shouldClosePrompt,
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_confirmation.invalid",
        {
          action: "ai.orchestrator.handoff_confirmation.invalid",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          retryCount: nextRetryCount,
          awaitingConfirmation: !shouldClosePrompt,
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
      if (allowlistHit && env.outboundEnabled && env.OUTBOUND_TEXT_ENABLED) {
        const result = await sendPassiveOutboundText({
          runtimeWriteToken: updatedConversation.runtimeWriteToken,
          toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || inboundProviderWaId : inboundProviderWaId,
          waId: normalizedFrom,
          intent: updatedConversation.intent,
          messageId: `ai.handoff.invalid.${message.messageId}`,
          replyText: shouldClosePrompt
            ? "Tudo bem. Vou continuar te orientando por aqui."
            : "Só para confirmar: você deseja falar com uma pessoa da equipe?",
          guard: inboundGuard,
        });
        if (result.ok) {
          updatedConversation = await persistOutboundConversation(
            updatedConversation,
            result.messageId
          );
        }
      }
      continue;
      }
    }
    const activePendingOffer = updatedConversation.answers?.aiOrchestrator?.pendingOffer;
    if (
      activePendingOffer &&
      activePendingOffer.type !== "none" &&
      activePendingOffer.type !== "handoff"
    ) {
      updatedConversation = {
        ...updatedConversation,
        answers: {
          ...(updatedConversation.answers ?? {}),
          aiOrchestrator: {
            ...(updatedConversation.answers?.aiOrchestrator ?? {}),
            pendingOffer: {
              type: "none",
              promptedAt: new Date().toISOString(),
              messageId: message.messageId,
              retryCount: activePendingOffer.retryCount ?? 0,
            },
          },
        },
      };
      logger.info({
        event: "ai.turn.pending_offer.consumed",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        offerType: activePendingOffer.type,
        decision: "legacy_cleared",
        route: "continue_processing",
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.turn.pending_offer.consumed",
        {
          action: "ai.turn.pending_offer.consumed",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          offerType: activePendingOffer.type,
          decision: "legacy_cleared",
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
    }
    const wasPending = currentConversation.handoff.status === "pending";
    const hasConfigurableChatbotFlow = Boolean(
      await loadChatbotFlowForConversation(updatedConversation, message.text)
    );
    const hasUnavailableActiveChatbotRuntime = Boolean(
      updatedConversation.chatbotActive &&
        extractChatbotFlowId(updatedConversation.flow) &&
        !hasConfigurableChatbotFlow
    );
    const inboundIntent = detectIntent(message.text);
    const shouldRunLegacyHandoff = shouldRunLegacyHandoffAutomation({
      disableLegacyFlows:
        automationFlags.disableLegacyFlows ||
        hasUnavailableActiveChatbotRuntime ||
        !tenantAutomaticHandoffEnabled,
      supervisedAiHandoffEnabled,
      wasPending,
      hasConfigurableChatbotFlow,
    });
    if (supervisedAiHandoffEnabled && inboundIntent === "handoff") {
      logger.info({
        event: "ai.orchestrator.handoff_legacy_blocked",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        reason: "supervised_ai_handoff_enabled",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_legacy_blocked",
        {
          action: "ai.orchestrator.handoff_legacy_blocked",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          reason: "supervised_ai_handoff_enabled",
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
      logger.info({
        event: "ai.orchestrator.handoff_unified",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        reason: "explicit_human_request_routed_to_orchestrator",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      await persistEventSafe(
        "ai.orchestrator.handoff_unified",
        {
          action: "ai.orchestrator.handoff_unified",
          clientId: tenantClientId || null,
          clientKey: tenantClientKey || null,
          reason: "explicit_human_request_routed_to_orchestrator",
        } as Prisma.InputJsonValue,
        normalizedFrom,
        message.messageId
      );
    }
    if (!shouldRunLegacyHandoff && inboundIntent === "handoff" && !supervisedAiHandoffEnabled) {
      logger.info({
        event: "handoff.legacy.skipped_configurable_chatbot",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        reason: automationFlags.disableLegacyFlows
          ? "legacy_flows_disabled"
          : hasUnavailableActiveChatbotRuntime
            ? "chatbot_flow_unavailable"
            : "chatbot_flow_available",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
    }
    const handoffResult = shouldRunLegacyHandoff
      ? handleHandoff(
          updatedConversation,
          message.text,
          message.timestamp
        )
      : { state: updatedConversation, handled: false };
    if (handoffResult.handled) {
      updatedConversation = clearChatbotRuntime(handoffResult.state);
      if (handoffResult.outcome === "requested") {
        logger.info({
          event: "handoff.detected",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "handoff.confirm.requested",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (wasPending && handoffResult.outcome === "requested") {
        logger.info({
          event: "handoff.pending_invalid_reply",
          waId: maskNumber(normalizedFrom),
          textLength: message.text ? message.text.length : 0,
          hasText: Boolean(message.text),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (handoffResult.outcome === "accepted") {
        if (updatedConversation.mode !== "HUMAN") {
          logger.warn({
            event: "ai.orchestrator.invalid_state_detected",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            waId: maskNumber(normalizedFrom),
            reason: "legacy_handoff_acceptance_without_human_mode",
            mode: updatedConversation.mode,
            handoffStatus: updatedConversation.handoff.status,
            requestId: meta?.requestId,
          });
          await persistEventSafe(
            "ai.orchestrator.invalid_state_detected",
            {
              action: "ai.orchestrator.invalid_state_detected",
              clientId: tenantClientId || null,
              clientKey: tenantClientKey || null,
              reason: "legacy_handoff_acceptance_without_human_mode",
              mode: updatedConversation.mode,
              handoffStatus: updatedConversation.handoff.status,
            } as Prisma.InputJsonValue,
            normalizedFrom,
            message.messageId
          );
        }
        updatedConversation = await ensurePendingHandoffRouting({
          ...clearChatbotRuntime(updatedConversation),
          mode: "HUMAN" as const,
          assignedUserId: null,
          assignedTo: null,
          assignedAt: null,
          status: "WAITING",
          closedAt: null,
        });
        logger.info({
          event: "handoff.confirm.accepted",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "bot.pause",
          waId: maskNumber(normalizedFrom),
          reason: "handoff_confirmed",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
      if (handoffResult.outcome === "declined") {
        logger.info({
          event: "handoff.confirm.declined",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        logger.info({
          event: "bot.resume",
          waId: maskNumber(normalizedFrom),
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
      }
    }

    if (getHandoffStatus(updatedConversation) === "active") {
      updatedConversation = await upsertConversationSafe(updatedConversation);
      await persistConversationSafe({
        waId: updatedConversation.waId,
        windowIsOpen: updatedConversation.window.isOpen,
        windowExpiresAt: updatedConversation.window.expiresAt,
        lastInboundAt: updatedConversation.lastInboundAt ?? null,
        lastOutboundAt: updatedConversation.lastOutboundAt ?? null,
        departmentId: updatedConversation.departmentId ?? null,
      });
      await saveIncomingMessageSafe(
        toStoredIncomingMessage(message, status, allowlistHit)
      );
      await persistInboundSafe({
        waId: message.from,
        messageId: message.messageId,
        type: mapMessageType(message.type),
        bodyText: message.text,
        allowlistHit,
        occurredAt: parseWebhookTimestampToDate(message.timestamp),
        rawPayload: {
          ...message.raw,
          text: message.text,
          timestamp: message.timestamp,
        },
      });
      logger.info({
        event: "handoff.blocked",
        waId: maskNumber(normalizedFrom),
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "handoff_active",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    if (isChatbotDisabledForTenant() && (updatedConversation.chatbotActive || updatedConversation.chatbotNodeId)) {
      updatedConversation = clearChatbotRuntime(updatedConversation);
      logger.info({
        event: "chatbot.runtime.cleared",
        reason: "tenant_disabled",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
      });
    }

    if (updatedConversation.flow === "quote_site" && (updatedConversation.chatbotActive || updatedConversation.chatbotNodeId)) {
      updatedConversation = clearChatbotRuntime(updatedConversation);
      logger.info({
        event: "chatbot.runtime.cleared",
        reason: "quote_site_priority",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
      });
    }

    let chatbotFlowResult: {
      handled: boolean;
      state: ConversationState;
      replyText?: string;
      flowId: string | null;
      pendingHandoff?: ChatbotPendingHandoff;
      managementInteraction?: ChatbotExecutionResult["managementInteraction"];
      events?: ChatbotExecutionResult["events"];
    } = {
      handled: false,
      state: updatedConversation,
      replyText: undefined as string | undefined,
      flowId: null as string | null,
      pendingHandoff: undefined as ChatbotPendingHandoff | undefined,
      managementInteraction: undefined,
    };
    let chatbotReplyProgressCheckpoint: ConversationState | null = null;
    let departmentChoicesPersisted = false;
    let visualParticipationPersistenceAttempted = false;
    let visualParticipationPersisted = false;
    const persistCommittedDepartmentChoices = async () => {
      if (!tenantClientId) return;
      const departmentChoices = (chatbotFlowResult.events ?? []).filter(
        (event): event is Extract<ChatbotExecutionEvent, { event: "flow.department_option.accepted" }> =>
          event.event === "flow.department_option.accepted"
      );
      const operationalChoices = (chatbotFlowResult.events ?? []).filter(
        (event): event is Extract<ChatbotExecutionEvent, { event: "flow.operational_option.accepted" }> =>
          event.event === "flow.operational_option.accepted"
      );
      if (
        chatbotFlowResult.handled &&
        !visualParticipationPersistenceAttempted &&
        !visualParticipationPersisted
      ) {
        const conversationAuthorityId =
          directConversationForInbound?.id ?? persistedConversationAuthorityIds.get(normalizedFrom) ?? null;
        if (!conversationAuthorityId) {
          logger.warn({ event: "chatbot.automation_participation.not_persisted", reason: "conversation_authority_missing", clientId: tenantClientId, clientKey: tenantClientKey, cycleId: activeCycleResult.cycle.cycleId, requestId: meta?.requestId });
        } else {
          visualParticipationPersistenceAttempted = true;
          try {
            await persistAutomationParticipation({
              eventDelegate: prisma.event,
              clientId: tenantClientId,
              conversationId: conversationAuthorityId,
              waId: normalizedFrom,
              waIdCanonical: canonicalizeBrazilWaId(normalizedFrom),
              messageId: message.messageId,
              inboundRequestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
              cycle: activeCycleResult.cycle,
              flowId: chatbotFlowResult.flowId,
              automationProfile: "VISUAL_FLOW",
              observedAt: message.timestamp,
            });
            visualParticipationPersisted = true;
          } catch (error) {
            logger.error({ event: "chatbot.automation_participation.persistence_failed", message: (error as Error).message, clientId: tenantClientId, clientKey: tenantClientKey, conversationId: conversationAuthorityId, cycleId: activeCycleResult.cycle.cycleId, requestId: meta?.requestId });
          }
        }
      }
      if (departmentChoicesPersisted || (!chatbotFlowResult.handled && !departmentChoices.length && !operationalChoices.length)) return;
      departmentChoicesPersisted = true;
      for (const choice of operationalChoices) {
        try {
          const persistedChoice = await persistFirstOperationalChoice({ eventDelegate: prisma.event, clientId: tenantClientId, conversationId: directConversationForInbound?.id ?? null, waId: normalizedFrom, waIdCanonical: canonicalizeBrazilWaId(normalizedFrom), messageId: message.messageId, inboundRequestId: meta?.requestId ?? `meta-inbound:${message.messageId}`, cycle: activeCycleResult.cycle, choice });
          logger.info({ event: persistedChoice.created ? "chatbot.operational_choice.persisted" : "chatbot.operational_choice.preserved", eventId: persistedChoice.id, clientId: tenantClientId, clientKey: tenantClientKey, conversationId: directConversationForInbound?.id ?? null, requestId: meta?.requestId });
        } catch (error) {
          logger.error({ event: "chatbot.operational_choice.persistence_failed", message: (error as Error).message, clientId: tenantClientId, clientKey: tenantClientKey, conversationId: directConversationForInbound?.id ?? null, cycleId: activeCycleResult.cycle.cycleId, requestId: meta?.requestId });
        }
      }
      for (const choice of departmentChoices) {
        try {
          const persistedChoice = await persistAcceptedDepartmentChoice({
            eventDelegate: prisma.event,
            clientId: tenantClientId,
            conversationId: directConversationForInbound?.id ?? null,
            waId: normalizedFrom,
            waIdCanonical: canonicalizeBrazilWaId(normalizedFrom),
            messageId: message.messageId,
            inboundRequestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
            cycle: activeCycleResult.cycle,
            choice,
          });
          logger.info({ event: persistedChoice.created ? "chatbot.department_choice.persisted" : "chatbot.department_choice.deduped", eventId: persistedChoice.id, clientId: tenantClientId, clientKey: tenantClientKey, conversationId: directConversationForInbound?.id ?? null, requestId: meta?.requestId });
        } catch (error) {
          logger.error({ event: "chatbot.department_choice.persistence_failed", message: (error as Error).message, clientId: tenantClientId, clientKey: tenantClientKey, conversationId: directConversationForInbound?.id ?? null, cycleId: activeCycleResult.cycle.cycleId, requestId: meta?.requestId });
        }
      }
    };

    if (!handoffResult.handled) {
      const previousHandoffStatus = updatedConversation.handoff.status;
      const chatbotFlow = await loadChatbotFlowForConversation(updatedConversation, message.text);
      if (chatbotFlow) {
        const validatedDefinition = validateChatbotFlowDefinition(chatbotFlow.definition);
        if (!validatedDefinition.ok) {
          updatedConversation = clearChatbotRuntime(updatedConversation);
          logger.error({
            event: "chatbot.definition.invalid",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            flowId: chatbotFlow.id,
            message: validatedDefinition.message,
            requestId: meta?.requestId,
          });
        } else {
          let chatbotStartNodeId: string | undefined;
          let shouldDeferInitialMenuToAssistant = false;
          const intentClassifierEnabled =
            env.FLOW_INTENT_CLASSIFIER_ENABLED &&
            automationFlags.disableIntentClassifier !== true;
          if (
            !updatedConversation.chatbotActive &&
            !updatedConversation.chatbotNodeId &&
            message.text &&
            env.AI_ASSISTANT_ENABLED &&
            env.WHATSAPP_AI_ENABLED &&
            appliedTenantConfig?.aiAssistantEnabled === true &&
            !isAiFallbackDisabledForTenant() &&
            !env.WHATSAPP_SANDBOX &&
            (supervisedAiHandoffEnabled || updatedConversation.intent !== "handoff") &&
            updatedConversation.mode !== "HUMAN" &&
            updatedConversation.handoff.status === "none" &&
            isWindowOpen(updatedConversation, Date.now())
          ) {
            const preClassifierRisk = classifyRisk(message.text, {
              tenantName: appliedTenantConfig.name,
              aiBusinessContext: appliedTenantConfig.aiBusinessContext,
              defaultLanguage: appliedTenantConfig.defaultLanguage,
              flowContext: updatedConversation.answers?.flowContext,
              flowTags: updatedConversation.answers?.flowTags,
            });
            const preClassifierEducationalIntent = classifyEducationalIntent(message.text, {
              allowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
              blockedTerms: appliedTenantConfig.aiAssistantBlockedTerms,
            });
            const preClassifierHandoffRequest = supervisedAiHandoffEnabled
              ? classifyAssistantFallback(message.text, {
                  handoffKeywords: appliedTenantConfig.aiAssistantHandoffKeywords,
                })?.intent === "handoff_prompt"
              : false;
            const preClassifierContextualFallback = classifyContextualFallback(message.text, {
              aiAssistantAllowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
              aiAssistantSecondaryTopics: appliedTenantConfig.aiAssistantSecondaryTopics,
            });
            const preClassifierContextualFallbackAllowed =
              preClassifierContextualFallback.type === "greeting" ||
              preClassifierContextualFallback.type === "negative" ||
              preClassifierContextualFallback.type === "help" ||
              preClassifierContextualFallback.type === "clarification" ||
              preClassifierContextualFallback.type === "near_domain";
            if (
              preClassifierRisk ||
              preClassifierEducationalIntent.allowed ||
              preClassifierHandoffRequest ||
              preClassifierContextualFallbackAllowed
            ) {
              shouldDeferInitialMenuToAssistant = true;
              logger.info({
                event: "chatbot.initial_menu.deferred_to_ai",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                flowId: chatbotFlow.id,
                waId: maskNumber(normalizedFrom),
                reason: preClassifierRisk
                  ? "guardrail_before_initial_menu"
                  : preClassifierHandoffRequest
                    ? "handoff_request_before_initial_menu"
                    : preClassifierEducationalIntent.allowed
                      ? "educational_question_before_initial_menu"
                      : "contextual_fallback_before_initial_menu",
                risk: preClassifierRisk,
                educationalReason: preClassifierEducationalIntent.reason ?? null,
                educationalTopic: preClassifierEducationalIntent.topic ?? null,
                contextualFallbackType: preClassifierContextualFallback.type,
                contextualFallbackReason: preClassifierContextualFallback.reason,
                stage: "before_intent_classifier",
                requestId: meta?.requestId,
              });
            }
          }
          if (intentClassifierEnabled && !shouldDeferInitialMenuToAssistant) {
            if (updatedConversation.mode === "HUMAN") {
              logger.info({
                event: "flow.intent_classifier.skipped_human_mode",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                waId: maskNumber(normalizedFrom),
                requestId: meta?.requestId,
              });
            } else if (updatedConversation.chatbotActive || updatedConversation.chatbotNodeId) {
              const initialAwaitingNodeId = getInitialChatbotAwaitingNodeId(validatedDefinition.definition);
              const isAtInitialAwaitingNode =
                updatedConversation.chatbotActive === true &&
                updatedConversation.chatbotNodeId === initialAwaitingNodeId;
              const isMenuChoice = typeof message.text === "string" && /^\s*\d+\s*$/.test(message.text);
              if (isAtInitialAwaitingNode && !isMenuChoice) {
                logger.info({
                  event: "flow.intent_classifier.checked",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlow.id,
                  waId: maskNumber(normalizedFrom),
                  reason: "initial_menu_free_text",
                  nodeId: updatedConversation.chatbotNodeId,
                  requestId: meta?.requestId,
                });
                const classification = classifyFreeTextFlowIntent(message.text);
                if (!classification) {
                  logger.info({
                    event: "flow.intent_classifier.no_match",
                    clientId: tenantClientId,
                    clientKey: tenantClientKey,
                    flowId: chatbotFlow.id,
                    waId: maskNumber(normalizedFrom),
                    reason: "no_keyword_match",
                    requestId: meta?.requestId,
                  });
                } else if (!validatedDefinition.definition.nodes[classification.targetNode]) {
                  logger.info({
                    event: "flow.intent_classifier.no_match",
                    clientId: tenantClientId,
                    clientKey: tenantClientKey,
                    flowId: chatbotFlow.id,
                    waId: maskNumber(normalizedFrom),
                    intent: classification.intent,
                    targetNode: classification.targetNode,
                    reason: "target_node_missing",
                    requestId: meta?.requestId,
                  });
                } else {
                  const context = applyFlowIntentClassificationToContext({
                    currentContext: updatedConversation.answers?.flowContext,
                    currentTags: updatedConversation.answers?.flowTags,
                    classification,
                  });
                  updatedConversation = {
                    ...updatedConversation,
                    answers: {
                      ...(updatedConversation.answers ?? {}),
                      flowContext: context.flowContext,
                      flowTags: context.flowTags,
                    },
                  };
                  chatbotStartNodeId = classification.targetNode;
                  logger.info({
                    event: "flow.intent_classifier.matched",
                    clientId: tenantClientId,
                    clientKey: tenantClientKey,
                    flowId: chatbotFlow.id,
                    waId: maskNumber(normalizedFrom),
                    intent: classification.intent,
                    matchedTerms: classification.matchedTerms,
                    targetNode: classification.targetNode,
                    confidence: classification.confidence,
                    score: classification.score,
                    requestId: meta?.requestId,
                  });
                  if (classification.conflictedIntents.length > 0) {
                    logger.info({
                      event: "flow.intent_classifier.conflict_resolved",
                      clientId: tenantClientId,
                      clientKey: tenantClientKey,
                      flowId: chatbotFlow.id,
                      waId: maskNumber(normalizedFrom),
                      intent: classification.intent,
                      conflictedIntents: classification.conflictedIntents,
                      targetNode: classification.targetNode,
                      reason: "priority_order",
                      requestId: meta?.requestId,
                    });
                  }
                  logger.info({
                    event: "flow.intent_classifier.routed",
                    clientId: tenantClientId,
                    clientKey: tenantClientKey,
                    flowId: chatbotFlow.id,
                    waId: maskNumber(normalizedFrom),
                    intent: classification.intent,
                    targetNode: classification.targetNode,
                    requestId: meta?.requestId,
                  });
                }
              } else {
              logger.info({
                event: "flow.intent_classifier.skipped_active_flow",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                waId: maskNumber(normalizedFrom),
                active: updatedConversation.chatbotActive ?? false,
                nodeId: updatedConversation.chatbotNodeId ?? null,
                reason: isMenuChoice ? "menu_choice" : "active_flow",
                requestId: meta?.requestId,
              });
              }
            } else {
              logger.info({
                event: "flow.intent_classifier.checked",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                flowId: chatbotFlow.id,
                waId: maskNumber(normalizedFrom),
                requestId: meta?.requestId,
              });
              const classification = classifyFreeTextFlowIntent(message.text);
              if (!classification) {
                logger.info({
                  event: "flow.intent_classifier.no_match",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlow.id,
                  waId: maskNumber(normalizedFrom),
                  reason: "no_keyword_match",
                  requestId: meta?.requestId,
                });
              } else if (!validatedDefinition.definition.nodes[classification.targetNode]) {
                logger.info({
                  event: "flow.intent_classifier.no_match",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlow.id,
                  waId: maskNumber(normalizedFrom),
                  intent: classification.intent,
                  targetNode: classification.targetNode,
                  reason: "target_node_missing",
                  requestId: meta?.requestId,
                });
              } else {
                const context = applyFlowIntentClassificationToContext({
                  currentContext: updatedConversation.answers?.flowContext,
                  currentTags: updatedConversation.answers?.flowTags,
                  classification,
                });
                updatedConversation = {
                  ...updatedConversation,
                  answers: {
                    ...(updatedConversation.answers ?? {}),
                    flowContext: context.flowContext,
                    flowTags: context.flowTags,
                  },
                };
                chatbotStartNodeId = classification.targetNode;
                logger.info({
                  event: "flow.intent_classifier.matched",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlow.id,
                  waId: maskNumber(normalizedFrom),
                  intent: classification.intent,
                  matchedTerms: classification.matchedTerms,
                  targetNode: classification.targetNode,
                  confidence: classification.confidence,
                  score: classification.score,
                  requestId: meta?.requestId,
                });
                if (classification.conflictedIntents.length > 0) {
                  logger.info({
                    event: "flow.intent_classifier.conflict_resolved",
                    clientId: tenantClientId,
                    clientKey: tenantClientKey,
                    flowId: chatbotFlow.id,
                    waId: maskNumber(normalizedFrom),
                    intent: classification.intent,
                    conflictedIntents: classification.conflictedIntents,
                    targetNode: classification.targetNode,
                    reason: "priority_order",
                    requestId: meta?.requestId,
                  });
                }
                logger.info({
                  event: "flow.intent_classifier.routed",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlow.id,
                  waId: maskNumber(normalizedFrom),
                  intent: classification.intent,
                  targetNode: classification.targetNode,
                  requestId: meta?.requestId,
                });
              }
            }
          }
          if (!shouldDeferInitialMenuToAssistant) {
            const chatbotProgressBeforeReply = updatedConversation;
            const chatbotResult = await executeChatbotFlowWithConsent({
              prisma,
              clientId: tenantClientId,
              waId: normalizedFrom,
              sourceChannel: "whatsapp",
              sourceProvider: "meta",
              source: "chatbot",
              requestId: meta?.requestId ?? `chatbot:${tenantClientId}:${message.messageId}`,
              flowId: chatbotFlow.id,
              definition: validatedDefinition.definition,
              state: updatedConversation,
              inboundText: message.text,
              nowIso: message.timestamp,
              startNodeId: chatbotStartNodeId,
            });
            if (chatbotResult.replyText?.trim()) {
              chatbotReplyProgressCheckpoint = chatbotProgressBeforeReply;
            }
            updatedConversation = chatbotResult.state;
            chatbotFlowResult = {
              handled: chatbotResult.handled,
              state: chatbotResult.state,
              replyText: chatbotResult.replyText,
              flowId: chatbotFlow.id,
              pendingHandoff: tenantAutomaticHandoffEnabled
                ? chatbotResult.pendingHandoff
                : undefined,
              managementInteraction: chatbotResult.managementInteraction,
              events: chatbotResult.events,
            };
            if (chatbotResult.pendingHandoff && !tenantAutomaticHandoffEnabled) {
              updatedConversation = chatbotProgressBeforeReply;
              chatbotFlowResult = {
                handled: true,
                state: updatedConversation,
                replyText: undefined,
                flowId: chatbotFlow.id,
                pendingHandoff: undefined,
                managementInteraction: chatbotResult.managementInteraction,
                events: [],
              };
              logger.info({
                event: "handoff.automatic.skipped",
                reason: "tenant_handoff_disabled",
                source: "chatbot_flow",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                flowId: chatbotFlow.id,
                waId: maskNumber(normalizedFrom),
                messageId: message.messageId,
                requestId: meta?.requestId,
              });
            }
            for (const event of chatbotResult.events ?? []) {
              logger.info({
                ...event,
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                requestId: meta?.requestId,
              });
            }
            if (
              !chatbotResult.pendingHandoff &&
              previousHandoffStatus !== chatbotResult.state.handoff.status &&
              (chatbotResult.state.handoff.status === "pending" ||
                chatbotResult.state.handoff.status === "active")
            ) {
              updatedConversation = await ensurePendingHandoffRouting(chatbotResult.state);
              chatbotFlowResult.state = updatedConversation;
            }
            logger.info({
              event: "chatbot.executor.checked",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlow.id,
              handled: chatbotResult.handled,
              active: updatedConversation.chatbotActive ?? false,
              nodeId: updatedConversation.chatbotNodeId ?? null,
              requestId: meta?.requestId,
            });
          }
        }
      } else if (updatedConversation.chatbotActive && extractChatbotFlowId(updatedConversation.flow)) {
        const previousFlowId = extractChatbotFlowId(updatedConversation.flow);
        updatedConversation = clearChatbotRuntime(updatedConversation);
        chatbotFlowResult = {
          handled: true,
          state: updatedConversation,
          replyText: undefined,
          flowId: previousFlowId,
          pendingHandoff: undefined,
          managementInteraction: undefined,
        };
        logger.info({
          event: "flow.runtime_coherence.cleared",
          reason: "flow_not_executable",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          flowId: previousFlowId,
          provider: "meta",
          requestId: meta?.requestId,
        });
      }
    }

    const flowResult = chatbotFlowResult.handled
      ? {
          state: updatedConversation,
          handled: true as const,
          replyText: chatbotFlowResult.replyText,
          flowKey: "chatbot" as const,
        }
      : handoffResult.handled
        ? { state: updatedConversation, handled: false as const, replyText: undefined }
        : automationFlags.disableLegacyFlows || !hasResolvedTenantConfig || !tenantReactiveAutomationEnabled
          ? { state: updatedConversation, handled: false as const, replyText: undefined }
        : await runFlowExecutor({
            tenantId: appliedTenantConfig?.id ?? "default",
            clientKey: tenantClientKey,
            requestId: meta?.requestId,
            meta: {
              route: meta?.route,
              method: meta?.method,
            },
            message,
            conversation: updatedConversation,
          });
    logger.info({
      event: "flow.executor.checked",
      tenantId: appliedTenantConfig?.id ?? "default",
      clientKey: tenantClientKey,
      flowKey: flowResult.flowKey ?? null,
      handled: flowResult.handled,
      requestId: meta?.requestId,
    });
    if (flowResult.handled && flowResult.flowKey === "quote_site") {
      logger.info({
        event: "flow.quote_site.handled",
        tenantId: appliedTenantConfig?.id ?? "default",
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
      });
    }
    if (flowResult.handled && flowResult.flowKey === "chatbot") {
      logger.info({
        event: "chatbot.flow.handled",
        tenantId: appliedTenantConfig?.id ?? "default",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        flowId: chatbotFlowResult.flowId,
        chatbotNodeId: updatedConversation.chatbotNodeId ?? null,
        chatbotActive: updatedConversation.chatbotActive ?? false,
        requestId: meta?.requestId,
      });
    }
    const rollbackChatbotReplyProgressIfNeeded = async (reason: string, state: ConversationState) => {
      if (
        flowResult.flowKey !== "chatbot" ||
        !chatbotReplyProgressCheckpoint ||
        !tenantClientId ||
        !state.runtimeWriteToken
      ) {
        return;
      }
      await getWebhookControllerTestHooks()?.beforeChatbotReplyProgressRollback?.({
        clientId: tenantClientId,
        waId: normalizedFrom,
        messageId: message.messageId,
        reason,
      });
      const restored = await updateRuntimeIfUnchanged({
        prisma,
        clientId: tenantClientId,
        waId: normalizedFrom,
        expected: state.runtimeWriteToken,
        data: {
          flow: chatbotReplyProgressCheckpoint.flow ?? null,
          flowStep: chatbotReplyProgressCheckpoint.flowStep ?? null,
          chatbotNodeId: chatbotReplyProgressCheckpoint.chatbotNodeId ?? null,
          chatbotActive: chatbotReplyProgressCheckpoint.chatbotActive === true,
        },
      });
      logger.info({
        event: restored ? "chatbot.reply_progress.rollback" : "chatbot.reply_progress.rollback_skipped",
        messageId: message.messageId,
        replyType: "text",
        reason,
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        waId: maskNumber(normalizedFrom),
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      await getWebhookControllerTestHooks()?.afterChatbotReplyProgressRollback?.({
        clientId: tenantClientId,
        waId: normalizedFrom,
        messageId: message.messageId,
        reason,
        restored: Boolean(restored),
      });
    };

    if (flowResult.handled) {
      updatedConversation = flowResult.state ?? updatedConversation;
    }
    const chatbotStateIntendedForCommit = updatedConversation;
    updatedConversation = await upsertConversationSafe(updatedConversation);
    const departmentChoiceRuntimeCommitted =
      chatbotStateIntendedForCommit.chatbotNodeId === updatedConversation.chatbotNodeId &&
      chatbotStateIntendedForCommit.chatbotActive === updatedConversation.chatbotActive &&
      chatbotStateIntendedForCommit.flow === updatedConversation.flow;
    if (
      departmentChoiceRuntimeCommitted &&
      !chatbotFlowResult.pendingHandoff &&
      !chatbotFlowResult.replyText?.trim()
    ) {
      await persistCommittedDepartmentChoices();
    }
    logConversationWindow(updatedConversation, meta);
    logConversationIntent(updatedConversation, meta);
    await persistEventSafe(
      "conversation.window",
      {
        waId: updatedConversation.waId,
        isOpen: updatedConversation.window.isOpen,
        expiresAt: updatedConversation.window.expiresAt,
      },
      updatedConversation.waId,
      message.messageId
    );
    await persistEventSafe(
      "conversation.intent",
      { waId: updatedConversation.waId, intent: updatedConversation.intent ?? "unknown" },
      updatedConversation.waId,
      message.messageId
    );
    await persistConversationSafe({
      waId: updatedConversation.waId,
      windowIsOpen: updatedConversation.window.isOpen,
      windowExpiresAt: updatedConversation.window.expiresAt,
      lastInboundAt: updatedConversation.lastInboundAt ?? null,
      lastOutboundAt: updatedConversation.lastOutboundAt ?? null,
      departmentId: updatedConversation.departmentId ?? null,
    });
    if (
      departmentChoiceRuntimeCommitted &&
      !chatbotFlowResult.pendingHandoff &&
      !chatbotFlowResult.replyText?.trim()
    ) {
      await persistCommittedDepartmentChoices();
    }

    await saveIncomingMessageSafe(
      toStoredIncomingMessage(message, status, allowlistHit)
    );

    logger.info({
      event: "webhook.message",
      messageId: message.messageId,
      from: maskNumber(message.from),
      type: message.type,
      status,
      allowlistHit,
      route: meta?.route,
      method: meta?.method,
      requestId: meta?.requestId,
    });
    await persistEventSafe(
      "webhook.message",
      { messageId: message.messageId, from: message.from, type: message.type, status, allowlistHit },
      message.from,
      message.messageId
    );
    await persistInboundSafe({
      waId: message.from,
      messageId: message.messageId,
      type: mapMessageType(message.type),
      bodyText: message.text,
      allowlistHit,
      occurredAt: parseWebhookTimestampToDate(message.timestamp),
      rawPayload: chatbotFlowResult.managementInteraction?.inboundKind
        ? withInboxMessageVisibility({
            ...message.raw,
            text: message.text,
            timestamp: message.timestamp,
          }, "management_only", chatbotFlowResult.managementInteraction.inboundKind)
        : {
            ...message.raw,
            text: message.text,
            timestamp: message.timestamp,
          },
    });
    await notifyHandoffLeadArrivalOnRuntimeTransition({
      previousState: currentConversation,
      nextState: updatedConversation,
      messageId: message.messageId,
      receivedMedia: isWhatsAppInboundMediaMessage(message.type),
      reason: "runtime_handoff_transition",
    });
    updatedConversation = await sendRuntimeHandoffMediaNotice({
      previousState: currentConversation,
      nextState: updatedConversation,
      messageId: message.messageId,
      toE164: inboundProviderWaId,
      allowlistHit,
      receivedMedia: isWhatsAppInboundMediaMessage(message.type),
      replyAlreadyPlanned: Boolean(chatbotFlowResult.pendingHandoff && chatbotFlowResult.replyText?.trim()),
      guard: inboundGuard,
    });

    if (!allowlistHit) {
      continue;
    }

    if (!hasResolvedTenantConfig) {
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "tenant_db_config_incomplete",
        readinessReasons: tenantConfigReadinessReasons,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    if (!isTenantReactiveOutboundReady()) {
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: tenantReactiveOutboundBlockReason() ?? "tenant_reactive_outbound_not_ready",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    const chatbotHandoffDecision = chatbotFlowResult.pendingHandoff && tenantClientId
      ? await resolveDepartmentAwareHandoff(getPrisma(), {
          clientId: tenantClientId,
          pendingHandoff: chatbotFlowResult.pendingHandoff,
          currentDepartmentId: chatbotFlowResult.state.departmentId ?? updatedConversation.departmentId ?? null,
          currentQueueId: chatbotFlowResult.state.queueId ?? updatedConversation.queueId ?? null,
          at: parseWebhookTimestampToDate(message.timestamp),
        })
      : null;

    if (chatbotFlowResult.pendingHandoff && chatbotHandoffDecision?.kind === "closed") {
      logger.info({
        event: "flow.handoff.department.closed",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        flowId: chatbotFlowResult.flowId,
        departmentId: chatbotHandoffDecision.departmentId,
        queueId: chatbotHandoffDecision.queueId,
        waId: maskNumber(normalizedFrom),
        requestId: meta?.requestId,
      });
      if (chatbotHandoffDecision.closedText.trim() && env.outboundEnabled) {
        try {
          const feedbackResult = await sendPassiveOutboundText({
            runtimeWriteToken: updatedConversation.runtimeWriteToken,
            toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || inboundProviderWaId : inboundProviderWaId,
            waId: normalizedFrom,
            intent: updatedConversation.intent,
            messageId: `flow.handoff.closed.${message.messageId}`,
            replyText: chatbotHandoffDecision.closedText,
            guard: inboundGuard,
          });
          if (feedbackResult.ok) {
            await storage.updateMessage(message.messageId, {
              status: "replied",
              repliedAt: new Date().toISOString(),
              replyType: "text",
            });
          }
        } catch (error) {
          logger.error({
            event: "flow.handoff.department.closed_reply.failed",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            flowId: chatbotFlowResult.flowId,
            waId: maskNumber(normalizedFrom),
            error: (error as Error).message,
            requestId: meta?.requestId,
          });
        }
      }
      continue;
    }

    if (chatbotFlowResult.pendingHandoff && chatbotHandoffDecision?.kind === "blocked") {
      logger.warn({
        event: "flow.handoff.routing.blocked",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        flowId: chatbotFlowResult.flowId,
        reason: chatbotHandoffDecision.reason,
        departmentId: chatbotHandoffDecision.departmentId,
        queueId: chatbotHandoffDecision.queueId,
        waId: maskNumber(normalizedFrom),
        requestId: meta?.requestId,
      });
      continue;
    }

    if (chatbotFlowResult.pendingHandoff) {
      logger.info({
        event: "flow.handoff.triggered",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        flowId: chatbotFlowResult.flowId,
        waId: maskNumber(normalizedFrom),
        hasFeedbackText: Boolean(chatbotFlowResult.replyText?.trim()),
        requestId: meta?.requestId,
      });
      if (chatbotFlowResult.replyText?.trim() && env.outboundEnabled) {
        logger.info({
          event: "flow.handoff.feedback.sending",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          flowId: chatbotFlowResult.flowId,
          waId: maskNumber(normalizedFrom),
          messageId: message.messageId,
          requestId: meta?.requestId,
        });
        try {
          const feedbackResult = await sendPassiveOutboundText({
            runtimeWriteToken: updatedConversation.runtimeWriteToken,
            toE164: env.WHATSAPP_SANDBOX ? env.WHATSAPP_SANDBOX_TO || inboundProviderWaId : inboundProviderWaId,
            waId: normalizedFrom,
            intent: updatedConversation.intent,
            messageId: `flow.handoff.feedback.${message.messageId}`,
            replyText: chatbotFlowResult.replyText,
            guard: inboundGuard,
          });
          if (feedbackResult.ok) {
            await storage.updateMessage(message.messageId, {
              status: "replied",
              repliedAt: new Date().toISOString(),
              replyType: "text",
            });
            logger.info({
              event: "flow.handoff.feedback.sent",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              messageId: message.messageId,
              metaMessageId: feedbackResult.messageId,
              requestId: meta?.requestId,
            });
          } else {
            logger.error({
              event: "flow.handoff.feedback.failed",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              messageId: message.messageId,
              status: feedbackResult.status,
              errorBody: feedbackResult.errorBody,
              requestId: meta?.requestId,
            });
          }
        } catch (error) {
          logger.error({
            event: "flow.handoff.feedback.failed",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            flowId: chatbotFlowResult.flowId,
            waId: maskNumber(normalizedFrom),
            messageId: message.messageId,
            error: (error as Error).message,
            requestId: meta?.requestId,
          });
        }
      } else if (chatbotFlowResult.replyText?.trim()) {
        logger.error({
          event: "flow.handoff.feedback.failed",
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          flowId: chatbotFlowResult.flowId,
          waId: maskNumber(normalizedFrom),
          messageId: message.messageId,
          errorBody: "outbound_disabled",
          requestId: meta?.requestId,
        });
      }

      const handoffSummary = chatbotFlowResult.pendingHandoff.summary?.trim();
      if (handoffSummary && tenantClientId) {
        const summaryRequestId = [
          "flow-handoff-summary",
          chatbotFlowResult.flowId ?? "unknown",
          chatbotFlowResult.pendingHandoff.nodeId,
          normalizedFrom,
          message.messageId,
        ].join(":");
        try {
          const prisma = getPrisma();
          const event = await prisma.event.create({
            data: {
              clientId: tenantClientId,
              waId: updatedConversation.waId,
              waIdCanonical: canonicalizeBrazilWaId(updatedConversation.waId),
              messageId: message.messageId,
              requestId: summaryRequestId,
              eventName: "flow.handoff.summary.created",
              payloadJson: {
                action: "flow_handoff_summary_created",
                clientId: tenantClientId,
                clientKey: tenantClientKey,
                flowId: chatbotFlowResult.flowId,
                nodeId: chatbotFlowResult.pendingHandoff.nodeId,
                conversationKey: updatedConversation.conversationKey ?? null,
                tags: chatbotFlowResult.pendingHandoff.tags,
                summary: handoffSummary,
                timestamp: new Date().toISOString(),
              },
            },
          });
          const lead = await ensureLeadForConversation({
            tenantId: tenantClientId,
            waId: updatedConversation.waId,
            phoneNumberId: phoneNumberId ?? undefined,
          });
          await prisma.leadNote.create({
            data: {
              tenantId: tenantClientId,
              leadId: lead.id,
              body: `[Resumo automático]\n${handoffSummary}`,
            },
          });
          logger.info({
            event: "flow.handoff.summary.created",
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            flowId: chatbotFlowResult.flowId,
            eventId: event.id,
            leadId: lead.id,
            waId: maskNumber(normalizedFrom),
            requestId: meta?.requestId,
          });
        } catch (error) {
          if (
            error instanceof Prisma.PrismaClientKnownRequestError &&
            error.code === "P2002"
          ) {
            logger.info({
              event: "flow.handoff.summary.deduped",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              requestId: meta?.requestId,
            });
          } else {
            logger.error({
              event: "flow.handoff.summary.failed",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              error: (error as Error).message,
              requestId: meta?.requestId,
            });
          }
        }
      }

      const suggestedReply = chatbotFlowResult.pendingHandoff.suggestedReply?.trim();
      if (suggestedReply && tenantClientId) {
        const suggestedReplyRequestId = [
          "flow-handoff-suggested-reply",
          chatbotFlowResult.flowId ?? "unknown",
          chatbotFlowResult.pendingHandoff.nodeId,
          normalizedFrom,
          message.messageId,
        ].join(":");
        try {
          const prisma = getPrisma();
          const existingSuggestedReplyEvent = await prisma.event.findUnique({
            where: {
              clientId_eventName_requestId: {
                clientId: tenantClientId,
                eventName: "flow.handoff.suggested_reply.created",
                requestId: suggestedReplyRequestId,
              },
            },
            select: { id: true },
          });
          if (existingSuggestedReplyEvent) {
            logger.info({
              event: "flow.handoff.suggested_reply.deduped",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              eventId: existingSuggestedReplyEvent.id,
              waId: maskNumber(normalizedFrom),
              requestId: meta?.requestId,
            });
          } else {
            const event = await prisma.event.create({
              data: {
                clientId: tenantClientId,
                waId: updatedConversation.waId,
                waIdCanonical: canonicalizeBrazilWaId(updatedConversation.waId),
                messageId: message.messageId,
                requestId: suggestedReplyRequestId,
                eventName: "flow.handoff.suggested_reply.created",
                payloadJson: {
                  action: "flow_handoff_suggested_reply_created",
                  clientId: tenantClientId,
                  clientKey: tenantClientKey,
                  flowId: chatbotFlowResult.flowId,
                  nodeId: chatbotFlowResult.pendingHandoff.nodeId,
                  conversationKey: updatedConversation.conversationKey ?? null,
                  tags: chatbotFlowResult.pendingHandoff.tags,
                  timestamp: new Date().toISOString(),
                },
              },
            });
            logger.info({
              event: "flow.handoff.suggested_reply.created",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              eventId: event.id,
              waId: maskNumber(normalizedFrom),
              requestId: meta?.requestId,
            });
          }
        } catch (error) {
          if (
            error instanceof Prisma.PrismaClientKnownRequestError &&
            error.code === "P2002"
          ) {
            logger.info({
              event: "flow.handoff.suggested_reply.deduped",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              requestId: meta?.requestId,
            });
          } else {
            logger.error({
              event: "flow.handoff.suggested_reply.failed",
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              flowId: chatbotFlowResult.flowId,
              waId: maskNumber(normalizedFrom),
              error: (error as Error).message,
              requestId: meta?.requestId,
            });
          }
        }
      }

      const activatedHandoff = activateHumanHandoff(
        clearChatbotRuntime(chatbotFlowResult.state),
        message.timestamp,
        chatbotFlowResult.pendingHandoff.feedbackText
      );
      updatedConversation = await ensurePendingHandoffRouting({
        ...activatedHandoff.state,
        mode: "HUMAN" as const,
        assignedUserId: null,
        assignedTo: null,
        assignedAt: null,
        status: "WAITING",
        closedAt: null,
        departmentId: chatbotHandoffDecision?.departmentId ?? activatedHandoff.state.departmentId ?? null,
        queueId: chatbotHandoffDecision?.queueId ?? activatedHandoff.state.queueId ?? null,
      });
      updatedConversation = await upsertConversationSafe(updatedConversation);
      if (departmentChoiceRuntimeCommitted) {
        await persistCommittedDepartmentChoices();
      }
      await persistConversationSafe({
        waId: updatedConversation.waId,
        windowIsOpen: updatedConversation.window.isOpen,
        windowExpiresAt: updatedConversation.window.expiresAt,
        lastInboundAt: updatedConversation.lastInboundAt ?? null,
        lastOutboundAt: updatedConversation.lastOutboundAt ?? null,
        departmentId: updatedConversation.departmentId ?? null,
      });
      logger.info({
        event: "flow.handoff.mode_human.enabled",
        clientId: tenantClientId,
        clientKey: tenantClientKey,
        flowId: chatbotFlowResult.flowId,
        waId: maskNumber(normalizedFrom),
        handoffStatus: updatedConversation.handoff.status,
        mode: updatedConversation.mode,
        requestId: meta?.requestId,
      });
      if (tenantClientId) {
        publishRealtimeEvent({
          type: "conversation.handoff.updated",
          clientId: tenantClientId,
          waId: message.from,
          waIdCanonical: canonicalizeBrazilWaId(message.from),
          mode: "HUMAN",
          handoffStatus:
            updatedConversation.handoff.status === "pending" ||
            updatedConversation.handoff.status === "active"
              ? updatedConversation.handoff.status
              : "active",
          assignedUserId: updatedConversation.assignedUserId ?? null,
          departmentId: updatedConversation.departmentId ?? null,
          updatedAt: parseWebhookTimestampToDate(message.timestamp).toISOString(),
        });
      }
      await notifyHandoffLeadArrival({
        state: updatedConversation,
        source: "flow",
        messageId: message.messageId,
        reason: chatbotFlowResult.pendingHandoff.nodeId,
        crmSummary: handoffSummary,
      });
      continue;
    }

    if (!shouldAutoReply(updatedConversation)) {
      const skipReason =
        updatedConversation.mode === "HUMAN" ? "human_mode" : "handoff_active";
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: skipReason,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    if (!env.outboundEnabled) {
      logger.warn({
        event: "reply.disabled",
        reason: "missing_credentials",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    const now = Date.now();
    const leadWindowMs = 24 * 60 * 60 * 1000;
    let flowReplyText = flowResult.replyText;
    let leadReplyText: string | undefined;
    let leadHandled = false;
    let leadUpdated = false;
    let demoReplyText: string | undefined;
    let demoHandled = false;
    let demoUpdated = false;
    let skipDemoReplies = false;
    let hasDemoSignal = false;

    if (message.text && !automationFlags.disableLegacyFlows && hasResolvedTenantConfig && tenantReactiveAutomationEnabled) {
      const midDemoFlowResult = await runMidDemoFlowExecutor({
        tenantId: appliedTenantConfig?.id ?? "default",
        clientKey: tenantClientKey,
        requestId: meta?.requestId,
        meta: {
          route: meta?.route,
          method: meta?.method,
        },
        message,
        conversation: updatedConversation,
        nowMs: now,
        demoHandled,
      });
      hasDemoSignal = midDemoFlowResult.hasDemoSignal ?? false;

      if (midDemoFlowResult.handled) {
        updatedConversation = midDemoFlowResult.state ?? updatedConversation;
        demoHandled = true;
        demoReplyText = midDemoFlowResult.replyText;
        if (midDemoFlowResult.demoAction === "requested") {
          flowReplyText = undefined;
          if (midDemoFlowResult.demoStateUpdated) {
            demoUpdated = true;
            await persistEventSafe(
              "lead.demo_requested",
              {
                intent: updatedConversation.intent ?? "unknown",
                scheduleExtract: midDemoFlowResult.scheduleExtract,
              },
              updatedConversation.waId,
              message.messageId
            );
            logger.info({
              event: "lead.demo_requested",
              waId: maskNumber(normalizedFrom),
              intent: updatedConversation.intent ?? "unknown",
              scheduleExtract: midDemoFlowResult.scheduleExtract,
              clientId: tenantClientId,
              clientKey: tenantClientKey,
              route: meta?.route,
              method: meta?.method,
              requestId: meta?.requestId,
            });
          }
        }
        if (midDemoFlowResult.demoAction === "scheduled") {
          const nowIso = new Date(now).toISOString();
          demoUpdated = true;
          await persistEventSafe(
            "lead.demo_scheduled",
            {
              intent: updatedConversation.intent ?? "unknown",
              scheduleExtract: midDemoFlowResult.scheduleExtract,
            },
            updatedConversation.waId,
            message.messageId
          );
          logger.info({
            event: "lead.demo_scheduled",
            waId: maskNumber(normalizedFrom),
            intent: updatedConversation.intent ?? "unknown",
            scheduleExtract: midDemoFlowResult.scheduleExtract,
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
          updatedConversation = await upsertConversationSafe(updatedConversation);
          if (demoReplyText) {
            await sendPassiveOutboundText({
              runtimeWriteToken: updatedConversation.runtimeWriteToken,
              toE164: inboundProviderWaId,
              waId: normalizedFrom,
              intent: updatedConversation.intent,
              messageId: message.messageId,
              replyText: demoReplyText,
              guard: inboundGuard,
            });
          }
          continue;
        }
        if (midDemoFlowResult.demoAction === "quick_reply") {
          flowReplyText = undefined;
        }
        if (midDemoFlowResult.demoAction === "scheduled_skip") {
          skipDemoReplies = true;
          flowReplyText = undefined;
          logger.info({
            event: "demo.guardrail.scheduled_skip",
            waId: maskNumber(normalizedFrom),
            reason: "looks_like_demo_followup",
            intent: updatedConversation.intent ?? "unknown",
            text: message.text,
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
          updatedConversation = await upsertConversationSafe(updatedConversation);
          continue;
        }
      }
    }

    const parsedLeadForCapture =
      !demoHandled && message.text && updatedConversation.leadRequestedAt
        ? parseLeadFields(message.text)
        : {};
    const postDemoFlowResult = automationFlags.disableLegacyFlows || !hasResolvedTenantConfig || !tenantReactiveAutomationEnabled
      ? { handled: false as const }
      : await runPostDemoFlowExecutor({
          tenantId: appliedTenantConfig?.id ?? "default",
          clientKey: tenantClientKey,
          requestId: meta?.requestId,
          meta: {
            route: meta?.route,
            method: meta?.method,
          },
          message,
          conversation: updatedConversation,
          nowMs: now,
          leadWindowMs,
          demoHandled,
          leadReplyText,
          parsedLead: parsedLeadForCapture,
        });
    if (postDemoFlowResult.handled) {
      updatedConversation = postDemoFlowResult.state ?? updatedConversation;
      leadUpdated = true;
      leadHandled = true;
      leadReplyText = postDemoFlowResult.replyText;

      if (postDemoFlowResult.leadAction === "captured") {
        const parsedLead = postDemoFlowResult.parsedLead;
        if (tenantClientId) {
          await upsertLeadFromCapture({
            tenantId: tenantClientId,
            waId: updatedConversation.waId,
            name: parsedLead?.name,
            city: parsedLead?.city,
            service: parsedLead?.serviceType,
            phoneNumberId: phoneNumberId ?? undefined,
          });
        }
        await persistEventSafe(
          "lead.captured",
          {
            name: parsedLead?.name,
            city: parsedLead?.city,
            serviceType: parsedLead?.serviceType,
            rawText: parsedLead?.rawText,
          },
          updatedConversation.waId,
          message.messageId
        );
      }
      if (postDemoFlowResult.leadAction === "requested") {
        await persistEventSafe(
          "lead.capture.requested",
          { intent: "pricing" },
          updatedConversation.waId,
          message.messageId
        );
      }
    }

    if (leadUpdated || demoUpdated) {
      updatedConversation = await upsertConversationSafe(updatedConversation);
    }

    const decision = decideOutboundPolicy({
      state: updatedConversation,
      now,
      isSandbox: env.WHATSAPP_SANDBOX,
      outOfWindowTemplate: env.WHATSAPP_OUT_OF_WINDOW_TEMPLATE,
      sandboxTemplate: "hello_world",
    });

    if (decision.action === "block") {
      const nowIso = new Date().toISOString();
      const resolvedTemplate = resolveTemplateForIntent(
        updatedConversation.intent,
        tenantClientKey
      );
      const blockedConversation = markTemplateNeeded(updatedConversation, {
        templateSuggested: resolvedTemplate.name,
        atIso: nowIso,
        intent: updatedConversation.intent,
        lastInboundMessageId: message.messageId,
      });
      updatedConversation = await upsertConversationSafe(blockedConversation);
      await rollbackChatbotReplyProgressIfNeeded("window_closed", updatedConversation);
      for (const event of decision.events ?? []) {
        if (event.event === "outbound.blocked.window_closed") {
          logger.warn({
            event: "outbound.blocked.window_closed",
            messageId: message.messageId,
            waId: maskNumber(normalizedFrom),
            intent: updatedConversation.intent ?? "unknown",
            policy: decision.policy,
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
        }
        if (event.event === "outbound.needs_template") {
          logger.warn({
            event: "outbound.needs_template",
            messageId: message.messageId,
            waId: maskNumber(normalizedFrom),
            intent: updatedConversation.intent ?? "unknown",
            suggestedTemplate: resolvedTemplate.name,
            language: resolvedTemplate.language,
            suggestedLanguage: resolvedTemplate.language,
            clientId: tenantClientId,
            clientKey: tenantClientKey,
            route: meta?.route,
            method: meta?.method,
            requestId: meta?.requestId,
          });
        }
      }
      await persistOutboundBlockedSafe({
        waId: normalizedFrom,
        messageId: message.messageId,
        type: MessageType.TEMPLATE,
        templateName: resolvedTemplate.name,
        templateLang: resolvedTemplate.language ?? env.OUTBOUND_TEMPLATE_DEFAULT_LANG,
        reason: "window_closed",
        policy: decision.policy,
      });
      await attemptTemplateFallback({
        waId: normalizedFrom,
        toE164: inboundProviderWaId,
        intent: updatedConversation.intent,
        messageId: message.messageId,
      });
      continue;
    }

    const replyType = decision.replyType ?? "text";

    if (skipDemoReplies && !demoReplyText) {
      continue;
    }

    const allAutomationLayersDisabled =
      isChatbotDisabledForTenant() &&
      automationFlags.disableLegacyFlows === true &&
      isAiFallbackDisabledForTenant();

    if (
      allAutomationLayersDisabled &&
      !demoReplyText &&
      !leadReplyText &&
      !flowReplyText &&
      !handoffResult.replyText
    ) {
      updatedConversation = await routeConversationToHumanQueue(updatedConversation, {
        reason: "automation_layers_disabled",
        timestamp: message.timestamp,
        messageId: message.messageId,
        toE164: inboundProviderWaId,
        allowlistHit,
        receivedMedia: isWhatsAppInboundMediaMessage(message.type),
        guard: inboundGuard,
      });
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "automation_layers_disabled",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    const noAutomationReplyConfigured =
      hasResolvedTenantConfig && tenantReactiveAutomationEnabled &&
      !env.WHATSAPP_ECHO_ENABLED &&
      !demoReplyText &&
      !leadReplyText &&
      !flowReplyText &&
      !handoffResult.replyText &&
      !flowResult.handled &&
      !handoffResult.handled &&
      !demoHandled &&
      !hasDemoSignal &&
      !leadHandled;

    let replyText = demoReplyText ?? leadReplyText ?? flowReplyText ?? handoffResult.replyText ?? (env.WHATSAPP_ECHO_ENABLED
      ? message.type === "text" && message.text
        ? `ECO: ${message.text}`
        : `ECO: (mensagem ${message.type} recebida)`
      : env.WHATSAPP_DEFAULT_REPLY);
    let aiAssistantResponded = false;
    let aiOrchestratorNoReply = false;
    type AiConversationalParticipationSource =
      | "qualification_reply"
      | "qualification_handoff_prompt"
      | "intent_catalog_reply"
      | "contextual_continuation"
      | "contextual_classification"
      | "guardrail_safe_reply"
      | "controlled_orchestrator_reply";
    let aiParticipationOutboundAuthority: AiConversationalParticipationSource | null = null;
    let aiParticipationPersisted = false;
    const aiParticipationAuthority = {
      conversationId:
        directConversationForInbound?.id ?? persistedConversationAuthorityIds.get(normalizedFrom) ?? null,
      cycle: activeCycleResult.cycle,
    };
    const persistCommittedAiParticipation = async (effectAuthority: "outbound_text_sent" | "orchestrator_state_committed") => {
      if (aiParticipationPersisted || !tenantClientId) return;
      if (effectAuthority === "outbound_text_sent" && (!aiAssistantResponded || !aiParticipationOutboundAuthority || replyType !== "text")) return;
      if (!aiParticipationAuthority.conversationId) {
        logger.warn({ event: "ai.orchestrator.automation_participation.not_persisted", reason: "conversation_authority_missing", clientId: tenantClientId, clientKey: tenantClientKey, cycleId: aiParticipationAuthority.cycle.cycleId, requestId: meta?.requestId });
        return;
      }
      try {
        await getWebhookControllerTestHooks()?.beforeAiParticipationPersistence?.({ clientId: tenantClientId, waId: normalizedFrom, conversationId: aiParticipationAuthority.conversationId, cycleId: aiParticipationAuthority.cycle.cycleId });
        await persistAutomationParticipation({
          eventDelegate: prisma.event,
          clientId: tenantClientId,
          conversationId: aiParticipationAuthority.conversationId,
          waId: normalizedFrom,
          waIdCanonical: canonicalizeBrazilWaId(normalizedFrom),
          messageId: message.messageId,
          inboundRequestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
          cycle: aiParticipationAuthority.cycle,
          flowId: null,
          automationProfile: "AI_ORCHESTRATOR",
          effectAuthority,
          observedAt: message.timestamp,
        });
        aiParticipationPersisted = true;
      } catch (error) {
        logger.error({
          event: "ai.orchestrator.automation_participation.persistence_failed",
          message: (error as Error).message,
          clientId: tenantClientId,
          clientKey: tenantClientKey,
          conversationId: aiParticipationAuthority.conversationId,
          cycleId: aiParticipationAuthority.cycle.cycleId,
          requestId: meta?.requestId,
        });
      }
    };

    const toForReply = env.WHATSAPP_SANDBOX
      ? env.WHATSAPP_SANDBOX_TO || normalizedFrom
      : inboundProviderWaId;

    const demoAwaitingSchedule = (updatedConversation.demoStatus ?? "none") === "requested";
    const aiBusinessContext = appliedTenantConfig?.aiBusinessContext?.trim() ?? "";
    const aiAssistantConfigured = isAiAssistantConfigured(appliedTenantConfig);
      const logAiAssistantEvent = async (
        event: string,
        payload: Record<string, unknown> = {}
      ) => {
      const safePayload = {
        action: event,
        clientId: tenantClientId || null,
        clientKey: tenantClientKey || null,
        waId: maskNumber(normalizedFrom),
        messageId: message.messageId,
        ...payload,
      };
      logger.info({ event, requestId: meta?.requestId, ...safePayload });
      await persistEventSafe(event, safePayload as Prisma.InputJsonValue, normalizedFrom, message.messageId);
    };
    const logAiMemoryEvent = async (
      event: "ai.memory.updated" | "ai.memory.used" | "ai.memory.compacted",
      payload: Record<string, unknown> = {}
    ) => {
      const safePayload = {
        action: event,
        clientId: tenantClientId || null,
        clientKey: tenantClientKey || null,
        waId: maskNumber(normalizedFrom),
        messageId: message.messageId,
        ...payload,
      };
      logger.info({ event, requestId: meta?.requestId, ...safePayload });
      await persistEventSafe(event, safePayload as Prisma.InputJsonValue, normalizedFrom, message.messageId);
    };

    if (
      env.AI_ASSISTANT_ENABLED &&
      env.WHATSAPP_AI_ENABLED &&
      appliedTenantConfig?.aiAssistantEnabled === true &&
      !aiAssistantConfigured
    ) {
      await logAiAssistantEvent("ai.assistant.config_missing", {
        hasBusinessContext: Boolean(appliedTenantConfig.aiBusinessContext?.trim()),
        hasAllowedTopics: Boolean(appliedTenantConfig.aiAssistantAllowedTopics?.length),
        hasFallbackMessage: Boolean(appliedTenantConfig.aiAssistantFallbackMessage?.trim()),
        hasHandoffPrompt: Boolean(appliedTenantConfig.aiAssistantHandoffPrompt?.trim()),
      });
    }

    if (
      !leadHandled &&
      !flowResult.handled &&
      !handoffResult.handled &&
      !demoHandled &&
      !hasDemoSignal &&
      !leadHandled &&
      !demoAwaitingSchedule &&
      env.AI_ASSISTANT_ENABLED &&
      env.WHATSAPP_AI_ENABLED &&
      appliedTenantConfig?.aiAssistantEnabled === true &&
      !isAiFallbackDisabledForTenant() &&
      !env.WHATSAPP_SANDBOX &&
      replyType === "text" &&
      (supervisedAiHandoffEnabled || updatedConversation.intent !== "handoff") &&
      updatedConversation.mode !== "HUMAN" &&
      updatedConversation.handoff.status === "none" &&
      !updatedConversation.chatbotActive &&
      !updatedConversation.chatbotNodeId &&
      message.text
    ) {
      const start = Date.now();
      await logAiAssistantEvent("ai.assistant.domain_loaded", {
        allowedTopicCount: appliedTenantConfig.aiAssistantAllowedTopics?.length ?? 0,
        intentCatalogCount: appliedTenantConfig.aiAssistantIntentCatalog?.length ?? 0,
        blockedTermCount: appliedTenantConfig.aiAssistantBlockedTerms?.length ?? 0,
        handoffKeywordCount: appliedTenantConfig.aiAssistantHandoffKeywords?.length ?? 0,
        hasFallbackMessage: Boolean(appliedTenantConfig.aiAssistantFallbackMessage?.trim()),
        hasHandoffPrompt: Boolean(appliedTenantConfig.aiAssistantHandoffPrompt?.trim()),
      });
      const assistantState = getAiAssistantState(updatedConversation);
      const maxReplies = Math.max(0, appliedTenantConfig.aiAssistantMaxReplies ?? 2);
      const assistantQuestionOptions = {
        allowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
        blockedTerms: appliedTenantConfig.aiAssistantBlockedTerms,
      };
      const assistantTenantContext = {
        tenantName: appliedTenantConfig.name,
        aiBusinessContext,
        defaultLanguage: appliedTenantConfig.defaultLanguage,
        flowContext: updatedConversation.answers?.flowContext,
        flowTags: updatedConversation.answers?.flowTags,
        handoffPrompt: appliedTenantConfig.aiAssistantHandoffPrompt,
        fallbackMessage: appliedTenantConfig.aiAssistantFallbackMessage,
        greetingMessage: appliedTenantConfig.aiAssistantGreetingMessage,
        allowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
        secondaryTopics: appliedTenantConfig.aiAssistantSecondaryTopics,
        intentCatalog: appliedTenantConfig.aiAssistantIntentCatalog,
      };
      const applyAiMemoryUpdate = async (input: {
        topic?: string | null;
        stage?: string | null;
        goal?: string | null;
        leadTemp?: "quente" | "morno" | "frio" | null;
        priority?: "alta" | "media" | "baixa" | null;
        wantsHuman?: boolean;
        handoffRecommended?: boolean;
        guardrailRisk?: Parameters<typeof updateAiMemory>[0]["guardrailRisk"];
        source: string;
      }) => {
        const result = updateAiMemory({
          state: updatedConversation,
          nowIso: new Date().toISOString(),
          topic: input.topic,
          stage: input.stage,
          goal: input.goal,
          flowContext: updatedConversation.answers?.flowContext,
          leadTemp: input.leadTemp,
          priority: input.priority,
          wantsHuman: input.wantsHuman,
          handoffRecommended: input.handoffRecommended,
          guardrailRisk: input.guardrailRisk,
        });
        if (!result.updated) return result;
        updatedConversation = {
          ...updatedConversation,
          answers: {
            ...(updatedConversation.answers ?? {}),
            aiMemory: result.memory,
          },
        };
        await logAiMemoryEvent("ai.memory.updated", {
          source: input.source,
          topic: input.topic ?? null,
          stage: input.stage ?? null,
          topicCount: result.memory.lastTopics?.length ?? 0,
          factKeys: Object.keys(result.memory.facts ?? {}),
          hasSummary: Boolean(result.memory.summary),
        });
        if (result.compacted) {
          await logAiMemoryEvent("ai.memory.compacted", {
            source: input.source,
            topicCount: result.memory.lastTopics?.length ?? 0,
            summaryLength: result.memory.summary?.length ?? 0,
          });
        }
        return result;
      };
      const applyAssistantLimitFallback = async (source: string) => {
        const canOfferHandoff = appliedTenantConfig.aiAssistantFallbackToHandoff === true;
        replyText = buildAssistantLimitReachedReply({
          context: assistantTenantContext,
          canOfferHandoff,
        });
        aiAssistantResponded = true;
        await applyAiMemoryUpdate({
          topic: "assistant_limit_reached",
          stage: canOfferHandoff ? "handoff_recommended" : "clarification",
          goal: canOfferHandoff ? "recommend_handoff" : "identify_need",
          wantsHuman: canOfferHandoff,
          handoffRecommended: canOfferHandoff,
          source,
        });
        const previousAiOrchestrator = updatedConversation.answers?.aiOrchestrator;
        const nowIso = new Date().toISOString();
        updatedConversation = {
          ...updatedConversation,
          answers: {
            ...(updatedConversation.answers ?? {}),
            aiAssistant: {
              count: assistantState.count,
              lastRespondedAt: nowIso,
              lastMessageId: message.messageId,
              lastFallbackType: assistantState.lastFallbackType,
              lastFallbackAt: assistantState.lastFallbackAt,
              fallbackCount: assistantState.fallbackCount,
            },
            aiOrchestrator: {
              ...(previousAiOrchestrator ?? {}),
              stage: canOfferHandoff ? "handoff_recommended" : "clarification",
              goal: canOfferHandoff ? "recommend_handoff" : "identify_need",
              missingInformation: previousAiOrchestrator?.missingInformation ?? [],
              lastAction: canOfferHandoff ? "handoff_recommend" : "fallback_menu",
              lastConfidence: previousAiOrchestrator?.lastConfidence ?? 1,
              handoffRecommended: canOfferHandoff,
              lastMessageId: message.messageId,
              lastQuestion: null,
              lastNextActionAt: nowIso,
              handoffPrompt: canOfferHandoff
                ? {
                    prompted: true,
                    promptedAt: nowIso,
                    messageId: message.messageId,
                    reason: "assistant_limit_reached",
                    score: 3,
                    awaitingConfirmation: true,
                  }
                : previousAiOrchestrator?.handoffPrompt,
              pendingOffer: canOfferHandoff
                ? {
                    type: "handoff",
                    promptedAt: nowIso,
                    messageId: message.messageId,
                    retryCount: 0,
                  }
                : previousAiOrchestrator?.pendingOffer,
              activePrompt: canOfferHandoff
                ? {
                    type: "handoff_confirmation",
                    expected: "yes_no",
                    createdAt: nowIso,
                    messageId: message.messageId,
                    retryCount: 0,
                  }
                : previousAiOrchestrator?.activePrompt,
            },
          },
        };
        await logAiAssistantEvent("ai.assistant.limit_fallback_sent", {
          source,
          count: assistantState.count,
          maxReplies,
          countConsumed: false,
          handoffPrompt: canOfferHandoff,
        });
        if (canOfferHandoff) {
          await logAiAssistantEvent("ai.orchestrator.handoff_prompt.sent", {
            source,
            reason: "assistant_limit_reached",
            score: 3,
            threshold: 3,
            promptType: "confirmation",
          });
          await logAiAssistantEvent("ai.orchestrator.handoff_prompt.awaiting_confirmation", {
            source,
            reason: "assistant_limit_reached",
            score: 3,
            messageId: message.messageId,
          });
        } else {
          await logAiAssistantEvent("ai.orchestrator.fallback_menu", {
            source,
            reason: "assistant_limit_reached",
          });
        }
        await logAiAssistantEvent("ai.assistant.responded", {
          source,
          latency_ms: Date.now() - start,
          count: assistantState.count,
          maxReplies,
          countConsumed: false,
        });
      };
      try {
        if (assistantState.lastMessageId === message.messageId) {
          await logAiAssistantEvent("ai.orchestrator.skipped", { reason: "duplicate_message" });
          await logAiAssistantEvent("ai.assistant.skipped", { reason: "duplicate_message" });
        } else if (!isWindowOpen(updatedConversation, Date.now())) {
          await logAiAssistantEvent("ai.orchestrator.skipped", { reason: "window_closed" });
          await logAiAssistantEvent("ai.assistant.skipped", { reason: "window_closed" });
        } else {
          const risk = classifyRisk(message.text, assistantTenantContext);
          const qualificationEmailAllowed =
            risk === "personal_data" &&
            canTreatPersonalDataAsQualificationEmail({
              schema: appliedTenantConfig.aiQualification,
              state: updatedConversation,
              text: message.text,
            });
          const preQualificationTenantIntent = !risk
            ? resolveTenantIntent(message.text, appliedTenantConfig.aiAssistantIntentCatalog, {
                preferredTopics: [
                  resolveContextualContinuationTopic(updatedConversation),
                  updatedConversation.answers?.aiMemory?.lastTopics?.[0],
                  updatedConversation.answers?.flowContext?.servico,
                  updatedConversation.answers?.flowContext?.intent,
                ],
              })
            : null;
          const shouldBypassQualificationForTenantIntent =
            canBypassQualificationForTenantIntent(
              preQualificationTenantIntent,
              updatedConversation,
              message.text
            );
          let qualificationHandled = false;
          if (
            (!risk || qualificationEmailAllowed) &&
            !shouldBypassQualificationForTenantIntent &&
            appliedTenantConfig.aiQualification?.enabled === true
          ) {
            const qualificationNowIso = new Date().toISOString();
            updatedConversation = seedQualificationNameFromProfile({
              state: updatedConversation,
              schema: appliedTenantConfig.aiQualification,
              profileName: message.profileName,
              nowIso: qualificationNowIso,
            });
            const qualificationResult = handleQualificationTurn({
              schema: appliedTenantConfig.aiQualification,
              state: updatedConversation.answers?.aiQualification,
              text: message.text,
              handoffKeywords: appliedTenantConfig.aiAssistantHandoffKeywords,
              nowIso: qualificationNowIso,
            });
            for (const entry of qualificationResult.logs) {
              await logAiAssistantEvent(entry.event, entry.payload);
            }
            if (qualificationResult.state) {
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiQualification: qualificationResult.state,
                },
              };
              const qualificationCrm = buildQualificationCrmArtifacts({
                state: qualificationResult.state,
                schema: appliedTenantConfig.aiQualification,
                answers: updatedConversation.answers,
                nowIso: new Date().toISOString(),
              });
              const hasCrmContextEnrichment =
                Boolean(qualificationCrm.flowContextPatch) || Boolean(qualificationCrm.flowTagsToAdd?.length);
              if (hasCrmContextEnrichment) {
                const currentTags = Array.isArray(updatedConversation.answers?.flowTags)
                  ? updatedConversation.answers.flowTags
                  : [];
                const nextTags = [...currentTags];
                for (const tag of qualificationCrm.flowTagsToAdd ?? []) {
                  if (!nextTags.includes(tag)) nextTags.push(tag);
                }
                updatedConversation = {
                  ...updatedConversation,
                  answers: {
                    ...(updatedConversation.answers ?? {}),
                    flowContext: {
                      ...(updatedConversation.answers?.flowContext ?? {}),
                      ...(qualificationCrm.flowContextPatch ?? {}),
                    },
                    flowTags: nextTags,
                  },
                };
                await logAiAssistantEvent("ai.qualification.crm_enriched", {
                  changedFields: Object.keys(qualificationCrm.flowContextPatch ?? {}),
                  tagCount: qualificationCrm.flowTagsToAdd?.length ?? 0,
                  summaryLineCount: qualificationCrm.summaryLines?.length ?? 0,
                  hasNextStep: Boolean(qualificationCrm.nextStep),
                });
                if (qualificationCrm.conflicts?.length) {
                  await logAiAssistantEvent("ai.qualification.crm_conflict", {
                    fields: qualificationCrm.conflicts,
                  });
                }
              }
              if (qualificationCrm.leadPatch) {
                await upsertLeadFromCapture({
                  tenantId: tenantClientId,
                  waId: message.from,
                  name: qualificationCrm.leadPatch.name,
                  email: qualificationCrm.leadPatch.email,
                  company: qualificationCrm.leadPatch.company,
                  service: qualificationCrm.leadPatch.service,
                  phoneNumberId: phoneNumberId ?? undefined,
                });
                await logAiAssistantEvent("ai.qualification.lead_enriched", {
                  fields: Object.keys(qualificationCrm.leadPatch),
                });
              } else if (!hasCrmContextEnrichment) {
                await logAiAssistantEvent("ai.qualification.crm_skipped", {
                  reason: qualificationCrm.skippedReason ?? "no_safe_slots",
                });
              }
            }
            if (qualificationResult.replyText) {
              if (assistantState.count >= maxReplies) {
                await logAiAssistantEvent("ai.assistant.limit_reached", {
                  count: assistantState.count,
                  maxReplies,
                  source: "qualification",
                });
                await applyAssistantLimitFallback("qualification");
                qualificationHandled = true;
              } else {
                const nowIso = new Date().toISOString();
                replyText = qualificationResult.replyText;
                aiAssistantResponded = true;
                aiParticipationOutboundAuthority = "qualification_reply";
                qualificationHandled = true;
                updatedConversation = {
                  ...updatedConversation,
                  answers: {
                    ...(updatedConversation.answers ?? {}),
                    aiAssistant: {
                      count: assistantState.count + 1,
                      lastRespondedAt: nowIso,
                      lastMessageId: message.messageId,
                      lastFallbackType: assistantState.lastFallbackType,
                      lastFallbackAt: assistantState.lastFallbackAt,
                      fallbackCount: assistantState.fallbackCount,
                    },
                  },
                };
                await logAiAssistantEvent("ai.assistant.responded", {
                  source: "qualification",
                  latency_ms: Date.now() - start,
                  count: assistantState.count + 1,
                  maxReplies,
                });
              }
            } else if (qualificationResult.state?.readyForHandoff === true) {
              await logAiAssistantEvent("ai.qualification.handoff_ready", {
                stage: qualificationResult.state.stage ?? null,
                completedSlotCount: qualificationResult.state.completedSlots?.length ?? 0,
                missingSlotCount: qualificationResult.state.missingSlots?.length ?? 0,
              });
              const shouldPrompt = shouldSendHandoffConfirmationPrompt({
                allowed: true,
                state: updatedConversation,
                messageId: message.messageId,
              });
              if (shouldPrompt) {
                if (assistantState.count >= maxReplies) {
                  await logAiAssistantEvent("ai.assistant.limit_reached", {
                    count: assistantState.count,
                    maxReplies,
                    source: "qualification_handoff_ready",
                  });
                  await applyAssistantLimitFallback("qualification_handoff_ready");
                  qualificationHandled = true;
                } else {
                  const nowIso = new Date().toISOString();
                  replyText = buildHandoffConfirmationPrompt({
                    context: assistantTenantContext,
                  });
                  aiAssistantResponded = true;
                  aiParticipationOutboundAuthority = "qualification_handoff_prompt";
                  qualificationHandled = true;
                  updatedConversation = {
                    ...updatedConversation,
                    answers: {
                      ...(updatedConversation.answers ?? {}),
                      aiAssistant: {
                        count: assistantState.count + 1,
                        lastRespondedAt: nowIso,
                        lastMessageId: message.messageId,
                        lastFallbackType: assistantState.lastFallbackType,
                        lastFallbackAt: assistantState.lastFallbackAt,
                        fallbackCount: assistantState.fallbackCount,
                      },
                      aiOrchestrator: {
                        ...(updatedConversation.answers?.aiOrchestrator ?? {}),
                        stage: "handoff_recommended",
                        goal: "recommend_handoff",
                        lastAction: "handoff_recommend",
                        lastConfidence: 1,
                        handoffRecommended: true,
                        lastMessageId: message.messageId,
                        lastQuestion: null,
                        lastNextActionAt: nowIso,
                        handoffPrompt: {
                          prompted: true,
                          promptedAt: nowIso,
                          messageId: message.messageId,
                          reason: "qualification_handoff_ready",
                          score: 3,
                          awaitingConfirmation: true,
                        },
                        pendingOffer: {
                          type: "handoff",
                          promptedAt: nowIso,
                          messageId: message.messageId,
                          retryCount: 0,
                        },
                        activePrompt: {
                          type: "handoff_confirmation",
                          expected: "yes_no",
                          createdAt: nowIso,
                          messageId: message.messageId,
                          retryCount: 0,
                        },
                      },
                    },
                  };
                  await logAiAssistantEvent("ai.qualification.handoff_prompt.sent", {
                    reason: "qualification_handoff_ready",
                    promptType: "confirmation",
                  });
                  await logAiAssistantEvent("ai.turn.pending_offer.created", {
                    type: "handoff",
                    source: "qualification",
                    reason: "qualification_handoff_ready",
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.sent", {
                    source: "qualification",
                    reason: "qualification_handoff_ready",
                    score: 3,
                    threshold: 3,
                    promptType: "confirmation",
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.awaiting_confirmation", {
                    source: "qualification",
                    reason: "qualification_handoff_ready",
                    score: 3,
                    messageId: message.messageId,
                  });
                  await logAiAssistantEvent("ai.qualification.turn_consumed", {
                    reason: "handoff_ready_prompt_sent",
                  });
                  await logAiAssistantEvent("ai.assistant.responded", {
                    source: "qualification_handoff_ready",
                    latency_ms: Date.now() - start,
                    count: assistantState.count + 1,
                    maxReplies,
                  });
                }
              } else {
                qualificationHandled = true;
                await logAiAssistantEvent("ai.qualification.turn_consumed", {
                  reason: "handoff_ready_prompt_already_pending",
                });
              }
            }
          }
          const continuationTopicForIntent = resolveContextualContinuationTopic(updatedConversation);
          const directEducationalIntent = classifyEducationalIntent(message.text, assistantQuestionOptions);
          const contextualEducationalIntent =
            !directEducationalIntent.allowed && continuationTopicForIntent
              ? classifyEducationalIntent(
                  `${message.text} ${continuationTopicForIntent}`,
                  assistantQuestionOptions
                )
              : null;
          const educationalIntent = contextualEducationalIntent?.allowed
            ? {
                ...contextualEducationalIntent,
                topic: continuationTopicForIntent ?? undefined,
                reason: "contextual_topic_and_allowed_intent",
              }
            : directEducationalIntent;
          if (!risk) {
            await logAiAssistantEvent("ai.guardrail.skipped", { reason: "no_risk" });
          }
          if (!qualificationHandled && educationalIntent.allowed) {
            await logAiAssistantEvent("ai.assistant.educational_routed", {
              topic: educationalIntent.topic ?? null,
              reason: educationalIntent.reason ?? null,
            });
          }
          const fallbackDecision = !risk && !qualificationHandled
            ? classifyAssistantFallback(message.text, {
                handoffKeywords: appliedTenantConfig.aiAssistantHandoffKeywords,
              })
            : null;
          const hasFormalHandoffPromptForIntent =
            updatedConversation.answers?.aiOrchestrator?.activePrompt?.type ===
              "handoff_confirmation" ||
            updatedConversation.answers?.aiOrchestrator?.handoffPrompt?.awaitingConfirmation ===
              true;
          const contextualAckForIntent = isContextualAck(message.text);
          const shouldSkipCatalogForTurn =
            fallbackDecision?.intent === "handoff_prompt" ||
            (contextualAckForIntent && !hasFormalHandoffPromptForIntent);
          const tenantIntent = !risk && !qualificationHandled && !shouldSkipCatalogForTurn
            ? preQualificationTenantIntent ??
              resolveTenantIntent(message.text, appliedTenantConfig.aiAssistantIntentCatalog, {
                  preferredTopics: [
                    resolveContextualContinuationTopic(updatedConversation),
                    updatedConversation.answers?.aiMemory?.lastTopics?.[0],
                    updatedConversation.answers?.flowContext?.servico,
                    updatedConversation.answers?.flowContext?.intent,
                  ],
                })
            : null;
          const currentFlowContext = updatedConversation.answers?.flowContext ?? {};
          const previousTenantIntentKey =
            typeof currentFlowContext.intent === "string" ? currentFlowContext.intent : null;
          const isRepeatedTenantIntent =
            Boolean(tenantIntent?.key && previousTenantIntentKey === tenantIntent.key);
          const tenantIntentReply = tenantIntent
            ? isRepeatedTenantIntent
              ? buildTenantIntentDetailCaptureReply(
                  tenantIntent,
                  appliedTenantConfig.aiAssistantHandoffPrompt
                )
              : buildTenantIntentCatalogReply(tenantIntent)
            : null;
          if (tenantIntent) {
            await logAiAssistantEvent("ai.intent_catalog.matched", {
              key: tenantIntent.key,
              topic: tenantIntent.topic,
              hasResponse: Boolean(tenantIntentReply),
              handoff: tenantIntent.handoff,
              repeated: isRepeatedTenantIntent,
            });
          }
          if (qualificationHandled) {
            // Qualification already responded for this turn.
          } else if (tenantIntent && tenantIntentReply && !risk) {
            if (assistantState.count >= maxReplies) {
              await logAiAssistantEvent("ai.assistant.limit_reached", {
                count: assistantState.count,
                maxReplies,
                source: "intent_catalog",
              });
              await applyAssistantLimitFallback("intent_catalog");
            } else {
              const nowIso = new Date().toISOString();
              const catalogOutput = buildTenantIntentOrchestratorOutput(
                tenantIntent,
                tenantIntentReply
              );
              const shouldCreateCatalogHandoffPrompt =
                (tenantIntent.handoff ||
                  isRepeatedTenantIntent ||
                  replyOffersHumanHandoff(tenantIntentReply)) &&
                appliedTenantConfig.aiAssistantFallbackToHandoff === true &&
                updatedConversation.handoff.status === "none";
              const effectiveCatalogNextAction = shouldCreateCatalogHandoffPrompt
                ? "handoff_recommend"
                : catalogOutput.next_action;
              const effectiveCatalogHandoffRecommended =
                catalogOutput.handoff_recommended || shouldCreateCatalogHandoffPrompt;
              replyText = tenantIntentReply;
              aiAssistantResponded = true;
              aiParticipationOutboundAuthority = "intent_catalog_reply";
              await applyAiMemoryUpdate({
                topic: tenantIntent.topic || tenantIntent.key,
                stage: catalogOutput.stage,
                goal: catalogOutput.goal,
                leadTemp: tenantIntent.leadTemp,
                priority: tenantIntent.priority,
                handoffRecommended: effectiveCatalogHandoffRecommended,
                source: "intent_catalog",
              });
              const crmEnrichment = enrichCrmFromOrchestrator({
                state: updatedConversation,
                output: catalogOutput,
                topic: tenantIntent.topic || tenantIntent.key,
                catalogTags: tenantIntent.tags,
                nowIso,
              });
              updatedConversation = crmEnrichment.state;
              if (crmEnrichment.enriched) {
                await logAiAssistantEvent("ai.crm.enriched", {
                  source: "intent_catalog",
                  changedFields: crmEnrichment.changedFields,
                  addedTags: crmEnrichment.addedTags,
                  confidence: catalogOutput.confidence,
                });
                if (crmEnrichment.addedTags.length) {
                  await logAiAssistantEvent("ai.crm.tag_added", {
                    source: "intent_catalog",
                    tags: crmEnrichment.addedTags,
                  });
                }
                if (crmEnrichment.priorityUpdated) {
                  await logAiAssistantEvent("ai.crm.priority_updated", {
                    source: "intent_catalog",
                    leadTemp: catalogOutput.lead_temp,
                    priority: catalogOutput.priority,
                  });
                }
              } else {
                await logAiAssistantEvent("ai.crm.enrichment_skipped", {
                  source: "intent_catalog",
                  reason: crmEnrichment.skippedReason ?? "no_changes",
                  confidence: catalogOutput.confidence,
                });
              }
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  flowContext: {
                    ...(updatedConversation.answers?.flowContext ?? {}),
                    ...(isRepeatedTenantIntent
                      ? {
                          detalhe_interesse: message.text.slice(0, 120),
                          ultima_intencao_confirmada: tenantIntent.key,
                        }
                      : {}),
                  },
                  aiAssistant: {
                    count: assistantState.count + 1,
                    lastRespondedAt: nowIso,
                    lastMessageId: message.messageId,
                    lastFallbackType: assistantState.lastFallbackType,
                    lastFallbackAt: assistantState.lastFallbackAt,
                    fallbackCount: assistantState.fallbackCount,
                  },
                  aiOrchestrator: {
                    ...(updatedConversation.answers?.aiOrchestrator ?? {}),
                    stage: catalogOutput.stage,
                    goal: catalogOutput.goal,
                    missingInformation: catalogOutput.missing_information,
                    lastAction: effectiveCatalogNextAction,
                    lastConfidence: catalogOutput.confidence,
                    handoffRecommended: effectiveCatalogHandoffRecommended,
                    lastMessageId: message.messageId,
                    lastQuestion: catalogOutput.next_question,
                    lastNextActionAt: nowIso,
                    lastContinuationTopic: tenantIntent.topic || tenantIntent.key,
                    activePrompt: shouldCreateCatalogHandoffPrompt
                      ? {
                          type: "handoff_confirmation",
                          expected: "yes_no",
                          createdAt: nowIso,
                          messageId: message.messageId,
                          retryCount: 0,
                        }
                      : updatedConversation.answers?.aiOrchestrator?.activePrompt,
                    handoffPrompt: shouldCreateCatalogHandoffPrompt
                      ? {
                          prompted: true,
                          promptedAt: nowIso,
                          messageId: message.messageId,
                          reason: "intent_catalog",
                          score: 3,
                          awaitingConfirmation: true,
                        }
                      : updatedConversation.answers?.aiOrchestrator?.handoffPrompt,
                    pendingOffer: shouldCreateCatalogHandoffPrompt
                      ? {
                          type: "handoff",
                          promptedAt: nowIso,
                          messageId: message.messageId,
                          retryCount: 0,
                        }
                      : updatedConversation.answers?.aiOrchestrator?.pendingOffer,
                  },
                },
              };
              if (shouldCreateCatalogHandoffPrompt) {
                await logAiAssistantEvent("ai.orchestrator.handoff_prompt.sent", {
                  source: "intent_catalog",
                  reason: tenantIntent.key,
                  score: 3,
                  threshold: 3,
                  promptType: "confirmation",
                });
                await logAiAssistantEvent("ai.orchestrator.handoff_prompt.awaiting_confirmation", {
                  source: "intent_catalog",
                  reason: tenantIntent.key,
                  score: 3,
                  messageId: message.messageId,
                });
              }
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                source: "intent_catalog",
                stage: catalogOutput.stage,
                goal: catalogOutput.goal,
                nextAction: effectiveCatalogNextAction,
                resolvedAction: "answer",
                confidence: catalogOutput.confidence,
                handoffRecommended: effectiveCatalogHandoffRecommended,
              });
              await logAiAssistantEvent("ai.intent_catalog.responded", {
                key: tenantIntent.key,
                topic: tenantIntent.topic,
                count: assistantState.count + 1,
                maxReplies,
              });
              await logAiAssistantEvent("ai.assistant.responded", {
                source: "intent_catalog",
                latency_ms: Date.now() - start,
                count: assistantState.count + 1,
                maxReplies,
              });
            }
          } else if (!educationalIntent.allowed && !risk) {
            let handledContextualAck = false;
            const hasFormalHandoffPrompt =
              updatedConversation.answers?.aiOrchestrator?.activePrompt?.type ===
                "handoff_confirmation" ||
              updatedConversation.answers?.aiOrchestrator?.handoffPrompt?.awaitingConfirmation ===
                true;
            const contextualAck = isContextualAck(message.text);
            const continuationTopic = resolveContextualContinuationTopic(updatedConversation);
            const canHandleContextualAck =
              contextualAck &&
              fallbackDecision?.intent !== "handoff_prompt" &&
              !hasFormalHandoffPrompt;
            if (contextualAck) {
              await logAiAssistantEvent("ai.turn.contextual_ack_detected", {
                hasTopic: Boolean(continuationTopic),
                hasFormalHandoffPrompt,
                mode: updatedConversation.mode ?? "BOT",
                handoffStatus: updatedConversation.handoff.status,
              });
            }
            if (canHandleContextualAck) {
              const nowIso = new Date().toISOString();
              replyText = continuationTopic
                ? buildContextualContinuationReply(continuationTopic)
                : "Certo. Me diga em poucas palavras o que você precisa.";
              aiAssistantResponded = true;
              aiParticipationOutboundAuthority = "contextual_continuation";
              handledContextualAck = true;
              if (continuationTopic) {
                await applyAiMemoryUpdate({
                  topic: continuationTopic,
                  stage: "clarification",
                  goal: "identify_need",
                  source: "contextual_continue",
                });
              }
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiAssistant: {
                    count: assistantState.count + 1,
                    lastRespondedAt: nowIso,
                    lastMessageId: message.messageId,
                    lastFallbackType: assistantState.lastFallbackType,
                    lastFallbackAt: assistantState.lastFallbackAt,
                    fallbackCount: assistantState.fallbackCount,
                  },
                  aiOrchestrator: {
                    ...(updatedConversation.answers?.aiOrchestrator ?? {}),
                    stage: "clarification",
                    goal: "identify_need",
                    missingInformation:
                      updatedConversation.answers?.aiOrchestrator?.missingInformation ?? [],
                    lastAction: "contextual_continue",
                    lastConfidence:
                      updatedConversation.answers?.aiOrchestrator?.lastConfidence ?? 1,
                    handoffRecommended: false,
                    lastMessageId: message.messageId,
                    lastQuestion: null,
                    lastContinuationTopic: continuationTopic ?? null,
                    lastNextActionAt: nowIso,
                    activePrompt: undefined,
                    pendingOffer: updatedConversation.answers?.aiOrchestrator?.pendingOffer,
                  },
                },
              };
              if (continuationTopic) {
                await logAiAssistantEvent("ai.turn.contextual_continue_sent", {
                  topic: continuationTopic,
                  source: "memory_or_crm",
                });
              } else {
                await logAiAssistantEvent("ai.turn.contextual_continue_skipped", {
                  reason: "missing_recent_context",
                  fallback: "ask_short_need",
                });
              }
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                source: "contextual_ack",
                stage: "clarification",
                goal: "identify_need",
                nextAction: "contextual_continue",
                resolvedAction: "contextual_continue",
                confidence: 1,
                handoffRecommended: false,
              });
              await logAiAssistantEvent("ai.assistant.responded", {
                source: "contextual_ack",
                latency_ms: Date.now() - start,
                count: assistantState.count + 1,
                maxReplies,
              });
            }
            if (!handledContextualAck) {
            await logAiAssistantEvent("ai.assistant.educational_blocked", {
              reason: educationalIntent.reason ?? "not_allowed",
              concreteRisk: educationalIntent.concreteRisk === true,
              fallbackIntent: fallbackDecision?.intent ?? null,
            });
            await logAiAssistantEvent("ai.orchestrator.skipped", {
              reason: "educational_intent_not_allowed",
              fallbackIntent: fallbackDecision?.intent ?? null,
              fallbackReason: fallbackDecision?.reason ?? null,
            });
            if (assistantState.count >= maxReplies && fallbackDecision?.intent !== "handoff_prompt") {
              await logAiAssistantEvent("ai.assistant.limit_reached", {
                count: assistantState.count,
                maxReplies,
                fallbackIntent: fallbackDecision?.intent ?? null,
              });
              await applyAssistantLimitFallback("not_simple_question_fallback");
            } else if (fallbackDecision?.intent === "handoff_prompt") {
              const scoreResult = calculateHandoffScore({
                explicitHumanRequest: true,
                assistantLimitReached: assistantState.count + 1 >= maxReplies,
              });
              const eligibility = canEvaluateHandoffRecommendation({
                state: updatedConversation,
                duplicateMessage: assistantState.lastMessageId === message.messageId,
                windowOpen: isWindowOpen(updatedConversation, Date.now()),
                tenantAiEnabled:
                  env.AI_ASSISTANT_ENABLED &&
                  env.WHATSAPP_AI_ENABLED &&
                  appliedTenantConfig.aiAssistantEnabled === true,
                tenantFallbackToHandoff:
                  appliedTenantConfig.aiAssistantFallbackToHandoff === true,
              });
              const allowed = eligibility.ok && scoreResult.allowed;
              const deniedReason = eligibility.ok ? "score_below_threshold" : eligibility.reason;
              const lastReason = allowed
                ? (scoreResult.primaryReason ?? "threshold_reached")
                : deniedReason;
              await logAiAssistantEvent("ai.orchestrator.handoff_recommended", {
                source: "deterministic_fallback",
                score: scoreResult.score,
                threshold: scoreResult.threshold,
                reasons: scoreResult.reasons,
                primaryReason: scoreResult.primaryReason,
                eligibility: eligibility.ok ? "allowed_to_evaluate" : eligibility.reason,
              });
              await logAiAssistantEvent("ai.orchestrator.handoff_reason", {
                source: "deterministic_fallback",
                reason: lastReason,
                score: scoreResult.score,
                threshold: scoreResult.threshold,
                reasons: scoreResult.reasons,
              });
              const previousAiOrchestrator = updatedConversation.answers?.aiOrchestrator;
              const previousHandoffSignals = previousAiOrchestrator?.handoffSignals ?? {};
              let nextHandoffPrompt = previousAiOrchestrator?.handoffPrompt;
              let nextPendingOffer = previousAiOrchestrator?.pendingOffer;
              let nextActivePrompt = previousAiOrchestrator?.activePrompt;
              if (allowed) {
                await logAiAssistantEvent("ai.orchestrator.handoff_threshold_reached", {
                  source: "deterministic_fallback",
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                  reasons: scoreResult.reasons,
                });
                await logAiAssistantEvent("ai.orchestrator.handoff_allowed", {
                  source: "deterministic_fallback",
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                  reasons: scoreResult.reasons,
                  mode: updatedConversation.mode ?? "BOT",
                  handoffStatus: updatedConversation.handoff.status,
                });
                const shouldPrompt = shouldSendHandoffConfirmationPrompt({
                  allowed,
                  state: updatedConversation,
                  messageId: message.messageId,
                });
                if (shouldPrompt) {
                  const promptCreatedAt = new Date().toISOString();
                  replyText = buildHandoffConfirmationPrompt({
                    context: assistantTenantContext,
                  });
                  aiAssistantResponded = true;
                  nextHandoffPrompt = {
                    prompted: true,
                    promptedAt: promptCreatedAt,
                    messageId: message.messageId,
                    reason: lastReason,
                    score: scoreResult.score,
                    awaitingConfirmation: true,
                  };
                  nextPendingOffer = {
                    type: "handoff",
                    promptedAt: promptCreatedAt,
                    messageId: message.messageId,
                    retryCount: 0,
                  };
                  nextActivePrompt = {
                    type: "handoff_confirmation",
                    expected: "yes_no",
                    createdAt: promptCreatedAt,
                    messageId: message.messageId,
                    retryCount: 0,
                  };
                  await logAiAssistantEvent("ai.turn.pending_offer.created", {
                    type: "handoff",
                    source: "deterministic_fallback",
                    reason: lastReason,
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.sent", {
                    source: "deterministic_fallback",
                    reason: lastReason,
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                    promptType: "confirmation",
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.awaiting_confirmation", {
                    source: "deterministic_fallback",
                    reason: lastReason,
                    score: scoreResult.score,
                    messageId: message.messageId,
                  });
                } else {
                  replyText = buildAssistantFallbackGuidance(assistantTenantContext);
                  aiAssistantResponded = true;
                  if (!assistantTenantContext.fallbackMessage?.trim()) {
                    await logAiAssistantEvent("ai.assistant.generic_fallback_used", {
                      reason: "handoff_prompt_not_sent",
                    });
                  }
                  await logAiAssistantEvent("ai.assistant.fallback_used", {
                    reason: "handoff_prompt_not_sent",
                    configured: Boolean(assistantTenantContext.fallbackMessage?.trim()),
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.skipped", {
                    source: "deterministic_fallback",
                    reason:
                      previousAiOrchestrator?.handoffPrompt?.awaitingConfirmation === true
                        ? "already_awaiting_confirmation"
                        : "not_allowed",
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                  });
                }
              } else {
                replyText = buildAssistantFallbackGuidance(assistantTenantContext);
                aiAssistantResponded = true;
                if (!assistantTenantContext.fallbackMessage?.trim()) {
                  await logAiAssistantEvent("ai.assistant.generic_fallback_used", {
                    reason: "handoff_denied",
                  });
                }
                await logAiAssistantEvent("ai.assistant.fallback_used", {
                  reason: "handoff_denied",
                  configured: Boolean(assistantTenantContext.fallbackMessage?.trim()),
                });
                await logAiAssistantEvent("ai.orchestrator.handoff_denied", {
                  source: "deterministic_fallback",
                  reason: deniedReason,
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                  reasons: scoreResult.reasons,
                  eligibility: eligibility.ok ? "allowed_to_evaluate" : eligibility.reason,
                  mode: updatedConversation.mode ?? "BOT",
                  handoffStatus: updatedConversation.handoff.status,
                });
              await logAiAssistantEvent("ai.orchestrator.handoff_prompt.skipped", {
                  source: "deterministic_fallback",
                  reason: deniedReason,
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                });
              }
              await applyAiMemoryUpdate({
                topic: "handoff_request",
                stage: "handoff_recommended",
                goal: "recommend_handoff",
                wantsHuman: allowed,
                handoffRecommended: true,
                source: "deterministic_fallback",
              });
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiAssistant: {
                    count: assistantState.count + 1,
                    lastRespondedAt: new Date().toISOString(),
                    lastMessageId: message.messageId,
                  },
                  aiOrchestrator: {
                    ...(previousAiOrchestrator ?? {}),
                    stage: "handoff_recommended",
                    goal: "recommend_handoff",
                    missingInformation: previousAiOrchestrator?.missingInformation ?? [],
                    lastAction: "handoff_recommend",
                    lastConfidence: 1,
                    handoffRecommended: true,
                    lastMessageId: message.messageId,
                    lastQuestion: null,
                    lastNextActionAt: new Date().toISOString(),
                    handoffSignals: {
                      count: (previousHandoffSignals.count ?? 0) + 1,
                      lastReason,
                      lastRecommendedAt: new Date().toISOString(),
                      guardrailCount: previousHandoffSignals.guardrailCount ?? 0,
                      lowConfidenceCount: previousHandoffSignals.lowConfidenceCount ?? 0,
                    },
                    handoffPrompt: nextHandoffPrompt,
                    pendingOffer: nextPendingOffer,
                    activePrompt: nextActivePrompt,
                  },
                },
              };
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                source: "deterministic_fallback",
                stage: "handoff_recommended",
                goal: "recommend_handoff",
                nextAction: "handoff_recommend",
                resolvedAction: "handoff_prompt",
                confidence: 1,
                handoffRecommended: true,
              });
              await logAiAssistantEvent("ai.assistant.responded", {
                source: "not_simple_question_fallback",
                fallbackIntent: fallbackDecision.intent,
                latency_ms: Date.now() - start,
                count: assistantState.count + 1,
                maxReplies,
              });
            } else {
              const contextualFallback = classifyContextualFallback(message.text, {
                aiAssistantAllowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
                aiAssistantSecondaryTopics: appliedTenantConfig.aiAssistantSecondaryTopics,
              });
              const lastFallbackAtMs = assistantState.lastFallbackAt
                ? Date.parse(assistantState.lastFallbackAt)
                : Number.NaN;
              const fallbackRepeated =
                assistantState.lastFallbackType === contextualFallback.type &&
                Number.isFinite(lastFallbackAtMs) &&
                Date.now() - lastFallbackAtMs < 15 * 60 * 1000;
              const shortConfirmationWithoutPrompt =
                fallbackDecision?.reason === "vague_message" &&
                classifyPendingOfferResponse(message.text) === "accepted";
              replyText = shortConfirmationWithoutPrompt
                ? "Certo. Me diga em poucas palavras o que você precisa."
                : buildContextualFallbackReply({
                    result: contextualFallback,
                    fallbackMessage: assistantTenantContext.fallbackMessage,
                    greetingMessage: assistantTenantContext.greetingMessage,
                    repeated: fallbackRepeated,
                  });
              aiAssistantResponded = true;
              if (contextualFallback.type !== "help") {
                aiParticipationOutboundAuthority = "contextual_classification";
              }
              if (
                contextualFallback.type === "help" &&
                !assistantTenantContext.fallbackMessage?.trim()
              ) {
                await logAiAssistantEvent("ai.assistant.generic_fallback_used", {
                  reason: contextualFallback.reason,
                });
              }
              await logAiAssistantEvent("ai.assistant.contextual_fallback_used", {
                type: contextualFallback.type,
                confidence: contextualFallback.confidence,
                reason: contextualFallback.reason,
                repeated: fallbackRepeated,
                configured: Boolean(assistantTenantContext.fallbackMessage?.trim()),
              });
              if (contextualFallback.type === "greeting") {
                await logAiAssistantEvent("ai.assistant.greeting_detected", {
                  reason: contextualFallback.reason,
                });
              } else if (contextualFallback.type === "negative") {
                await logAiAssistantEvent("ai.assistant.negative_intent_detected", {
                  reason: contextualFallback.reason,
                });
              } else if (contextualFallback.type === "near_domain") {
                await logAiAssistantEvent("ai.assistant.near_domain_detected", {
                  reason: contextualFallback.reason,
                });
              } else if (contextualFallback.type === "out_of_scope") {
                await logAiAssistantEvent("ai.assistant.out_of_scope_detected", {
                  reason: contextualFallback.reason,
                });
              }
              await logAiAssistantEvent("ai.assistant.fallback_used", {
                reason: contextualFallback.reason,
                type: contextualFallback.type,
                configured: Boolean(assistantTenantContext.fallbackMessage?.trim()),
              });
              if (contextualFallback.type !== "greeting") {
                await applyAiMemoryUpdate({
                  topic: contextualFallback.type,
                  stage: "clarification",
                  goal: "identify_need",
                  wantsHuman:
                    !shortConfirmationWithoutPrompt &&
                    (contextualFallback.type === "near_domain" ||
                      contextualFallback.type === "out_of_scope"),
                  handoffRecommended:
                    !shortConfirmationWithoutPrompt &&
                    (contextualFallback.type === "near_domain" ||
                      contextualFallback.type === "out_of_scope"),
                  source: "contextual_fallback",
                });
              }
              const shouldCreateFallbackHandoffPrompt =
                !shortConfirmationWithoutPrompt &&
                appliedTenantConfig.aiAssistantFallbackToHandoff === true &&
                (contextualFallback.type === "near_domain" ||
                  contextualFallback.type === "out_of_scope" ||
                  fallbackRepeated);
              const fallbackPromptCreatedAt = new Date().toISOString();
              const fallbackPendingOffer =
                shouldCreateFallbackHandoffPrompt
                  ? {
                      type: "handoff" as const,
                      promptedAt: fallbackPromptCreatedAt,
                      messageId: message.messageId,
                      text: undefined,
                      retryCount: 0,
                    }
                  : updatedConversation.answers?.aiOrchestrator?.pendingOffer;
              const fallbackHandoffPrompt =
                shouldCreateFallbackHandoffPrompt
                  ? {
                      prompted: true,
                      promptedAt: fallbackPromptCreatedAt,
                      messageId: message.messageId,
                      reason: contextualFallback.reason,
                      score: 3,
                      awaitingConfirmation: true,
                    }
                  : updatedConversation.answers?.aiOrchestrator?.handoffPrompt;
              const fallbackActivePrompt = shouldCreateFallbackHandoffPrompt
                ? {
                    type: "handoff_confirmation" as const,
                    expected: "yes_no" as const,
                    createdAt: fallbackPromptCreatedAt,
                    messageId: message.messageId,
                    retryCount: 0,
                  }
                : updatedConversation.answers?.aiOrchestrator?.activePrompt;
              if (shouldCreateFallbackHandoffPrompt) {
                await logAiAssistantEvent("ai.turn.pending_offer.created", {
                  type: "handoff",
                  source: "contextual_fallback",
                  reason: contextualFallback.reason,
                });
              }
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiAssistant: {
                    count: assistantState.count + 1,
                    lastRespondedAt: new Date().toISOString(),
                    lastMessageId: message.messageId,
                    lastFallbackType: contextualFallback.type,
                    lastFallbackAt: new Date().toISOString(),
                    fallbackCount: assistantState.fallbackCount + 1,
                  },
                  aiOrchestrator: {
                    ...(updatedConversation.answers?.aiOrchestrator ?? {}),
                    stage: "clarification",
                    goal: "identify_need",
                    missingInformation:
                      updatedConversation.answers?.aiOrchestrator?.missingInformation ?? [],
                    lastAction: "fallback_menu",
                    lastConfidence: 1,
                    handoffRecommended: fallbackPendingOffer?.type === "handoff",
                    lastMessageId: message.messageId,
                    lastQuestion: null,
                    lastNextActionAt: new Date().toISOString(),
                    handoffPrompt: fallbackHandoffPrompt,
                    pendingOffer: fallbackPendingOffer,
                    activePrompt: fallbackActivePrompt,
                  },
                },
              };
              await logAiAssistantEvent("ai.orchestrator.fallback_menu", {
                source: "not_simple_question_fallback",
                reason: contextualFallback.reason,
                type: contextualFallback.type,
              });
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                source: "not_simple_question_fallback",
                stage: "clarification",
                goal: "identify_need",
                nextAction: "fallback_menu",
                resolvedAction: "generic_guidance",
                confidence: 1,
                handoffRecommended: false,
              });
              await logAiAssistantEvent("ai.assistant.responded", {
                source: "not_simple_question_fallback",
                fallbackIntent: fallbackDecision?.intent ?? "generic_guidance",
                latency_ms: Date.now() - start,
                count: assistantState.count + 1,
                maxReplies,
              });
            }
            }
          } else if (risk) {
            await logAiAssistantEvent("ai.orchestrator.skipped", { reason: "guardrail_risk" });
            const flowContext = updatedConversation.answers?.flowContext ?? {};
            await logAiAssistantEvent("ai.guardrail.detected", {
              risk,
              count: assistantState.count,
              maxReplies,
              tenantName: appliedTenantConfig.name,
              contextArea: typeof flowContext.area === "string" ? flowContext.area : null,
              contextServico: typeof flowContext.servico === "string" ? flowContext.servico : null,
              contextIntent: typeof flowContext.intent === "string" ? flowContext.intent : null,
            });
            replyText = buildSafeResponse(risk, assistantTenantContext);
            aiAssistantResponded = true;
            aiParticipationOutboundAuthority = "guardrail_safe_reply";
            await applyAiMemoryUpdate({
              topic: risk,
              stage: "clarification",
              goal: "collect_safe_context",
              guardrailRisk: risk,
              source: "guardrail",
            });
            updatedConversation = {
              ...updatedConversation,
              answers: {
                ...(updatedConversation.answers ?? {}),
                aiAssistant: {
                  count: assistantState.count,
                  lastRespondedAt: new Date().toISOString(),
                  lastMessageId: message.messageId,
                },
              },
            };
            await logAiAssistantEvent("ai.guardrail.responded", {
              risk,
              latency_ms: Date.now() - start,
              count: assistantState.count,
              maxReplies,
              countConsumed: false,
            });
          } else if (assistantState.count >= maxReplies) {
            await logAiAssistantEvent("ai.orchestrator.skipped", { reason: "assistant_limit_reached" });
            await logAiAssistantEvent("ai.assistant.limit_reached", {
              count: assistantState.count,
              maxReplies,
            });
            await applyAssistantLimitFallback("educational_question");
          } else {
            await logAiAssistantEvent("ai.orchestrator.invoked", {
              count: assistantState.count,
              maxReplies,
            });
            await logAiAssistantEvent("ai.assistant.invoked", {
              count: assistantState.count,
              maxReplies,
            });
            if (updatedConversation.answers?.aiMemory) {
              await logAiMemoryEvent("ai.memory.used", {
                source: "orchestrator",
                topicCount: updatedConversation.answers.aiMemory.lastTopics?.length ?? 0,
                factKeys: Object.keys(updatedConversation.answers.aiMemory.facts ?? {}),
                hasSummary: Boolean(updatedConversation.answers.aiMemory.summary),
              });
            }
            const assistantInput = {
              brain: agentBrain,
              text: message.text,
              tenant: {
                name: appliedTenantConfig.name ?? tenantClientKey,
                defaultLanguage: appliedTenantConfig.defaultLanguage ?? tenantDefaultLanguage,
                aiBusinessContext,
                aiAssistantSystemPrompt: appliedTenantConfig.aiAssistantSystemPrompt,
                aiAssistantAllowedTopics: appliedTenantConfig.aiAssistantAllowedTopics,
                aiAssistantBlockedTerms: appliedTenantConfig.aiAssistantBlockedTerms,
              },
              state: updatedConversation,
              nowIso: new Date().toISOString(),
              preclassifiedEducationalIntent: educationalIntent,
            };
            const aiReply = await (getWebhookControllerTestHooks()?.generateControlledAssistantReply ?? generateControlledAssistantReply)(assistantInput);
            if (aiReply.ok) {
              const resolvedAction = resolveOrchestratorAction(
                aiReply.output,
                env.WHATSAPP_DEFAULT_REPLY
              );
              aiAssistantResponded = resolvedAction.shouldSend;
              aiParticipationOutboundAuthority = resolvedAction.shouldSend
                ? "controlled_orchestrator_reply"
                : null;
              await logAiAssistantEvent("ai.orchestrator.validated", {
                stage: aiReply.output.stage,
                goal: aiReply.output.goal,
                nextAction: aiReply.output.next_action,
                confidence: aiReply.output.confidence,
                handoffRecommended: aiReply.output.handoff_recommended,
              });
              await logAiAssistantEvent("ai.orchestrator.next_action", {
                nextAction: aiReply.output.next_action,
                resolvedAction: resolvedAction.action,
                shouldSend: resolvedAction.shouldSend,
                ignoredAction: resolvedAction.ignoredAction ?? null,
              });
              if (resolvedAction.action === "ask_question") {
                await logAiAssistantEvent("ai.orchestrator.question_sent", {
                  nextAction: aiReply.output.next_action,
                  confidence: aiReply.output.confidence,
                });
              } else if (resolvedAction.action === "fallback_menu") {
                await logAiAssistantEvent("ai.orchestrator.fallback_menu", {
                  nextAction: aiReply.output.next_action,
                  confidence: aiReply.output.confidence,
                });
              } else if (resolvedAction.action === "no_reply") {
                await logAiAssistantEvent("ai.orchestrator.no_reply", {
                  reason: resolvedAction.reason,
                  confidence: aiReply.output.confidence,
                });
              } else if (resolvedAction.ignoredAction) {
                await logAiAssistantEvent("ai.orchestrator.action_ignored", {
                  ignoredAction: resolvedAction.ignoredAction,
                  resolvedAction: resolvedAction.action,
                  reason: "handoff_actions_disabled_in_60b",
                });
              }
              if (resolvedAction.shouldSend) {
                replyText = resolvedAction.text;
              }
              const previousAiOrchestrator = updatedConversation.answers?.aiOrchestrator;
              const previousHandoffSignals = previousAiOrchestrator?.handoffSignals ?? {};
              let nextHandoffSignals = previousHandoffSignals;
              let nextHandoffPrompt = previousAiOrchestrator?.handoffPrompt;
              let nextPendingOffer = previousAiOrchestrator?.pendingOffer;
              let nextActivePrompt = previousAiOrchestrator?.activePrompt;
              if (aiReply.output.handoff_recommended) {
                const scoreResult = calculateHandoffScore({
                  output: aiReply.output,
                  previousMissingInformation: previousAiOrchestrator?.missingInformation,
                  explicitHumanRequest:
                    aiReply.output.next_action === "handoff_recommend" ||
                    aiReply.output.next_action === "handoff_force",
                  assistantLimitReached: assistantState.count + 1 >= maxReplies,
                });
                const eligibility = canEvaluateHandoffRecommendation({
                  state: updatedConversation,
                  duplicateMessage: assistantState.lastMessageId === message.messageId,
                  windowOpen: isWindowOpen(updatedConversation, Date.now()),
                  tenantAiEnabled:
                    env.AI_ASSISTANT_ENABLED &&
                    env.WHATSAPP_AI_ENABLED &&
                    appliedTenantConfig.aiAssistantEnabled === true,
                  tenantFallbackToHandoff:
                    appliedTenantConfig.aiAssistantFallbackToHandoff === true,
                });
                const allowed = eligibility.ok && scoreResult.allowed;
                const deniedReason = eligibility.ok
                  ? "score_below_threshold"
                  : eligibility.reason;
                const lastReason = allowed
                  ? (scoreResult.primaryReason ?? "threshold_reached")
                  : deniedReason;
                const shouldPrompt = shouldSendHandoffConfirmationPrompt({
                  allowed,
                  state: updatedConversation,
                  messageId: message.messageId,
                });
                nextHandoffSignals = {
                  count: (previousHandoffSignals.count ?? 0) + 1,
                  lastReason,
                  lastRecommendedAt: new Date().toISOString(),
                  guardrailCount: previousHandoffSignals.guardrailCount ?? 0,
                  lowConfidenceCount:
                    (previousHandoffSignals.lowConfidenceCount ?? 0) +
                    (aiReply.output.confidence < 0.6 ? 1 : 0),
                };
                await logAiAssistantEvent("ai.orchestrator.handoff_recommended", {
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                  reasons: scoreResult.reasons,
                  primaryReason: scoreResult.primaryReason,
                  confidence: aiReply.output.confidence,
                  nextAction: aiReply.output.next_action,
                  eligibility: eligibility.ok ? "allowed_to_evaluate" : eligibility.reason,
                });
                await logAiAssistantEvent("ai.orchestrator.handoff_reason", {
                  reason: lastReason,
                  score: scoreResult.score,
                  threshold: scoreResult.threshold,
                  reasons: scoreResult.reasons,
                });
                if (allowed) {
                  await logAiAssistantEvent("ai.orchestrator.handoff_threshold_reached", {
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                    reasons: scoreResult.reasons,
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_allowed", {
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                    reasons: scoreResult.reasons,
                    mode: updatedConversation.mode ?? "BOT",
                    handoffStatus: updatedConversation.handoff.status,
                  });
                  if (shouldPrompt) {
                    const promptCreatedAt = new Date().toISOString();
                    const promptText = buildHandoffConfirmationPrompt({
                      context: assistantTenantContext,
                    });
                    replyText = promptText;
                    aiAssistantResponded = true;
                    nextHandoffPrompt = {
                      prompted: true,
                      promptedAt: promptCreatedAt,
                      messageId: message.messageId,
                      reason: lastReason,
                      score: scoreResult.score,
                      awaitingConfirmation: true,
                    };
                    nextPendingOffer = {
                      type: "handoff",
                      promptedAt: promptCreatedAt,
                      messageId: message.messageId,
                      retryCount: 0,
                    };
                    nextActivePrompt = {
                      type: "handoff_confirmation",
                      expected: "yes_no",
                      createdAt: promptCreatedAt,
                      messageId: message.messageId,
                      retryCount: 0,
                    };
                    await logAiAssistantEvent("ai.turn.pending_offer.created", {
                      type: "handoff",
                      source: "orchestrator",
                      reason: lastReason,
                    });
                    await logAiAssistantEvent("ai.orchestrator.handoff_prompt.sent", {
                      reason: lastReason,
                      score: scoreResult.score,
                      threshold: scoreResult.threshold,
                      promptType: "confirmation",
                    });
                    await logAiAssistantEvent(
                      "ai.orchestrator.handoff_prompt.awaiting_confirmation",
                      {
                        reason: lastReason,
                        score: scoreResult.score,
                        messageId: message.messageId,
                      }
                    );
                  } else {
                    await logAiAssistantEvent("ai.orchestrator.handoff_prompt.skipped", {
                      reason:
                        previousAiOrchestrator?.handoffPrompt?.awaitingConfirmation === true
                          ? "already_awaiting_confirmation"
                          : "not_allowed",
                      score: scoreResult.score,
                      threshold: scoreResult.threshold,
                    });
                  }
                } else {
                  await logAiAssistantEvent("ai.orchestrator.handoff_denied", {
                    reason: deniedReason,
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                    reasons: scoreResult.reasons,
                    eligibility: eligibility.ok ? "allowed_to_evaluate" : eligibility.reason,
                    mode: updatedConversation.mode ?? "BOT",
                    handoffStatus: updatedConversation.handoff.status,
                  });
                  await logAiAssistantEvent("ai.orchestrator.handoff_prompt.skipped", {
                    reason: deniedReason,
                    score: scoreResult.score,
                    threshold: scoreResult.threshold,
                  });
                }
              }
              await applyAiMemoryUpdate({
                topic: educationalIntent.topic ?? aiReply.output.goal ?? aiReply.output.stage,
                stage: aiReply.output.stage,
                goal: aiReply.output.goal,
                leadTemp: aiReply.output.lead_temp,
                priority: aiReply.output.priority,
                wantsHuman: nextHandoffPrompt?.awaitingConfirmation === true,
                handoffRecommended: aiReply.output.handoff_recommended,
                source: "orchestrator",
              });
              const crmEnrichment = enrichCrmFromOrchestrator({
                state: updatedConversation,
                output: aiReply.output,
                topic: educationalIntent.topic ?? null,
                nowIso: new Date().toISOString(),
              });
              updatedConversation = crmEnrichment.state;
              if (crmEnrichment.enriched) {
                await logAiAssistantEvent("ai.crm.enriched", {
                  source: "orchestrator",
                  changedFields: crmEnrichment.changedFields,
                  addedTags: crmEnrichment.addedTags,
                  confidence: aiReply.output.confidence,
                });
                if (crmEnrichment.addedTags.length) {
                  await logAiAssistantEvent("ai.crm.tag_added", {
                    tags: crmEnrichment.addedTags,
                  });
                }
                if (crmEnrichment.priorityUpdated) {
                  await logAiAssistantEvent("ai.crm.priority_updated", {
                    leadTemp: aiReply.output.lead_temp,
                    priority: aiReply.output.priority,
                  });
                }
              } else {
                await logAiAssistantEvent("ai.crm.enrichment_skipped", {
                  reason: crmEnrichment.skippedReason ?? "no_changes",
                  confidence: aiReply.output.confidence,
                });
              }
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiAssistant: {
                    count: resolvedAction.shouldSend
                      ? assistantState.count + 1
                      : assistantState.count,
                    lastRespondedAt: resolvedAction.shouldSend
                      ? new Date().toISOString()
                      : assistantState.lastRespondedAt,
                    lastMessageId: message.messageId,
                  },
                  aiOrchestrator: {
                    stage: aiReply.output.stage,
                    goal: aiReply.output.goal,
                    missingInformation: aiReply.output.missing_information,
                    lastAction: aiReply.output.next_action,
                    lastConfidence: aiReply.output.confidence,
                    handoffRecommended: aiReply.output.handoff_recommended,
                    lastMessageId: message.messageId,
                    lastQuestion: resolvedAction.lastQuestion,
                    lastNextActionAt: new Date().toISOString(),
                    handoffSignals: nextHandoffSignals,
                    handoffPrompt: nextHandoffPrompt,
                    pendingOffer: nextPendingOffer,
                    activePrompt: nextActivePrompt,
                  },
                },
              };
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                stage: aiReply.output.stage,
                goal: aiReply.output.goal,
                nextAction: aiReply.output.next_action,
                resolvedAction: resolvedAction.action,
                confidence: aiReply.output.confidence,
                handoffRecommended: aiReply.output.handoff_recommended,
              });
              if (resolvedAction.shouldSend) {
                await logAiAssistantEvent("ai.assistant.responded", {
                  model: aiReply.model ?? null,
                  latency_ms: Date.now() - start,
                  count: assistantState.count + 1,
                  maxReplies,
                });
              } else {
                aiOrchestratorNoReply = true;
                if (tenantClientId && aiParticipationAuthority.conversationId) {
                  await getWebhookControllerTestHooks()?.beforeAiNoReplyStatePersistence?.({ clientId: tenantClientId, waId: normalizedFrom, conversationId: aiParticipationAuthority.conversationId, cycleId: aiParticipationAuthority.cycle.cycleId });
                }
                updatedConversation = await upsertConversationSafe(updatedConversation);
                const committedCycle = getActiveServiceCycle(updatedConversation);
                const committedOrchestrator = updatedConversation.answers?.aiOrchestrator;
                if (
                  committedCycle?.cycleId === aiParticipationAuthority.cycle.cycleId &&
                  committedOrchestrator?.lastMessageId === message.messageId &&
                  committedOrchestrator.lastAction === aiReply.output.next_action
                ) {
                  await persistCommittedAiParticipation("orchestrator_state_committed");
                }
              }
            } else {
              await logAiAssistantEvent("ai.orchestrator.rejected", { reason: aiReply.reason });
              await logAiAssistantEvent("ai.assistant.skipped", { reason: aiReply.reason });
              const fallbackTopic =
                educationalIntent.topic ?? resolveContextualContinuationTopic(updatedConversation);
              replyText = fallbackTopic
                ? buildContextualContinuationReply(fallbackTopic)
                : buildAssistantFallbackGuidance(assistantTenantContext);
              aiAssistantResponded = true;
              const nowIso = new Date().toISOString();
              updatedConversation = {
                ...updatedConversation,
                answers: {
                  ...(updatedConversation.answers ?? {}),
                  aiAssistant: {
                    count: assistantState.count + 1,
                    lastRespondedAt: nowIso,
                    lastMessageId: message.messageId,
                    lastFallbackType: assistantState.lastFallbackType,
                    lastFallbackAt: assistantState.lastFallbackAt,
                    fallbackCount: assistantState.fallbackCount,
                  },
                  aiOrchestrator: {
                    ...(updatedConversation.answers?.aiOrchestrator ?? {}),
                    stage: "clarification",
                    goal: "identify_need",
                    missingInformation:
                      updatedConversation.answers?.aiOrchestrator?.missingInformation ?? [],
                    lastAction: "fallback_menu",
                    lastConfidence: 0,
                    handoffRecommended: false,
                    lastMessageId: message.messageId,
                    lastQuestion: null,
                    lastContinuationTopic: fallbackTopic ?? null,
                    lastNextActionAt: nowIso,
                  },
                },
              };
              await logAiAssistantEvent("ai.assistant.fallback_used", {
                reason: "orchestrator_rejected",
                rejectionReason: aiReply.reason,
                hasTopic: Boolean(fallbackTopic),
              });
              await logAiAssistantEvent("ai.orchestrator.state_updated", {
                source: "orchestrator_rejected_fallback",
                stage: "clarification",
                goal: "identify_need",
                nextAction: "fallback_menu",
                resolvedAction: "generic_guidance",
                confidence: 0,
                handoffRecommended: false,
              });
              await logAiAssistantEvent("ai.assistant.responded", {
                source: "orchestrator_rejected_fallback",
                latency_ms: Date.now() - start,
                count: assistantState.count + 1,
                maxReplies,
              });
            }
          }
        }
      } catch (error) {
        logger.error({
          event: "ai.assistant.failed",
          message: (error as Error).message,
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        await persistEventSafe(
          "ai.assistant.failed",
          {
            action: "ai.assistant.failed",
            clientId: tenantClientId || null,
            clientKey: tenantClientKey || null,
            reason: "generation_failed",
          } as Prisma.InputJsonValue,
          normalizedFrom,
          message.messageId
        );
      }
    }

    if (noAutomationReplyConfigured && !aiAssistantResponded) {
      if (aiOrchestratorNoReply) {
        logger.info({
          event: "reply.skipped",
          waId: maskNumber(normalizedFrom),
          reason: "ai_orchestrator_no_reply",
          route: meta?.route,
          method: meta?.method,
          requestId: meta?.requestId,
        });
        continue;
      }
      updatedConversation = await routeConversationToHumanQueue(updatedConversation, {
        reason: "no_automation_reply_configured",
        timestamp: message.timestamp,
        messageId: message.messageId,
        toE164: inboundProviderWaId,
        allowlistHit,
        receivedMedia: isWhatsAppInboundMediaMessage(message.type),
        guard: inboundGuard,
      });
      logger.info({
        event: "reply.skipped",
        waId: maskNumber(normalizedFrom),
        reason: "no_automation_reply_configured",
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
      continue;
    }

    logger.info({
      event: "reply.sending",
      messageId: message.messageId,
      replyType,
      to: maskNumber(message.from),
      toResolved: maskNumber(toForReply),
      route: meta?.route,
      method: meta?.method,
      requestId: meta?.requestId,
    });

    const markLogicalProviderIoBoundary = async () => {
      if (!tenantClientId || !logicalClaimForProcessing?.claimed || !logicalClaimForProcessing.key || logicalProviderIoStarted) return;
      const providerIoFence = await markHybridInboundProviderIoStarted({
        prisma,
        clientId: tenantClientId,
        senderWaIdCanonical: logicalSenderWaIdCanonical,
        provider: "meta",
        providerMessageId: message.messageId,
        requestId: meta?.requestId ?? `meta-inbound:${message.messageId}`,
      });
      if (!providerIoFence.marked && providerIoFence.reason !== "already_marked") {
        throw new Error(`hybrid_inbound_provider_io_fence_denied:${providerIoFence.reason}`);
      }
      logicalProviderIoStarted = true;
    };

    const result = await (
      replyType === "template"
        ? sendReactiveTemplateMessage({
            toE164: toForReply,
            waId: normalizedFrom,
            messageId: message.messageId,
            templateName: decision.templateName ?? env.WHATSAPP_OUT_OF_WINDOW_TEMPLATE,
            templateLanguage: decision.templateLanguage ?? "pt_BR",
            guard: inboundGuard,
            beforeProviderIo: markLogicalProviderIoBoundary,
          })
        : sendPassiveOutboundText({
            runtimeWriteToken: updatedConversation.runtimeWriteToken,
            toE164: toForReply,
            waId: normalizedFrom,
            intent: updatedConversation.intent,
            messageId: message.messageId,
            replyText,
            guard: inboundGuard,
            inboxVisibility: chatbotFlowResult.managementInteraction?.outboundKind
              ? "management_only"
              : undefined,
            inboxInteractionKind: chatbotFlowResult.managementInteraction?.outboundKind ?? null,
            beforeProviderIo: markLogicalProviderIoBoundary,
          })
    );
    if (result.ok) {
      await storage.updateMessage(message.messageId, {
        status: "replied",
        repliedAt: new Date().toISOString(),
        replyType,
      });
      await persistOutboundConversation(updatedConversation, result.messageId);
      await persistCommittedAiParticipation("outbound_text_sent");
      if (departmentChoiceRuntimeCommitted) await persistCommittedDepartmentChoices();
      logger.info({
        event: "reply.sent",
        messageId: message.messageId,
        replyType,
        status: result.status,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
    } else {
      const windowDenied =
        result.errorBody === "window_closed" ||
        result.errorBody === "window_invalid" ||
        result.errorBody === "window_unavailable";
      if (windowDenied && replyType === "text") {
        await rollbackChatbotReplyProgressIfNeeded(result.errorBody ?? "window_denied", updatedConversation);
      }
      logger.error({
        event: "reply.error",
        messageId: message.messageId,
        replyType,
        status: result.status,
        errorBody: result.errorBody,
        route: meta?.route,
        method: meta?.method,
        requestId: meta?.requestId,
      });
    }
        } catch (error) {
          await markLogicalProcessingFailedRetryable(
            error instanceof Prisma.PrismaClientKnownRequestError
              ? error.code
              : error instanceof Error
                ? error.name
                : "unknown_error"
          );
          throw error;
        } finally {
          if (!logicalProcessingFailed) {
            await markLogicalProcessingCompleted();
          }
          releaseConversationMutex();
        }
      }
    }
  );
}

function maskNumber(number: string) {
  const tail = number.slice(-6);
  return `***${tail}`;
}

function normalizeHandoffConfirmationText(text: string | null | undefined) {
  const normalized = String(text ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!normalized) return "invalid" as const;
  const positiveTerms = [
    "sim",
    "quero",
    "pode",
    "pode encaminhar",
    "ok",
    "claro",
    "atendimento humano",
    "falar com atendente",
    "quero falar com atendente",
  ];
  const negativeTerms = [
    "nao",
    "nao quero",
    "nao quero que direcione",
    "nao precisa",
    "agora nao",
    "depois",
    "continuar aqui",
  ];
  if (negativeTerms.some((term) => normalized === term || normalized.includes(term))) {
    return "declined" as const;
  }
  if (positiveTerms.some((term) => normalized === term || normalized.includes(term))) {
    return "accepted" as const;
  }
  return "invalid" as const;
}

function replyOffersHumanHandoff(text: string | null | undefined) {
  const normalized = String(text ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!normalized) return false;
  return [
    /posso\s+(te\s+)?(encaminhar|direcionar)/,
    /posso\s+(encaminhar|direcionar)\s+voce/,
    /(encaminhar|direcionar)\s+(para|pra)\s+(a\s+)?(equipe|pessoa|atendente|consultor|vendedor|vendedora)/,
    /falar\s+com\s+(uma\s+)?(pessoa|atendente|consultor|vendedor|vendedora)/,
    /pessoa\s+da\s+equipe/,
  ].some((pattern) => pattern.test(normalized));
}

function isUsefulTextForAiContinuation(text: string | null | undefined) {
  const normalized = String(text ?? "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s?]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!normalized) return false;
  const shortAckOrNegation = [
    "sim",
    "sim quero",
    "quero",
    "pode",
    "ok",
    "claro",
    "nao",
    "nao quero",
    "depois",
    "agora nao",
  ];
  if (shortAckOrNegation.some((term) => normalized === term)) return false;
  if (normalized.length < 12) return false;
  return /[a-z]/.test(normalized);
}

function renderQuotaBlockedText(
  template: string,
  vars: Record<string, string | number | null | undefined>
) {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => {
    const value = vars[key];
    return value === null || value === undefined ? "" : String(value);
  });
}

function parseLeadFields(text: string) {
  const rawText = text.trim().slice(0, 500);
  const lines = rawText.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  const lower = rawText.toLowerCase();

  const nameMatch = rawText.match(/nome\\s*[:\\-]\\s*(.+)/i);
  const cityMatch = rawText.match(/cidade\\s*[:\\-]\\s*(.+)/i);
  const serviceMatch = rawText.match(/servi[cç]o\\s*[:\\-]\\s*(.+)/i);

  const name = nameMatch?.[1]?.trim() || (lines.length > 0 ? lines[0] : undefined);
  const city = cityMatch?.[1]?.trim();

  let serviceType = serviceMatch?.[1]?.trim();
  if (!serviceType) {
    if (/(tr[áa]fego)/i.test(lower)) serviceType = "Tráfego";
    else if (/(site|website)/i.test(lower)) serviceType = "Site";
    else if (/(whatsapp)/i.test(lower)) serviceType = "WhatsApp";
    else if (/(social media|m[ií]dias? sociais?)/i.test(lower)) serviceType = "Social Media";
  }

  return { name, city, serviceType, rawText };
}

function normalizeLite(text: string) {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function mapMessageType(type: string): MessageType {
  if (type === "text") return MessageType.TEXT;
  if (type === "image") return MessageType.IMAGE;
  if (type === "audio") return MessageType.AUDIO;
  if (type === "video") return MessageType.VIDEO;
  if (type === "document") return MessageType.DOCUMENT;
  if (type === "location") return MessageType.LOCATION;
  if (type === "template") return MessageType.TEMPLATE;
  return MessageType.UNKNOWN;
}

function isWhatsAppInboundMediaMessage(type?: string | null): boolean {
  const normalized = (type ?? "").trim().toLowerCase();
  return ["image", "audio", "video", "document", "sticker"].includes(normalized);
}

async function isInboundMediaBlockedByPolicy(params: {
  clientId: string;
  waId: string;
  messageId: string;
  type: string | null | undefined;
  requestId?: string | null;
}) {
  const kind = (params.type ?? "").trim().toLowerCase();
  if (!isWhatsappMediaKind(kind)) return false;
  const policy = await resolveWhatsappMediaPolicy({
    prisma: getPrisma(),
    clientId: params.clientId,
  });
  if (isWhatsappMediaAllowed(policy.policy, "inbound", kind)) return false;
  await persistEvent({
    clientId: params.clientId,
    waId: params.waId,
    messageId: params.messageId,
    requestId: `${params.requestId ?? "webhook"}:${params.messageId}:media-policy`,
    eventName: "whatsapp.media_policy.blocked",
    payloadJson: {
      direction: "inbound",
      provider: "meta",
      channel: "whatsapp",
      mediaKind: kind,
      source: "webhook",
    },
  });
  logger.info({
    event: "whatsapp.media_policy.blocked",
    direction: "inbound",
    provider: "meta",
    waId: maskNumber(params.waId),
    mediaKind: kind,
    requestId: params.requestId,
  });
  return true;
}

function buildRealtimeMessageDownloadPath(waId: string, messageId: string) {
  return `/app/conversation/${encodeURIComponent(waId)}/messages/${encodeURIComponent(messageId)}/media`;
}

function parseDebugCloseWindowCommand(text: string | null): { waId: string } | null {
  if (!text) return null;
  const trimmed = text.trim();
  const match = trimmed.match(/^#debug\s+closewindow\s+([0-9]+)$/i);
  if (!match) return null;
  return { waId: match[1] ?? "" };
}

function getMonthRangeUtc(now = new Date()) {
  const year = now.getUTCFullYear();
  const month = now.getUTCMonth();
  const from = new Date(Date.UTC(year, month, 1, 0, 0, 0, 0));
  const to = new Date(Date.UTC(year, month + 1, 1, 0, 0, 0, 0));
  const period = `${year}-${String(month + 1).padStart(2, "0")}`;
  return { period, from, to };
}
