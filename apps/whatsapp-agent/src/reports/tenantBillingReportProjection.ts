import type { ActiveMessageBillingReport } from "../billing/activeMessageBillingReport.js";
import type { MonthlyReceptiveSessionReport } from "../billing/receptiveSessionReport.js";

export type TenantReceptiveSessionReport = Omit<MonthlyReceptiveSessionReport, "summary" | "rows" | "notes"> & {
  summary: Pick<MonthlyReceptiveSessionReport["summary"], "sessionCount" | "evidenceCount" | "windowHours"> & { channel: "whatsapp"; channelName: "WhatsApp" };
  rows: Array<Pick<MonthlyReceptiveSessionReport["rows"][number], "sessionStartedAt" | "sessionEndsAt" | "maskedContact"> & { channel: "whatsapp"; channelName: "WhatsApp" }>;
  notes: string[];
  contractualAuthority: TenantContractualMeasurementAuthority;
};

export type TenantActiveMessageReport = Omit<ActiveMessageBillingReport, "rows" | "notes"> & {
  rows: Array<Omit<ActiveMessageBillingReport["rows"][number], "campaignId" | "metaEstimatedCostUsd">>;
  notes: string[];
  contractualAuthority: TenantContractualMeasurementAuthority;
};

export type TenantContractualMeasurementAuthority = {
  quantityEvidence: "technical_ledger";
  contractualEquivalence: "not_proven";
  priceAuthority: "not_configured";
};

const UNCONFIGURED_CONTRACTUAL_AUTHORITY: TenantContractualMeasurementAuthority = {
  quantityEvidence: "technical_ledger",
  contractualEquivalence: "not_proven",
  priceAuthority: "not_configured",
};

export function projectTenantReceptiveSessionReport(report: MonthlyReceptiveSessionReport): TenantReceptiveSessionReport {
  return {
    ok: true, reportType: report.reportType, tenantKey: report.tenantKey, tenantName: report.tenantName,
    month: report.month, generatedAt: report.generatedAt, currency: report.currency, unitPrice: report.unitPrice, total: report.total,
    summary: { sessionCount: report.summary.sessionCount, evidenceCount: report.summary.evidenceCount, channel: "whatsapp", channelName: "WhatsApp", windowHours: report.summary.windowHours },
    rows: report.rows.map((row) => ({ sessionStartedAt: row.sessionStartedAt, sessionEndsAt: row.sessionEndsAt, maskedContact: row.maskedContact, channel: "whatsapp", channelName: "WhatsApp" })),
    contractualAuthority: UNCONFIGURED_CONTRACTUAL_AUTHORITY,
    notes: ["Cada linha representa uma evidência técnica de sessão receptiva do canal funcional WhatsApp.", "A equivalência dessa contagem com a medição contratual depende de autoridade contratual específica e permanece não comprovada.", "A distinção técnica de transporte e seus identificadores não integram relatórios gerenciais do tenant.", "Preço contratual ausente permanece não configurado."],
  };
}

export function projectTenantActiveMessageReport(report: ActiveMessageBillingReport): TenantActiveMessageReport {
  return {
    ...report,
    rows: report.rows.map((source) => {
      const row = { ...source } as Partial<typeof source>;
      delete row.campaignId;
      delete row.metaEstimatedCostUsd;
      return row as TenantActiveMessageReport["rows"][number];
    }),
    contractualAuthority: UNCONFIGURED_CONTRACTUAL_AUTHORITY,
    notes: ["A quantidade técnica usa delivery/read confirmado e categoria aplicável.", "A equivalência dessa quantidade com a medição contratual depende de autoridade contratual específica e permanece não comprovada.", "Custos e identificadores internos do provedor não integram relatórios gerenciais do tenant.", "Preço contratual ausente permanece não configurado."],
  };
}

function csvCell(value: string | number | null | undefined) {
  const text = String(value ?? "");
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function buildTenantReceptiveSessionCsv(report: TenantReceptiveSessionReport) {
  const rows: Array<Array<string | number | null>> = [["sessionStartedAt", "sessionEndsAt", "channel", "maskedContact", "quantityEvidence", "contractualEquivalence", "priceAuthority", "unitPrice", "currency"], ...report.rows.map((row) => [row.sessionStartedAt, row.sessionEndsAt, row.channelName, row.maskedContact, report.contractualAuthority.quantityEvidence, report.contractualAuthority.contractualEquivalence, report.contractualAuthority.priceAuthority, report.unitPrice, report.currency])];
  return `${rows.map((row) => row.map(csvCell).join(",")).join("\n")}\n`;
}

export function buildTenantActiveMessageCsv(report: TenantActiveMessageReport) {
  const rows: Array<Array<string | number | null>> = [["campaign", "template", "category", "processed", "sent", "delivered", "read", "failed", "rejected", "blocked", "optOut", "technicalDeliveredEvidence", "quantityEvidence", "contractualEquivalence", "priceAuthority", "unitPrice", "total"], ...report.rows.map((row) => [row.campaignName, row.template, row.category, row.processed, row.sent, row.delivered, row.read, row.failed, row.rejected, row.blocked, row.optOut, row.billableDelivered, report.contractualAuthority.quantityEvidence, report.contractualAuthority.contractualEquivalence, report.contractualAuthority.priceAuthority, row.unitPrice, row.total])];
  return `${rows.map((row) => row.map(csvCell).join(",")).join("\n")}\n`;
}
