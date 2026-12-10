/* eslint-disable @typescript-eslint/no-explicit-any */
import { canonicalizeBrazilWaId } from "../utils/waid.js";

const DAY_MS = 24 * 60 * 60 * 1000;
const MONEY_SCALE = 10_000_000n;

type JsonRecord = Record<string, unknown>;

export type ContractualMeasurementConfig = {
  schemaVersion: 1;
  timezone: string;
  rollingEffectiveMonth: string;
  evidenceCompleteFrom: string;
  currency: string;
  monthlyLicense: string;
  receptiveSessionUnitPrice: string;
  utilityMessageUnitPrice: string;
};

export type ContractualSessionRow = {
  identity: string;
  maskedContact: string;
  sessionStartedAt: string;
  sessionEndsAt: string;
  lastInboundAt: string;
  inboundCount: number;
  providers: string[];
  authority: "historical_fixed_anchor" | "rolling_24h";
};

export type ContractualCampaignRow = {
  campaignId: string;
  campaignName: string;
  template: string;
  category: string | null;
  processed: number;
  sent: number;
  delivered: number;
  read: number;
  failed: number;
  rejected: number;
  blocked: number;
  optOut: number;
  billableDelivered: number;
};

export type ContractualMeasurementReport = {
  ok: true;
  reportType: "contractual_measurement";
  clientId: string;
  tenantKey: string;
  month: string;
  from: string;
  to: string;
  generatedAt: string;
  authority: {
    schemaVersion: 1;
    timezone: string;
    receptionTimestamp: "inbound_message_created_at";
    sessionRule: "historical_fixed_anchor" | "rolling_24h";
    rollingEffectiveMonth: string;
    evidenceCompleteFrom: string;
    channel: "whatsapp";
    contractualEquivalence: "proven";
  };
  receptiveSessions: {
    quantity: number;
    rows: ContractualSessionRow[];
    insufficientIdentityEvidence: number;
  };
  utilityMessages: {
    quantity: number;
    rows: ContractualCampaignRow[];
    insufficientEvidence: number;
    duplicateEvidence: number;
  };
  financial: {
    currency: string;
    monthlyLicense: string;
    receptiveSessionUnitPrice: string;
    receptiveSessionSubtotal: string;
    utilityMessageUnitPrice: string;
    utilityMessageSubtotal: string;
    exactTotal: string;
    roundedTotal: string;
  };
};

function record(value: unknown): JsonRecord {
  return value && typeof value === "object" && !Array.isArray(value) ? value as JsonRecord : {};
}

function text(value: unknown) {
  return typeof value === "string" ? value.trim() : "";
}

function validMonth(value: unknown): value is string {
  return typeof value === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
}

function validDecimal(value: unknown) {
  return typeof value === "string" && /^\d{1,12}(?:\.\d{1,7})?$/.test(value);
}

export function parseContractualMeasurementConfig(value: unknown): ContractualMeasurementConfig | null {
  const source = record(record(value).contractualMeasurement);
  if (
    source.schemaVersion !== 1 ||
    !validMonth(source.rollingEffectiveMonth) ||
    !text(source.timezone) ||
    !text(source.evidenceCompleteFrom) ||
    !Number.isFinite(Date.parse(text(source.evidenceCompleteFrom))) ||
    !text(source.currency) ||
    !validDecimal(source.monthlyLicense) ||
    !validDecimal(source.receptiveSessionUnitPrice) ||
    !validDecimal(source.utilityMessageUnitPrice)
  ) return null;
  try {
    new Intl.DateTimeFormat("en-CA", { timeZone: text(source.timezone) }).format(new Date());
  } catch {
    return null;
  }
  return {
    schemaVersion: 1,
    timezone: text(source.timezone),
    rollingEffectiveMonth: source.rollingEffectiveMonth,
    evidenceCompleteFrom: new Date(text(source.evidenceCompleteFrom)).toISOString(),
    currency: text(source.currency).toUpperCase(),
    monthlyLicense: text(source.monthlyLicense),
    receptiveSessionUnitPrice: text(source.receptiveSessionUnitPrice),
    utilityMessageUnitPrice: text(source.utilityMessageUnitPrice),
  };
}

