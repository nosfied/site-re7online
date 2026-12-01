import type { Prisma, PrismaClient } from "@prisma/client";
import { resolveWebSessionAlertEmails } from "../config/tenantOperationalConfig.js";
import { logger } from "../logger/logger.js";
import {
  canonicalMailDeliveryError,
  isCanonicalMailConfigured,
  resolveCanonicalMailSmtpSecure,
  sanitizeMailDeliveryError,
  sendCanonicalMail,
} from "../mail/canonicalMail.js";
import type { WebSessionDisconnectInfo } from "./webSessionLifecycle.js";

export const WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS = 3 * 60 * 1000;
export const WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS = 3;
const WEB_SESSION_DISCONNECT_ALERT_RETRY_DELAYS_MS = [1_000, 5_000];

export type WebSessionDisconnectAlertClass = "recoverable" | "terminal_qr";

const ALERT_INCIDENT_EVENTS = [
  "web_session.disconnect_alert.claimed",
  "web_session.disconnect_alert.attempt",
  "web_session.disconnect_alert.sent",
  "web_session.disconnect_alert.failed",
  "web_session.disconnect_alert.failed_retryable",
  "web_session.disconnect_alert.failed_terminal",
  "web_session.disconnect_alert.delivery_ambiguous",
  "web_session.disconnect_alert.retry_exhausted",
  "web_session.disconnect_alert.skipped",
  "web_session.disconnect_alert.canceled",
];

const ALERT_DEDUPE_EVENTS = [
  "web_session.disconnect_alert.sent",
  "web_session.disconnect_alert.failed_terminal",
  "web_session.disconnect_alert.delivery_ambiguous",
  "web_session.disconnect_alert.retry_exhausted",
  "web_session.disconnect_alert.skipped",
  "web_session.disconnect_alert.canceled",
];

const ALERT_ATTEMPT_OUTCOME_EVENTS = [
  "web_session.disconnect_alert.sent",
  "web_session.disconnect_alert.failed_retryable",
  "web_session.disconnect_alert.failed_terminal",
  "web_session.disconnect_alert.delivery_ambiguous",
  "web_session.disconnect_alert.retry_exhausted",
  "web_session.disconnect_alert.canceled",
];

type WebSessionDisconnectAlertSender = (message: {
  to: string[];
  subject: string;
  text: string;
  html: string;
}) => Promise<void>;

let senderOverride: WebSessionDisconnectAlertSender | null = null;
let retryDelayOverride: ((delayMs: number) => Promise<void>) | null = null;

export function setWebSessionDisconnectAlertSenderForTests(sender: WebSessionDisconnectAlertSender | null) {
  senderOverride = sender;
}

