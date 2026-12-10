import crypto from "node:crypto";
import type { ActiveMessageBillingReport } from "../billing/activeMessageBillingReport.js";
import type { MonthlyReceptiveSessionReport } from "../billing/receptiveSessionReport.js";
import type { ContractualMeasurementReport } from "../billing/contractualMeasurement.js";
import { canonical } from "../billing/contractualMeasurementAuthority.js";

export type TenantReceptiveSessionReport = Omit<MonthlyReceptiveSessionReport, "summary" | "rows" | "notes" | "currency" | "unitPrice" | "total"> & {
  summary: Pick<MonthlyReceptiveSessionReport["summary"], "sessionCount" | "evidenceCount" | "windowHours"> & { channel: "whatsapp"; channelName: "WhatsApp" };
  rows: Array<Pick<MonthlyReceptiveSessionReport["rows"][number], "sessionStartedAt" | "sessionEndsAt" | "maskedContact"> & { channel: "whatsapp"; channelName: "WhatsApp" }>;
  notes: string[];
  contractualAuthority: TenantContractualMeasurementAuthority;
};

export type TenantActiveMessageReport = Omit<ActiveMessageBillingReport, "rows" | "notes" | "unitPrice" | "currency" | "summary"> & {
  summary: Omit<ActiveMessageBillingReport["summary"], "total">;
  rows: Array<Omit<ActiveMessageBillingReport["rows"][number], "campaignId" | "metaEstimatedCostUsd" | "unitPrice" | "total">>;
  notes: string[];
  contractualAuthority: TenantContractualMeasurementAuthority;
};

export type TenantContractualMeasurementAuthority = {
  quantityEvidence: "technical_ledger" | "contractual_read_model";
  contractualEquivalence: "not_proven" | "proven" | "insufficient";
  competenceState?: "open" | "snapshot" | "closed";
  availability?: "available" | "not_proven" | "evidence_insufficient";
  detailAvailability?: "available" | "historical_detail_unavailable";
  snapshotSha256?: string;
  sessionRule?: "historical_fixed_anchor" | "rolling_24h";
  receptionTimestamp?: "inbound_message_created_at";
};

const UNCONFIGURED_CONTRACTUAL_AUTHORITY: TenantContractualMeasurementAuthority = {
  quantityEvidence: "technical_ledger",
  contractualEquivalence: "not_proven",
};

function canonicalSnapshot(report: ContractualMeasurementReport) {
  const value = { month: report.month, from: report.from, to: report.to,
    authority: report.authority, receptiveSessions: { quantity: report.receptiveSessions.quantity,
      rows: report.receptiveSessions.rows.map((row) => ({ maskedContact: row.maskedContact,
        sessionStartedAt: row.sessionStartedAt, sessionEndsAt: row.sessionEndsAt,
        lastInboundAt: row.lastInboundAt, inboundCount: row.inboundCount, authority: row.authority })) },
    utilityMessages: { quantity: report.utilityMessages.quantity,
      rows: report.utilityMessages.rows.map((row) => ({ campaignName: row.campaignName, template: row.template,
        category: row.category, processed: row.processed, sent: row.sent, delivered: row.delivered,
        read: row.read, failed: row.failed, rejected: row.rejected, blocked: row.blocked,
        optOut: row.optOut, billableDelivered: row.billableDelivered })) } };
  return crypto.createHash("sha256").update(canonical(value)).digest("hex");
}