function zoneParts(date: Date, timeZone: string) {
  const values = Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
  }).formatToParts(date).filter((part) => part.type !== "literal").map((part) => [part.type, Number(part.value)]));
  return values as Record<"year" | "month" | "day" | "hour" | "minute" | "second", number>;
}

function zonedDate(year: number, monthIndex: number, day: number, timeZone: string) {
  const wanted = Date.UTC(year, monthIndex, day, 0, 0, 0);
  let candidate = wanted;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const parts = zoneParts(new Date(candidate), timeZone);
    const represented = Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second);
    candidate += wanted - represented;
  }
  return new Date(candidate);
}

export function contractualMonthRange(month: string, timeZone: string) {
  if (!validMonth(month)) throw new Error("invalid_contractual_month");
  const year = Number(month.slice(0, 4));
  const index = Number(month.slice(5, 7)) - 1;
  return {
    from: zonedDate(year, index, 1, timeZone),
    to: zonedDate(year, index + 1, 1, timeZone),
  };
}

function monthAt(date: Date, timeZone: string) {
  const parts = zoneParts(date, timeZone);
  return `${parts.year}-${String(parts.month).padStart(2, "0")}`;
}

function canonicalIdentity(row: { waId: string; waIdCanonical?: string | null }) {
  return text(row.waIdCanonical) || canonicalizeBrazilWaId(row.waId) || null;
}

function masked(identity: string) {
  const digits = identity.replace(/\D/g, "");
  return digits ? `***${digits.slice(-4)}` : "Anonimizado";
}

function isEligibleInbound(row: { channel?: string | null; provider?: string | null; messageId: string; rawPayload?: unknown }) {
  if ((row.channel ?? "whatsapp") !== "whatsapp") return false;
  if (row.provider !== "meta" && row.provider !== "web_session") return false;
  if (!text(row.messageId)) return false;
  const raw = record(row.rawPayload);
  if (raw.synthetic === true || raw.internal === true || raw.technicalCallback === true) return false;
  if (raw.inboxVisibility === "management_only" &&
      (raw.inboxInteractionKind === "internal_management_note" || raw.inboxInteractionKind === "consent_prompt")) return false;
  return true;
}

function buildSessions(rows: any[], rule: "historical_fixed_anchor" | "rolling_24h", month: string, timeZone: string) {
  const states = new Map<string, ContractualSessionRow>();
  const completed: ContractualSessionRow[] = [];
  let insufficientIdentityEvidence = 0;
  for (const row of rows) {
    if (!isEligibleInbound(row)) continue;
    const identity = canonicalIdentity(row);
    const at = row.createdAt instanceof Date ? row.createdAt : new Date(row.createdAt);
    if (!identity) {
      if (monthAt(at, timeZone) === month) insufficientIdentityEvidence += 1;
      continue;
    }
    const current = states.get(identity);
    const boundary = current
      ? new Date(rule === "rolling_24h" ? current.lastInboundAt : current.sessionStartedAt).getTime() + DAY_MS
      : 0;
    if (!current || at.getTime() >= boundary) {
      if (current) completed.push(current);
      states.set(identity, {
        identity,
        maskedContact: masked(identity),
        sessionStartedAt: at.toISOString(),
        sessionEndsAt: new Date(at.getTime() + DAY_MS).toISOString(),
        lastInboundAt: at.toISOString(),
        inboundCount: 1,
        providers: [row.provider],
        authority: rule,
      });
    } else {
      current.lastInboundAt = at.toISOString();
      current.inboundCount += 1;
      if (!current.providers.includes(row.provider)) current.providers.push(row.provider);
      if (rule === "rolling_24h") current.sessionEndsAt = new Date(at.getTime() + DAY_MS).toISOString();
    }
  }
  completed.push(...states.values());
  return {
    rows: completed.filter((row) => monthAt(new Date(row.sessionStartedAt), timeZone) === month)
      .sort((a, b) => a.sessionStartedAt.localeCompare(b.sessionStartedAt)),
    insufficientIdentityEvidence,
  };
}

function outboundStatus(row: any) {
  const status = text(record(row.rawPayload).metaStatus && record(record(row.rawPayload).metaStatus).lastStatus) || text(row.status);
  return status.toLowerCase();
}

