import type { PrismaClient } from "@prisma/client";
import { logger } from "../logger/logger.js";
import { metrics } from "../metrics/internalMetrics.js";
import { evaluateInternalAlerts } from "../metrics/internalAlertManager.js";
import {
  notifyWebSessionDisconnectAlert,
  WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS,
} from "./webSessionDisconnectAlerts.js";
import { readWebSessionLifecycle } from "./webSessionLifecycle.js";

export const WEB_SESSION_AVAILABILITY_MONITOR_INTERVAL_MS = 15_000;
export const WEB_SESSION_RECONNECT_FREQUENCY_THRESHOLD = 3;

type AvailabilityAccount = {
  id: string;
  clientId: string;
  channelAccountId: string;
  metadata: unknown;
  client: { clientKey: string };
};

export type WebSessionAvailabilityObservation = {
  account: AvailabilityAccount;
  incidentStartedAt: string;
  unavailableMs: number;
  reconnectCount: number;
  recurringHandshakeFailure: boolean;
};

function isRecurringHandshakeFailure(errorCode: string | null) {
  if (!errorCode) return false;
  return /(?:405|connection_failure|handshake|wa_web_version)/i.test(errorCode);
}

export function evaluateWebSessionAvailability(
  accounts: AvailabilityAccount[],
  nowMs = Date.now()
) {
  const unavailable: WebSessionAvailabilityObservation[] = [];
  for (const account of accounts) {
    const lifecycle = readWebSessionLifecycle(account.metadata);
    if (lifecycle.desiredState !== "CONNECTED") continue;
    if (lifecycle.observedState === "CONNECTED" || lifecycle.observedState === "DISCONNECTED") continue;
    if (lifecycle.observedState === "QR_REQUIRED") continue;
    if (!lifecycle.disconnectIncidentStartedAt) continue;
    const startedAtMs = Date.parse(lifecycle.disconnectIncidentStartedAt);
    if (!Number.isFinite(startedAtMs)) continue;
    unavailable.push({
      account,
      incidentStartedAt: lifecycle.disconnectIncidentStartedAt,
      unavailableMs: Math.max(0, nowMs - startedAtMs),
      reconnectCount: lifecycle.reconnectCount,
      recurringHandshakeFailure: isRecurringHandshakeFailure(lifecycle.lastErrorCode),
    });
  }
  const due = unavailable.filter(
    (item) => item.unavailableMs >= WEB_SESSION_RECOVERABLE_DISCONNECT_ALERT_GRACE_MS
  );
  return {
    unavailable,
    due,
    tenantCount: new Set(due.map((item) => item.account.clientId)).size,
    excessiveReconnectCount: due.filter(
      (item) => item.reconnectCount >= WEB_SESSION_RECONNECT_FREQUENCY_THRESHOLD
    ).length,
    recurringHandshakeFailureCount: due.filter((item) => item.recurringHandshakeFailure).length,
  };
}

export async function runWebSessionAvailabilityMonitorOnce(params: {
  prisma: PrismaClient;
  nowMs?: number;
}) {
  const accounts = await params.prisma.channelAccount.findMany({
    where: {
      channel: "whatsapp",
      provider: "web_session",
      enabled: true,
      runtimeEnabled: true,
    },
    select: {
      id: true,
      clientId: true,
      channelAccountId: true,
      metadata: true,
      client: { select: { clientKey: true } },
    },
  });
  const evaluation = evaluateWebSessionAvailability(accounts, params.nowMs);

  metrics.gauge("web_session.availability.unavailable", evaluation.unavailable.length, {
    module: "web_session_availability",
    status: evaluation.unavailable.length > 0 ? "degraded" : "ok",
  });
  metrics.gauge("web_session.availability.prolonged", evaluation.due.length, {
    module: "web_session_availability",
    status: evaluation.due.length > 0 ? "degraded" : "ok",
  });
  metrics.gauge("web_session.availability.recurring_handshake_failure", evaluation.recurringHandshakeFailureCount, {
    module: "web_session_availability",
    status: evaluation.recurringHandshakeFailureCount > 0 ? "degraded" : "ok",
  });

  let deliveryFailures = 0;
  for (const item of evaluation.due) {
    try {
      const lifecycle = readWebSessionLifecycle(item.account.metadata);
      const result = await notifyWebSessionDisconnectAlert({
        prisma: params.prisma,
        clientId: item.account.clientId,
        clientKey: item.account.client.clientKey,
        tenantName: item.account.client.clientKey,
        channelAccountId: item.account.channelAccountId,
        observedState: lifecycle.observedState,
        disconnectInfo: {
          statusCode: null,
          reasonCode: lifecycle.lastErrorCode,
          classification: "reconnectable",
        },
        reconnectStatus: "falhou",
        detectedAt: item.incidentStartedAt,
      });
      if (!result.sent && result.reason !== "deduped" && result.reason !== "no_recipients") {
        deliveryFailures += 1;
      }
    } catch (error) {
      deliveryFailures += 1;
      logger.error({
        event: "web_session.availability.alert_failed",
        module: "web_session_availability",
        message: error instanceof Error ? error.message.slice(0, 160) : "unknown_error",
      });
    }
  }

  metrics.gauge("web_session.availability.alert_delivery_failures", deliveryFailures, {
    module: "web_session_availability",
    status: deliveryFailures > 0 ? "error" : "ok",
  });
  if (evaluation.due.length >= 2) {
    logger.warn({
      event: "web_session.availability.collective_degraded",
      module: "web_session_availability",
      affectedAccountCount: evaluation.due.length,
      affectedTenantCount: evaluation.tenantCount,
      excessiveReconnectCount: evaluation.excessiveReconnectCount,
      recurringHandshakeFailureCount: evaluation.recurringHandshakeFailureCount,
      longestUnavailableMs: Math.max(...evaluation.due.map((item) => item.unavailableMs)),
    });
  }
  evaluateInternalAlerts();
  return { ...evaluation, deliveryFailures };
}

export function startWebSessionAvailabilityMonitor(params: {
  prisma: PrismaClient;
  intervalMs?: number;
}) {
  const intervalMs = params.intervalMs ?? WEB_SESSION_AVAILABILITY_MONITOR_INTERVAL_MS;
  let running = false;
  const run = async () => {
    if (running) return;
    running = true;
    try {
      await runWebSessionAvailabilityMonitorOnce({ prisma: params.prisma });
    } catch (error) {
      metrics.counter("web_session.availability.monitor_failures", {
        module: "web_session_availability",
        status: "error",
      });
      logger.error({
        event: "web_session.availability.monitor_failed",
        module: "web_session_availability",
        message: error instanceof Error ? error.message.slice(0, 160) : "unknown_error",
      });
    } finally {
      running = false;
    }
  };
  void run();
  const timer = setInterval(() => void run(), intervalMs);
  timer.unref?.();
  return () => clearInterval(timer);
}