export function projectTenantReceptiveSessionReport(report: MonthlyReceptiveSessionReport): TenantReceptiveSessionReport {
  return {
    ok: true, reportType: report.reportType, tenantKey: report.tenantKey, tenantName: report.tenantName,
    month: report.month, generatedAt: report.generatedAt,
    summary: { sessionCount: report.summary.sessionCount, evidenceCount: report.summary.evidenceCount, channel: "whatsapp", channelName: "WhatsApp", windowHours: report.summary.windowHours },
    rows: report.rows.map((row) => ({ sessionStartedAt: row.sessionStartedAt, sessionEndsAt: row.sessionEndsAt, maskedContact: row.maskedContact, channel: "whatsapp", channelName: "WhatsApp" })),
    contractualAuthority: UNCONFIGURED_CONTRACTUAL_AUTHORITY,
    notes: ["Cada linha representa uma evidência técnica de sessão receptiva do canal funcional WhatsApp.", "A equivalência dessa contagem com a medição contratual depende de autoridade contratual específica e permanece não comprovada.", "A distinção técnica de transporte e seus identificadores não integram relatórios gerenciais do tenant.", "Preço contratual ausente permanece não configurado."],
  };
}

export function projectTenantActiveMessageReport(report: ActiveMessageBillingReport): TenantActiveMessageReport {
  return {
    ok: true, reportType: report.reportType, month: report.month, from: report.from, to: report.to,
    generatedAt: report.generatedAt,
    rows: report.rows.map((source) => {
      const row = { ...source } as Partial<typeof source>;
      delete row.campaignId;
      delete row.metaEstimatedCostUsd;
      delete row.unitPrice;
      delete row.total;
      return row as TenantActiveMessageReport["rows"][number];
    }),
    summary: { campaigns: report.summary.campaigns, processed: report.summary.processed, sent: report.summary.sent,
      delivered: report.summary.delivered, read: report.summary.read, failed: report.summary.failed,
      rejected: report.summary.rejected, blocked: report.summary.blocked, optOut: report.summary.optOut,
      billableDelivered: report.summary.billableDelivered },
    contractualAuthority: UNCONFIGURED_CONTRACTUAL_AUTHORITY,
    notes: ["A quantidade técnica usa delivery/read confirmado e categoria aplicável.", "A equivalência dessa quantidade com a medição contratual depende de autoridade contratual específica e permanece não comprovada.", "Custos e identificadores internos do provedor não integram relatórios gerenciais do tenant.", "Preço contratual ausente permanece não configurado."],
  };
}