function outboundCategory(row: any, templateCategories: Map<string, string>) {
  const raw = record(row.rawPayload);
  const metaStatus = record(raw.metaStatus);
  const metaUsage = record(raw.metaUsage);
  return (text(metaStatus.pricingCategory) || text(raw.templateCategory) || text(metaUsage.metaCategory) || templateCategories.get(text(row.templateName)) || "").toLowerCase();
}

function campaignIdOf(row: any) {
  const direct = text(record(row.rawPayload).campaignId);
  if (direct) return direct;
  const messageId = text(row.messageId);
  if (!messageId.startsWith("campaign.")) return null;
  const suffix = messageId.slice("campaign.".length);
  const separator = suffix.lastIndexOf(".");
  return separator > 0 ? suffix.slice(0, separator) : null;
}

function parseMoney(value: string) {
  const [whole, fraction = ""] = value.split(".");
  return BigInt(whole) * MONEY_SCALE + BigInt(fraction.padEnd(7, "0"));
}

function moneyText(units: bigint) {
  const whole = units / MONEY_SCALE;
  const fraction = (units % MONEY_SCALE).toString().padStart(7, "0").replace(/0+$/, "");
  return fraction ? `${whole}.${fraction}` : whole.toString();
}

function roundedMoney(units: bigint) {
  const cents = (units * 100n + MONEY_SCALE / 2n) / MONEY_SCALE;
  return `${cents / 100n}.${String(cents % 100n).padStart(2, "0")}`;
}