export function setWebSessionDisconnectAlertRetryDelayForTests(delay: ((delayMs: number) => Promise<void>) | null) {
  retryDelayOverride = delay;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function escapeHtml(value: string) {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function isSmtpConfigured() {
  return isCanonicalMailConfigured();
}

export function resolveWebSessionDisconnectAlertSmtpSecure(port: number) {
  return resolveCanonicalMailSmtpSecure(port);
}

function maskChannelAccountId(value: string) {
  const digits = value.replace(/\D/g, "");
  return digits.length >= 4 ? `****${digits.slice(-4)}` : "****";
}

function sanitizeReason(value: unknown) {
  if (typeof value !== "string") return null;
  return value.trim().replace(/[^a-zA-Z0-9_.:-]/g, "_").slice(0, 80) || null;
}

function sanitizeOperationalError(error: unknown) {
  return sanitizeMailDeliveryError(error).slice(0, 160);
}

function classifyAlertDeliveryError(error: unknown): "retryable_proven" | "terminal" | "ambiguous" {
  const message = sanitizeOperationalError(error).toLowerCase();
  if (
    message.includes("smtp_not_configured") ||
    message.includes("invalid recipient") ||
    message.includes("recipient rejected") ||
    message.includes("authentication") ||
    message.includes("invalid login") ||
    message.includes("535") ||
    message.includes("550") ||
    message.includes("551") ||
    message.includes("553") ||
    message.includes("554")
  ) {
    return "terminal";
  }
  if (
    message.includes("greeting never received") ||
    message.includes("econnrefused") ||
    message.includes("eai_again")
  ) {
    return "retryable_proven";
  }
  // A timeout/socket failure can occur after the remote SMTP server accepted
  // DATA.  Retrying that result could duplicate the alert, so it remains an
  // explicit ambiguous terminal result instead of spending another attempt.
  return "ambiguous";
}

function waitBeforeAlertRetry(delayMs: number) {
  if (retryDelayOverride) return retryDelayOverride(delayMs);
  return new Promise<void>((resolve) => setTimeout(resolve, delayMs));
}

function buildFingerprint(params: { clientId: string; channelAccountId: string }) {
  return `web_session_disconnect:${params.clientId}:${params.channelAccountId}`;
}

function isUniqueEventConflict(error: unknown) {
  return isRecord(error) && error.code === "P2002";
}

function readAlertFingerprint(payload: unknown) {
  return isRecord(payload) && typeof payload.fingerprint === "string" ? payload.fingerprint : null;
}

function readIncidentGeneration(payload: unknown) {
  if (!isRecord(payload)) return null;
  if (typeof payload.incidentGeneration === "string") return payload.incidentGeneration;
  return typeof payload.detectedAt === "string" ? payload.detectedAt : null;
}

function readAlertClass(payload: unknown): WebSessionDisconnectAlertClass | null {
  if (!isRecord(payload)) return null;
  if (payload.alertClass === "recoverable" || payload.alertClass === "terminal_qr") {
    return payload.alertClass;
  }
  // Historical events predate alertClass. Their recorded state/classification
  // is sufficient to preserve the original logical alert without reopening it.
  return payload.observedState === "QR_REQUIRED" || payload.classification === "qr_required"
    ? "terminal_qr"
    : "recoverable";
}

function readAttempt(payload: unknown) {
  if (!isRecord(payload) || typeof payload.attempt !== "number") return null;
  return Number.isInteger(payload.attempt) && payload.attempt > 0 ? payload.attempt : null;
}

async function listAlertEvents(params: {
  prisma: PrismaClient;
  clientId: string;
  fingerprint: string;
  eventNames: string[];
}) {
  return params.prisma.event.findMany({
    where: {
      clientId: params.clientId,
      eventName: { in: params.eventNames },
      payloadJson: { path: ["fingerprint"], equals: params.fingerprint },
    },
    orderBy: { createdAt: "desc" },
    select: { id: true, eventName: true, createdAt: true, payloadJson: true },
  });
}

async function latestAlertEvent(params: {
  prisma: PrismaClient;
  clientId: string;
  fingerprint: string;
  eventNames: string[];
}) {
  const events = await listAlertEvents(params);
  // Keep the application check for compatibility with historical/mocked
  // consumers, but the PostgreSQL JSON predicate now selects the account
  // authority before ordering. Other accounts can no longer evict it at 25.
  return events.find((event) => readAlertFingerprint(event.payloadJson) === params.fingerprint) ?? null;
}

async function resolveWebSessionDisconnectAlertRecipients(params: {
  prisma: PrismaClient;
  clientId: string;
}) {
  const resolved = await resolveWebSessionAlertEmails({
    prisma: params.prisma,
    clientId: params.clientId,
  });
  return resolved.emails;
}

export function buildWebSessionDisconnectAlertEmail(params: {
  tenantName: string;
  clientKey: string;
  channelAccountId: string;
  observedState: string;
  detectedAt: string;
  disconnectInfo: Pick<WebSessionDisconnectInfo, "statusCode" | "reasonCode" | "classification">;
  reconnectStatus: "em andamento" | "falhou" | "nao disponivel";
}) {
  const subject = `[Converta] Canal WhatsApp desconectado — ${params.clientKey}`;
  const reason = sanitizeReason(params.disconnectInfo.reasonCode) ?? "unknown";
  const rows = [
    ["Tenant", params.tenantName || params.clientKey],
    ["Canal", `WhatsApp Web Session ${maskChannelAccountId(params.channelAccountId)}`],
    ["Estado", params.observedState],
    ["Horario detectado", params.detectedAt],
    ["Disconnect reason", reason],
    ["Raw status", params.disconnectInfo.statusCode === null ? "n/a" : String(params.disconnectInfo.statusCode)],
    ["Classificacao", params.disconnectInfo.classification],
    ["Reconnect automatico", params.reconnectStatus],
  ];
  const text = [
    `Tenant: ${rows[0][1]}`,
    `Canal: ${rows[1][1]}`,
    `Estado: ${params.observedState}`,
    `Horario detectado: ${params.detectedAt}`,
    `Ultimo disconnect reason: ${reason}`,
    `Raw status: ${params.disconnectInfo.statusCode === null ? "n/a" : params.disconnectInfo.statusCode}`,
    `Classificacao: ${params.disconnectInfo.classification}`,
    `Reconnect automatico: ${params.reconnectStatus}`,
    "",
    "Acao recomendada: acesse o painel do tenant e, se o estado for QR_REQUIRED, faca o pareamento por QR.",
    "",
    "E-mail automatico. Nao contem QR, credenciais, tokens ou conteudo de mensagens.",
  ].join("\n");
  const htmlRows = rows
    .map(([label, value]) => `<tr><td style="padding:6px 10px;color:#475569;">${escapeHtml(label)}</td><td style="padding:6px 10px;font-weight:700;">${escapeHtml(value)}</td></tr>`)
    .join("");
  const html = `<!doctype html><html lang="pt-BR"><body style="font-family:Arial,Helvetica,sans-serif;color:#10203b;background:#f8fafc;padding:24px;"><h2 style="margin:0 0 12px;">Canal WhatsApp desconectado</h2><table>${htmlRows}</table><p>Acao recomendada: acesse o painel do tenant e, se o estado for QR_REQUIRED, faca o pareamento por QR.</p><p style="color:#64748b;font-size:12px;">E-mail automatico. Nao contem QR, credenciais, tokens ou conteudo de mensagens.</p></body></html>`;
  return { subject, text, html };
}

async function defaultSender(message: { to: string[]; subject: string; text: string; html: string }) {
  const result = await sendCanonicalMail({ message });
  if (result.status !== "DELIVERED") throw canonicalMailDeliveryError(result);
}

async function recordAlertEvent(params: {
  prisma: PrismaClient;
  clientId: string;
  eventName: string;
  requestId: string;
  payloadJson: Prisma.InputJsonValue;
}) {
  await params.prisma.event.create({
    data: {
      clientId: params.clientId,
      requestId: params.requestId,
      eventName: params.eventName,
      payloadJson: params.payloadJson,
    },
  });
}

export async function closeWebSessionDisconnectAlertIncident(params: {
  prisma: PrismaClient;
  clientId: string;
  channelAccountId: string;
  observedState: string;
  detectedAt?: string;
}) {
  const fingerprint = buildFingerprint(params);
  const latestAttempt = await latestAlertEvent({
    prisma: params.prisma,
    clientId: params.clientId,
    fingerprint,
    eventNames: ALERT_INCIDENT_EVENTS,
  });
  if (!latestAttempt) return { closed: false as const, reason: "no_open_incident" as const };
  const incidentGeneration = readIncidentGeneration(latestAttempt.payloadJson);
  if (!incidentGeneration) return { closed: false as const, reason: "no_open_incident" as const };
  const closeEvents = await listAlertEvents({
    prisma: params.prisma,
    clientId: params.clientId,
    fingerprint,
    eventNames: ["web_session.disconnect_alert.closed"],
  });
  const latestClose = closeEvents.find(
    (event) => readIncidentGeneration(event.payloadJson) === incidentGeneration
  ) ?? null;
  if (latestClose && latestClose.createdAt >= latestAttempt.createdAt) {
    return { closed: false as const, reason: "already_closed" as const };
  }
  await recordAlertEvent({
    prisma: params.prisma,
    clientId: params.clientId,
    eventName: "web_session.disconnect_alert.closed",
    requestId: `web-session-alert:${params.channelAccountId}:closed:${incidentGeneration}`,
    payloadJson: {
      fingerprint,
      incidentGeneration,
      channel: "whatsapp",
      provider: "web_session",
      channelAccountId: params.channelAccountId,
      observedState: params.observedState,
      detectedAt: params.detectedAt ?? new Date().toISOString(),
    },
  });
  return { closed: true as const };
}

export async function notifyWebSessionDisconnectAlert(params: {
  prisma: PrismaClient;
  clientId: string;
  clientKey: string;
  tenantName: string;
  channelAccountId: string;
  observedState: string;
  disconnectInfo: Pick<WebSessionDisconnectInfo, "statusCode" | "reasonCode" | "classification">;
  reconnectStatus: "em andamento" | "falhou" | "nao disponivel";
  detectedAt?: string;
  incidentGeneration?: string;
  revalidateBeforeAttempt?: () => Promise<boolean>;
}) {
  const fingerprint = buildFingerprint(params);
  const incidentEvents = await listAlertEvents({
    prisma: params.prisma,
    clientId: params.clientId,
    fingerprint,
    eventNames: [...ALERT_INCIDENT_EVENTS, "web_session.disconnect_alert.closed"],
  });
  const latestIncident = incidentEvents.find((event) => ALERT_INCIDENT_EVENTS.includes(event.eventName)) ?? null;
  const latestClose = incidentEvents.find((event) => event.eventName === "web_session.disconnect_alert.closed") ?? null;
  const observedAt = new Date().toISOString();
  const alertClass: WebSessionDisconnectAlertClass =
    params.observedState === "QR_REQUIRED" || params.disconnectInfo.classification === "qr_required"
      ? "terminal_qr"
      : "recoverable";
  // Recoverable incidents supply the persisted lifecycle generation. Terminal
  // worker alerts reuse the last still-open generation so repeated callbacks do
  // not manufacture incidents from wall-clock time.
  const incidentGeneration = params.incidentGeneration ?? params.detectedAt ?? (
    latestIncident && (!latestClose || latestIncident.createdAt > latestClose.createdAt)
      ? readIncidentGeneration(latestIncident.payloadJson)
      : null
  ) ?? `${observedAt}:${latestClose?.id ?? "initial"}`;
  const generationClose = incidentEvents.find(
    (event) => event.eventName === "web_session.disconnect_alert.closed" &&
      readIncidentGeneration(event.payloadJson) === incidentGeneration
  );
  const latestOpenGeneration = latestIncident &&
    (!latestClose || latestIncident.createdAt > latestClose.createdAt)
    ? readIncidentGeneration(latestIncident.payloadJson)
    : null;
  if (generationClose || (params.incidentGeneration && latestOpenGeneration &&
      latestOpenGeneration !== incidentGeneration)) {
    return { sent: false as const, reason: "incident_no_longer_current" as const };
  }
  const generationEvents = incidentEvents.filter(
    (event) => readIncidentGeneration(event.payloadJson) === incidentGeneration &&
      readAlertClass(event.payloadJson) === alertClass
  );
  const terminal = generationEvents.find((event) => ALERT_DEDUPE_EVENTS.includes(event.eventName));
  if (terminal) return { sent: false as const, reason: "deduped" as const };

  const attemptEvents = generationEvents.filter(
    (event) => event.eventName === "web_session.disconnect_alert.attempt"
  );
  const outcomeEvents = generationEvents.filter(
    (event) => ALERT_ATTEMPT_OUTCOME_EVENTS.includes(event.eventName)
  );
  const highestAttempt = attemptEvents.reduce((highest, event) => Math.max(highest, readAttempt(event.payloadJson) ?? 0), 0);
  if (highestAttempt > 0) {
    const hasOutcome = outcomeEvents.some((event) => readAttempt(event.payloadJson) === highestAttempt);
    if (!hasOutcome) {
      // SMTP admission was durably recorded, but its result was not. It may
      // have been accepted remotely; fail closed rather than resend.
      return { sent: false as const, reason: "email_delivery_ambiguous" as const };
    }
  }

  const detectedAt = params.detectedAt ?? observedAt;
  const basePayload = {
    fingerprint,
    incidentGeneration,
    alertClass,
    channel: "whatsapp",
    provider: "web_session",
    channelAccountId: params.channelAccountId,
    observedState: params.observedState,
    rawStatusCode: params.disconnectInfo.statusCode,
    reasonCode: sanitizeReason(params.disconnectInfo.reasonCode),
    classification: params.disconnectInfo.classification,
    reconnectStatus: params.reconnectStatus,
    detectedAt,
    recipientCount: 0,
  };

  // A claim is only ownership metadata. It is deliberately recoverable and is
  // never accepted as proof that SMTP began or completed.
  const claimRequestId = `web-session-alert:${params.channelAccountId}:${alertClass}:claim:${incidentGeneration}`;
  if (!generationEvents.some((event) => event.eventName === "web_session.disconnect_alert.claimed")) {
    try {
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.claimed",
        requestId: claimRequestId,
        payloadJson: basePayload,
      });
    } catch (error) {
      if (!isUniqueEventConflict(error)) throw error;
    }
  }

  const recipients = await resolveWebSessionDisconnectAlertRecipients({
    prisma: params.prisma,
    clientId: params.clientId,
  });
  const deliveryPayload = { ...basePayload, recipientCount: recipients.length };
  if (recipients.length === 0) {
    await recordAlertEvent({
      prisma: params.prisma,
      clientId: params.clientId,
      eventName: "web_session.disconnect_alert.skipped",
      requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:skipped:${incidentGeneration}`,
      payloadJson: { ...deliveryPayload, reason: "no_web_session_alert_emails" },
    });
    return { sent: false as const, reason: "no_recipients" as const };
  }

  const message = buildWebSessionDisconnectAlertEmail({
    tenantName: params.tenantName,
    clientKey: params.clientKey,
    channelAccountId: params.channelAccountId,
    observedState: params.observedState,
    detectedAt,
    disconnectInfo: params.disconnectInfo,
    reconnectStatus: params.reconnectStatus,
  });

  let attempt = highestAttempt + 1;
  while (attempt <= WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS) {
    if (params.revalidateBeforeAttempt && !(await params.revalidateBeforeAttempt())) {
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.canceled",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:canceled:${incidentGeneration}`,
        payloadJson: { ...deliveryPayload, attempt, reason: "incident_no_longer_current" },
      }).catch((error) => {
        if (!isUniqueEventConflict(error)) throw error;
      });
      return { sent: false as const, reason: "incident_no_longer_current" as const };
    }

    try {
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.attempt",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:attempt:${attempt}:${incidentGeneration}`,
        payloadJson: { ...deliveryPayload, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
      });
    } catch (error) {
      if (isUniqueEventConflict(error)) {
        return { sent: false as const, reason: "email_delivery_ambiguous" as const };
      }
      throw error;
    }
    // Reopen the durable generation after SMTP admission and recipient
    // resolution. If recovery/admin disable/replacement won the race, pair the
    // reserved attempt with a cancellation before invoking the transport.
    if (params.revalidateBeforeAttempt && !(await params.revalidateBeforeAttempt())) {
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.canceled",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:canceled:${incidentGeneration}`,
        payloadJson: { ...deliveryPayload, attempt, reason: "incident_no_longer_current" },
      });
      return { sent: false as const, reason: "incident_no_longer_current" as const };
    }
    try {
      await (senderOverride ?? defaultSender)({ to: recipients, ...message });
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.sent",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:sent:${incidentGeneration}`,
        payloadJson: { ...deliveryPayload, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
      });
      return { sent: true as const, recipients: recipients.length, attempts: attempt };
    } catch (error) {
      const reason = sanitizeOperationalError(error);
      const classification = classifyAlertDeliveryError(error);
      logger.warn({
        event: classification === "retryable_proven"
          ? "web_session.disconnect_alert.email_failed_retryable"
          : classification === "terminal"
            ? "web_session.disconnect_alert.email_failed_terminal"
            : "web_session.disconnect_alert.email_delivery_ambiguous",
        clientId: params.clientId,
        reason,
        attempt,
        maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS,
      });
      if (classification === "terminal") {
        await recordAlertEvent({
          prisma: params.prisma,
          clientId: params.clientId,
          eventName: "web_session.disconnect_alert.failed_terminal",
          requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:failed-terminal:${incidentGeneration}`,
          payloadJson: { ...deliveryPayload, reason, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
        }).catch((eventError) => {
          logger.warn({
            event: "web_session.disconnect_alert.event_failed",
            clientId: params.clientId,
            reason: eventError instanceof Error ? eventError.message.slice(0, 160) : "unknown_error",
          });
        });
        return { sent: false as const, reason: "email_failed_terminal" as const };
      }
      if (classification === "ambiguous") {
        await recordAlertEvent({
          prisma: params.prisma,
          clientId: params.clientId,
          eventName: "web_session.disconnect_alert.delivery_ambiguous",
          requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:ambiguous:${incidentGeneration}`,
          payloadJson: { ...deliveryPayload, reason, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
        });
        return { sent: false as const, reason: "email_delivery_ambiguous" as const };
      }
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.failed_retryable",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:failed-retryable:${attempt}:${incidentGeneration}`,
        payloadJson: { ...deliveryPayload, reason, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
      });
      if (attempt >= WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS) {
        await recordAlertEvent({
          prisma: params.prisma,
          clientId: params.clientId,
          eventName: "web_session.disconnect_alert.retry_exhausted",
          requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:retry-exhausted:${incidentGeneration}`,
          payloadJson: { ...deliveryPayload, reason, attempt, maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS },
        });
        return { sent: false as const, reason: "email_retry_exhausted" as const };
      }
      const retryDelayMs = WEB_SESSION_DISCONNECT_ALERT_RETRY_DELAYS_MS[attempt - 1] ?? 5_000;
      await recordAlertEvent({
        prisma: params.prisma,
        clientId: params.clientId,
        eventName: "web_session.disconnect_alert.retry_scheduled",
        requestId: `web-session-alert:${params.channelAccountId}:${alertClass}:retry:${attempt + 1}:${incidentGeneration}`,
        payloadJson: {
          ...deliveryPayload,
          reason,
          attempt,
          nextAttempt: attempt + 1,
          maxAttempts: WEB_SESSION_DISCONNECT_ALERT_MAX_ATTEMPTS,
          retryDelayMs,
        },
      });
      await waitBeforeAlertRetry(retryDelayMs);
      attempt += 1;
    }
  }
  return { sent: false as const, reason: "email_retry_exhausted" as const };
}