function csvCell(value: string | number | null | undefined) {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function buildTenantReceptiveSessionCsv(report: TenantReceptiveSessionReport) {
  const rows: Array<Array<string | number | null>> = [["rowType", "sessionStartedAt", "sessionEndsAt", "channel", "maskedContact", "contractualSessionQuantity", "quantityEvidence", "contractualEquivalence", "detailAvailability"],
    ...report.rows.map((row) => ["evidence", row.sessionStartedAt, row.sessionEndsAt, row.channelName, row.maskedContact, "", report.contractualAuthority.quantityEvidence, report.contractualAuthority.contractualEquivalence, report.contractualAuthority.detailAvailability ?? "available"]),
    ["consolidated", "", "", "WhatsApp", "", report.summary.sessionCount, report.contractualAuthority.quantityEvidence,
      report.contractualAuthority.contractualEquivalence, report.contractualAuthority.detailAvailability ?? "available"]];
  return `${rows.map((row) => row.map(csvCell).join(",")).join("\n")}\n`;
}

export function buildTenantActiveMessageCsv(report: TenantActiveMessageReport) {
  const rows: Array<Array<string | number | null>> = [["rowType", "campaign", "template", "category", "processed", "sent", "delivered", "read", "failed", "rejected", "blocked", "optOut", "contractualUtilityMessages", "quantityEvidence", "contractualEquivalence"],
    ...report.rows.map((row) => ["campaign", row.campaignName, row.template, row.category, row.processed, row.sent, row.delivered, row.read, row.failed, row.rejected, row.blocked, row.optOut, row.billableDelivered, report.contractualAuthority.quantityEvidence, report.contractualAuthority.contractualEquivalence]),
    ["consolidated", "", "", "", report.summary.processed, report.summary.sent, report.summary.delivered,
      report.summary.read, report.summary.failed, report.summary.rejected, report.summary.blocked, report.summary.optOut,
      report.summary.billableDelivered, report.contractualAuthority.quantityEvidence, report.contractualAuthority.contractualEquivalence]];
  return `${rows.map((row) => row.map(csvCell).join(",")).join("\n")}\n`;
}

export function projectCanonicalReceptiveSessionReport(report: ContractualMeasurementReport): TenantReceptiveSessionReport {
  return {
    ok: true, reportType: "receptive_sessions_monthly", tenantKey: report.tenantKey, tenantName: report.tenantKey,
    month: report.month, generatedAt: report.generatedAt,
    summary: { sessionCount: report.receptiveSessions.quantity, evidenceCount: report.receptiveSessions.rows.length,
      channel: "whatsapp", channelName: "WhatsApp", windowHours: 24 },
    rows: report.receptiveSessions.rows.map((row) => ({ sessionStartedAt: row.sessionStartedAt,
      sessionEndsAt: row.sessionEndsAt, maskedContact: row.maskedContact, channel: "whatsapp", channelName: "WhatsApp" })),
    contractualAuthority: { quantityEvidence: "contractual_read_model",
      contractualEquivalence: report.authority.contractualEquivalence,
      competenceState: report.authority.competenceState,
      availability: report.authority.contractualEquivalence === "proven" ? "available" : "evidence_insufficient",
      detailAvailability: report.authority.competenceState === "closed" && report.receptiveSessions.rows.length === 0
        ? "historical_detail_unavailable" : "available",
      snapshotSha256: canonicalSnapshot(report),
      sessionRule: report.authority.sessionRule, receptionTimestamp: report.authority.receptionTimestamp },
    notes: [report.authority.contractualEquivalence === "proven"
      ? "A quantidade usa a autoridade contratual única do canal lógico WhatsApp."
      : "A apuração possui evidência insuficiente e não constitui quantitativo financeiro definitivo.",
      "A recepção contratual corresponde à primeira persistência legítima e imutável de InboundMessage.createdAt.",
      "Valores financeiros e distinções técnicas de transporte são restritos à administração interna RE7."],
  };
}

export function projectCanonicalActiveMessageReport(report: ContractualMeasurementReport): TenantActiveMessageReport {
  const rows = report.utilityMessages.rows.map((row) => ({ campaignName: row.campaignName, template: row.template,
    category: row.category, firstActivityAt: null, processed: row.processed, sent: row.sent,
    delivered: row.delivered, read: row.read, failed: row.failed, rejected: row.rejected,
    blocked: row.blocked, optOut: row.optOut, billableDelivered: row.billableDelivered }));
  const summary = rows.reduce((acc, row) => ({ campaigns: acc.campaigns + 1, processed: acc.processed + row.processed,
    sent: acc.sent + row.sent, delivered: acc.delivered + row.delivered, read: acc.read + row.read,
    failed: acc.failed + row.failed, rejected: acc.rejected + row.rejected, blocked: acc.blocked + row.blocked,
    optOut: acc.optOut + row.optOut, billableDelivered: acc.billableDelivered + row.billableDelivered }),
    { campaigns: 0, processed: 0, sent: 0, delivered: 0, read: 0, failed: 0, rejected: 0, blocked: 0, optOut: 0, billableDelivered: 0 });
  return { ok: true, reportType: "active_message_billing", month: report.month, from: report.from, to: report.to,
    generatedAt: report.generatedAt, summary, rows,
    contractualAuthority: { quantityEvidence: "contractual_read_model",
      contractualEquivalence: report.authority.contractualEquivalence,
      competenceState: report.authority.competenceState,
      availability: report.authority.contractualEquivalence === "proven" ? "available" : "evidence_insufficient",
      snapshotSha256: canonicalSnapshot(report) },
    notes: [report.authority.contractualEquivalence === "proven"
      ? "Unidades contratuais usam campanha real, template Utility, delivery/read confirmado e janela histórica."
      : "A apuração possui evidência insuficiente e não constitui quantitativo financeiro definitivo.",
      "Valores financeiros e distinções técnicas de transporte são restritos à administração interna RE7."],
  };
}