export async function buildContractualMeasurementReport(params: {
  prisma: any;
  clientId: string;
  tenantKey: string;
  month: string;
  now?: Date;
}): Promise<ContractualMeasurementReport> {
  const operational = await params.prisma.tenantOperationalConfig.findUnique({
    where: { clientId: params.clientId }, select: { config: true },
  });
  const config = parseContractualMeasurementConfig(operational?.config);
  if (!config) throw new Error("contractual_measurement_not_configured");
  const range = contractualMonthRange(params.month, config.timezone);
  const rule = params.month < config.rollingEffectiveMonth ? "historical_fixed_anchor" : "rolling_24h";
  const inboundRows = await params.prisma.inboundMessage.findMany({
    where: { clientId: params.clientId, createdAt: { lt: range.to } },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }],
    select: { id: true, waId: true, waIdCanonical: true, messageId: true, channel: true, provider: true, createdAt: true, rawPayload: true },
  });
  const sessions = buildSessions(inboundRows, rule, params.month, config.timezone);
  const templates = await params.prisma.template.findMany({
    where: { clientId: params.clientId }, select: { name: true, category: true, status: true },
  });
  const templateCategories = new Map<string, string>(templates.filter((item: any) => text(item.status).toLowerCase() === "approved").map((item: any) => [text(item.name), text(item.category).toLowerCase()]));
  const outbounds = await params.prisma.outboundMessage.findMany({
    where: { clientId: params.clientId, type: "TEMPLATE", createdAt: { lt: range.to } },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }],
    select: { id: true, waId: true, waIdCanonical: true, messageId: true, metaMessageId: true, status: true, templateName: true, createdAt: true, rawPayload: true },
  });
  const candidateIds = outbounds.map((row: any) => row.messageId).filter(Boolean);
  const acceptedEvents = candidateIds.length ? await params.prisma.event.findMany({
    where: { clientId: params.clientId, eventName: "campaign.message.provider_accepted", messageId: { in: candidateIds } },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }],
    select: { messageId: true, payloadJson: true, createdAt: true },
  }) : [];
  const acceptedAt = new Map<string, Date>();
  for (const event of acceptedEvents) {
    const value = new Date(text(record(event.payloadJson).acceptedAt) || event.createdAt);
    if (!Number.isNaN(value.getTime()) && event.messageId && !acceptedAt.has(event.messageId)) {
      acceptedAt.set(event.messageId, value);
    }
  }
  const inboundByIdentity = new Map<string, any[]>();
  for (const inbound of inboundRows) {
    if (!isEligibleInbound(inbound)) continue;
    const identity = canonicalIdentity(inbound);
    if (!identity) continue;
    const current = inboundByIdentity.get(identity) ?? [];
    current.push(inbound);
    inboundByIdentity.set(identity, current);
  }
  const campaigns = await params.prisma.campaign.findMany({
    where: { clientId: params.clientId, createdAt: { lt: range.to } },
    select: { id: true, name: true, templateName: true, totalRecipients: true, sentCount: true, blockedCount: true, createdAt: true },
  });
  const campaignById = new Map(campaigns.map((item: any) => [item.id, item]));
  const optOutEvents = await params.prisma.event.findMany({
    where: { clientId: params.clientId, eventName: "campaign.recipient.opt_out_blocked", createdAt: { lt: range.to } },
    orderBy: { createdAt: "asc" },
    select: { waIdCanonical: true, payloadJson: true, createdAt: true },
  });
  const optOutByCampaign = new Map<string, any[]>();
  for (const event of optOutEvents) {
    const campaignId = text(record(event.payloadJson).campaignId);
    if (!campaignId) continue;
    const current = optOutByCampaign.get(campaignId) ?? [];
    current.push(event);
    optOutByCampaign.set(campaignId, current);
  }
  const rowsByCampaign = new Map<string, ContractualCampaignRow>();
  for (const campaign of campaigns) {
    if (campaign.createdAt < range.from || campaign.createdAt >= range.to) continue;
    rowsByCampaign.set(campaign.id, {
      campaignId: campaign.id,
      campaignName: campaign.name,
      template: campaign.templateName,
      category: templateCategories.get(text(campaign.templateName)) || null,
      processed: campaign.totalRecipients,
      sent: 0,
      delivered: 0,
      read: 0,
      failed: 0,
      rejected: 0,
      blocked: campaign.blockedCount,
      optOut: (optOutByCampaign.get(campaign.id) ?? []).length,
      billableDelivered: 0,
    });
  }
  let insufficientEvidence = 0;
  let duplicateEvidence = 0;
  const seenProviderMessages = new Set<string>();
  for (const outbound of outbounds) {
    const campaignId = campaignIdOf(outbound);
    if (!campaignId || !campaignById.has(campaignId)) continue;
    const campaign: any = campaignById.get(campaignId);
    const status = outboundStatus(outbound);
    const raw = record(outbound.rawPayload);
    const source = text(raw.source) || text(record(raw.metaUsage).source);
    const category = outboundCategory(outbound, templateCategories);
    const deliveryAt = new Date(text(record(raw.metaStatus).lastStatusAt) || outbound.createdAt);
    if (Number.isNaN(deliveryAt.getTime()) || monthAt(deliveryAt, config.timezone) !== params.month) continue;
    let summary = rowsByCampaign.get(campaignId);
    if (!summary) {
      summary = { campaignId, campaignName: campaign.name, template: campaign.templateName, category: category || null,
        processed: campaign.totalRecipients, sent: 0, delivered: 0, read: 0, failed: 0, rejected: 0,
        blocked: campaign.blockedCount, optOut: (optOutByCampaign.get(campaignId) ?? []).length, billableDelivered: 0 };
      rowsByCampaign.set(campaignId, summary);
    }
    if (status === "read") summary.read += 1;
    else if (status === "delivered") summary.delivered += 1;
    else if (status === "failed" || status === "failed_before_delivery") {
      summary.failed += 1;
      if (JSON.stringify(record(raw.metaStatus)).toLowerCase().includes("reject")) summary.rejected += 1;
    } else summary.sent += 1;
    if (status !== "delivered" && status !== "read") continue;
    if (category !== "utility" || (source !== "campaign" && source !== "manual_campaign_send") || raw.campaignTestSend === true) continue;
    const providerMessageId = text(outbound.metaMessageId) || text(outbound.messageId);
    if (!providerMessageId || seenProviderMessages.has(providerMessageId)) { duplicateEvidence += 1; continue; }
    seenProviderMessages.add(providerMessageId);
    const identity = canonicalIdentity(outbound);
    const sentAt = acceptedAt.get(outbound.messageId) ?? null;
    if (!identity || !sentAt || sentAt < new Date(config.evidenceCompleteFrom)) { insufficientEvidence += 1; continue; }
    const blockedBeforeSend = (optOutByCampaign.get(campaignId) ?? []).some((event) => {
      const eventIdentity = text(event.waIdCanonical) || text(record(event.payloadJson).waIdCanonical);
      return eventIdentity === identity && event.createdAt <= sentAt;
    });
    if (blockedBeforeSend) continue;
    const priorCandidates = (inboundByIdentity.get(identity) ?? []).filter((item) => item.createdAt < sentAt);
    const prior = priorCandidates[priorCandidates.length - 1];
    if (!prior || sentAt.getTime() - prior.createdAt.getTime() >= DAY_MS) summary.billableDelivered += 1;
  }
  const campaignRows = Array.from(rowsByCampaign.values()).sort((a, b) => a.campaignName.localeCompare(b.campaignName));
  const utilityQuantity = campaignRows.reduce((total, row) => total + row.billableDelivered, 0);
  const license = parseMoney(config.monthlyLicense);
  const receptivePrice = parseMoney(config.receptiveSessionUnitPrice);
  const utilityPrice = parseMoney(config.utilityMessageUnitPrice);
  const receptiveSubtotal = receptivePrice * BigInt(sessions.rows.length);
  const utilitySubtotal = utilityPrice * BigInt(utilityQuantity);
  const exactTotal = license + receptiveSubtotal + utilitySubtotal;
  return {
    ok: true,
    reportType: "contractual_measurement",
    clientId: params.clientId,
    tenantKey: params.tenantKey,
    month: params.month,
    from: range.from.toISOString(),
    to: range.to.toISOString(),
    generatedAt: (params.now ?? new Date()).toISOString(),
    authority: { schemaVersion: 1, timezone: config.timezone, receptionTimestamp: "inbound_message_created_at",
      sessionRule: rule, rollingEffectiveMonth: config.rollingEffectiveMonth,
      evidenceCompleteFrom: config.evidenceCompleteFrom, channel: "whatsapp", contractualEquivalence: "proven" },
    receptiveSessions: { quantity: sessions.rows.length, rows: sessions.rows, insufficientIdentityEvidence: sessions.insufficientIdentityEvidence },
    utilityMessages: { quantity: utilityQuantity, rows: campaignRows, insufficientEvidence, duplicateEvidence },
    financial: { currency: config.currency, monthlyLicense: config.monthlyLicense,
      receptiveSessionUnitPrice: config.receptiveSessionUnitPrice, receptiveSessionSubtotal: moneyText(receptiveSubtotal),
      utilityMessageUnitPrice: config.utilityMessageUnitPrice, utilityMessageSubtotal: moneyText(utilitySubtotal),
      exactTotal: moneyText(exactTotal), roundedTotal: roundedMoney(exactTotal) },
  };
}

export function projectTenantContractualMeasurement(report: ContractualMeasurementReport) {
  return {
    ok: true,
    reportType: report.reportType,
    tenantKey: report.tenantKey,
    month: report.month,
    from: report.from,
    to: report.to,
    generatedAt: report.generatedAt,
    authority: report.authority,
    receptiveSessions: {
      quantity: report.receptiveSessions.quantity,
      insufficientIdentityEvidence: report.receptiveSessions.insufficientIdentityEvidence,
      rows: report.receptiveSessions.rows.map((row) => ({ maskedContact: row.maskedContact,
        sessionStartedAt: row.sessionStartedAt, sessionEndsAt: row.sessionEndsAt, lastInboundAt: row.lastInboundAt,
        inboundCount: row.inboundCount, authority: row.authority })),
    },
    utilityMessages: {
      quantity: report.utilityMessages.quantity,
      insufficientEvidence: report.utilityMessages.insufficientEvidence,
      duplicateEvidence: report.utilityMessages.duplicateEvidence,
      rows: report.utilityMessages.rows.map((row) => ({ campaignName: row.campaignName, template: row.template,
        category: row.category, processed: row.processed, sent: row.sent, delivered: row.delivered, read: row.read,
        failed: row.failed, rejected: row.rejected, blocked: row.blocked, optOut: row.optOut,
        billableDelivered: row.billableDelivered })),
    },
  };
}
