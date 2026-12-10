/* eslint-disable @typescript-eslint/no-explicit-any */
import { isAnonymizedMarker } from "../crm/crmWhatsappIdentity.js";
import { readContractualMeasurementConfig, selectContractualPrices,
  type ClosedContractualCompetence, type ContractualMeasurementConfig,
  type ContractualPrices } from "./contractualMeasurementAuthority.js";

const DAY_MS = 86_400_000;
const MONEY_SCALE = 10_000_000n;
type JsonRecord = Record<string, unknown>;
type EvidenceIssue = "identity_insufficient" | "temporal_insufficient" |
  "delivery_evidence_insufficient" | "message_identity_conflict" | "price_authority_missing";

export type ContractualSessionRow = { identity: string; maskedContact: string; sessionStartedAt: string;
  sessionEndsAt: string; lastInboundAt: string; inboundCount: number; providers: string[];
  authority: "historical_fixed_anchor" | "rolling_24h" };
export type ContractualCampaignRow = { campaignId: string; campaignName: string; template: string;
  category: string | null; processed: number; sent: number; delivered: number; read: number;
  failed: number; rejected: number; blocked: number; optOut: number; billableDelivered: number };
type Financial = { currency: string; monthlyLicense: string; receptiveSessionUnitPrice: string;
  receptiveSessionSubtotal: string; utilityMessageUnitPrice: string; utilityMessageSubtotal: string;
  exactTotal: string; roundedTotal: string; priceAuthorityId: string; priceAuthoritySha256: string };

export type ContractualMeasurementReport = {
  ok: true; reportType: "contractual_measurement"; clientId: string; tenantKey: string; month: string;
  from: string; to: string; generatedAt: string; campaignId: string | null;
  authority: { schemaVersion: 2; configurationCompatibility: "schema_2" | "schema_1"; timezone: string;
    receptionTimestamp: "inbound_message_created_at"; deliveryTimestamp: "first_persisted_delivery_or_read_event";
    sessionRule: "historical_fixed_anchor" | "rolling_24h"; rollingEffectiveMonth: string;
    evidenceCompleteFrom: string; channel: "whatsapp"; competenceState: "open" | "snapshot" | "closed";
    contractualEquivalence: "proven" | "insufficient"; evidenceIssues: EvidenceIssue[];
    closureAuthority: null | { authorityId: string; authoritySha256: string; closedAt: string } };
  receptiveSessions: { quantity: number; rows: ContractualSessionRow[]; insufficientIdentityEvidence: number;
    resolvedDuplicateEvidence: number; unresolvedConflictEvidence: number };
  utilityMessages: { quantity: number; rows: ContractualCampaignRow[]; insufficientEvidence: number;
    duplicateEvidence: number; noPriorInboundProven: number; insideWindow: number };
  financial: Financial | null;
};

const record = (value: unknown): JsonRecord => value && typeof value === "object" && !Array.isArray(value)
  ? value as JsonRecord : {};
const text = (value: unknown) => typeof value === "string" ? value.trim() : "";
const asDate = (value: unknown) => { const candidate = value instanceof Date ? value : new Date(String(value ?? ""));
  return Number.isNaN(candidate.getTime()) ? null : candidate; };

function zoneParts(value: Date, timeZone: string) {
  return Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone, year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" })
    .formatToParts(value).filter((part) => part.type !== "literal").map((part) => [part.type, Number(part.value)])) as
      Record<"year" | "month" | "day" | "hour" | "minute" | "second", number>;
}
function zonedDate(year: number, monthIndex: number, timeZone: string) {
  const wanted = Date.UTC(year, monthIndex, 1); let candidate = wanted;
  for (let i = 0; i < 3; i += 1) { const p = zoneParts(new Date(candidate), timeZone);
    candidate += wanted - Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second); }
  return new Date(candidate);
}
export function contractualMonthRange(month: string, timeZone: string) {
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) throw new Error("invalid_contractual_month");
  const year = Number(month.slice(0, 4)), index = Number(month.slice(5, 7)) - 1;
  return { from: zonedDate(year, index, timeZone), to: zonedDate(year, index + 1, timeZone) };
}
function monthAt(value: Date, timeZone: string) { const p = zoneParts(value, timeZone);
  return `${p.year}-${String(p.month).padStart(2, "0")}`; }
function identity(row: { waIdCanonical?: string | null }) { const value = text(row.waIdCanonical);
  return value && !isAnonymizedMarker(value) ? value : null; }
function masked(value: string) { const digits = value.replace(/\D/g, ""); return digits ? `***${digits.slice(-4)}` : "Anonimizado"; }
function eligibleInbound(row: any) { const raw = record(row.rawPayload);
  return (row.channel ?? "whatsapp") === "whatsapp" && ["meta", "web_session"].includes(row.provider) &&
    Boolean(text(row.messageId)) && raw.synthetic !== true && raw.internal !== true && raw.technicalCallback !== true &&
    !(raw.inboxVisibility === "management_only" && ["internal_management_note", "consent_prompt"].includes(text(raw.inboxInteractionKind))); }
function logicalInboundKey(row: any) { const raw = record(row.rawPayload);
  const declared = text(raw.logicalMessageId) || text(raw.canonicalMessageId) || text(raw.mirrorOfMessageId);
  if (declared) return `declared:${declared}`;
  const external = text(row.externalMessageId), provider = text(row.provider), account = text(row.channelAccountId);
  return external && provider && account ? `provider:${provider}:${account}:${external}` : `persisted:${text(row.messageId)}`; }

function buildSessions(rows: any[], rule: ContractualSessionRow["authority"], month: string, timeZone: string) {
  const states = new Map<string, ContractualSessionRow>(), completed: ContractualSessionRow[] = [], seen = new Set<string>();
  let insufficientIdentityEvidence = 0, resolvedDuplicateEvidence = 0, unresolvedConflictEvidence = 0;
  for (const row of rows) {
    if (!eligibleInbound(row)) continue;
    const at = asDate(row.createdAt); if (!at) continue;
    const key = identity(row); if (!key) { if (monthAt(at, timeZone) === month) insufficientIdentityEvidence += 1; continue; }
    if (record(row.rawPayload).logicalMessageConflict === true) { if (monthAt(at, timeZone) === month) unresolvedConflictEvidence += 1; continue; }
    const logical = `${key}:${logicalInboundKey(row)}`; if (seen.has(logical)) { resolvedDuplicateEvidence += 1; continue; } seen.add(logical);
    const current = states.get(key);
    const boundary = current ? new Date(rule === "rolling_24h" ? current.lastInboundAt : current.sessionStartedAt).getTime() + DAY_MS : 0;
    if (!current || at.getTime() >= boundary) {
      if (current) completed.push(current);
      states.set(key, { identity: key, maskedContact: masked(key), sessionStartedAt: at.toISOString(),
        sessionEndsAt: new Date(at.getTime() + DAY_MS).toISOString(), lastInboundAt: at.toISOString(),
        inboundCount: 1, providers: [row.provider], authority: rule });
    } else { current.lastInboundAt = at.toISOString(); current.inboundCount += 1;
      if (!current.providers.includes(row.provider)) current.providers.push(row.provider);
      if (rule === "rolling_24h") current.sessionEndsAt = new Date(at.getTime() + DAY_MS).toISOString(); }
  }
  completed.push(...states.values());
  return { rows: completed.filter((row) => monthAt(new Date(row.sessionStartedAt), timeZone) === month)
    .sort((a, b) => a.sessionStartedAt.localeCompare(b.sessionStartedAt)), insufficientIdentityEvidence,
    resolvedDuplicateEvidence, unresolvedConflictEvidence };
}

function campaignIdOf(row: any) { const direct = text(record(row.rawPayload).campaignId); if (direct) return direct;
  const value = text(row.messageId); if (!value.startsWith("campaign.")) return null;
  const suffix = value.slice(9), separator = suffix.lastIndexOf("."); return separator > 0 ? suffix.slice(0, separator) : null; }
function parseMoney(value: string) { const [whole, fraction = ""] = value.split(".");
  return BigInt(whole) * MONEY_SCALE + BigInt(fraction.padEnd(7, "0")); }
function moneyText(units: bigint) { const fraction = (units % MONEY_SCALE).toString().padStart(7, "0").replace(/0+$/, "");
  return fraction ? `${units / MONEY_SCALE}.${fraction}` : (units / MONEY_SCALE).toString(); }
function roundedMoney(units: bigint) { const cents = (units * 100n + MONEY_SCALE / 2n) / MONEY_SCALE;
  return `${cents / 100n}.${String(cents % 100n).padStart(2, "0")}`; }
function financial(prices: ContractualPrices, receptive: number, utility: number): Financial {
  const receptiveSubtotal = parseMoney(prices.receptiveSessionUnitPrice) * BigInt(receptive);
  const utilitySubtotal = parseMoney(prices.utilityMessageUnitPrice) * BigInt(utility);
  const exactTotal = parseMoney(prices.monthlyLicense) + receptiveSubtotal + utilitySubtotal;
  return { currency: prices.currency, monthlyLicense: prices.monthlyLicense,
    receptiveSessionUnitPrice: prices.receptiveSessionUnitPrice, receptiveSessionSubtotal: moneyText(receptiveSubtotal),
    utilityMessageUnitPrice: prices.utilityMessageUnitPrice, utilityMessageSubtotal: moneyText(utilitySubtotal),
    exactTotal: moneyText(exactTotal), roundedTotal: roundedMoney(exactTotal), priceAuthorityId: prices.authorityId,
    priceAuthoritySha256: prices.authoritySha256 };
}
function state(range: { to: Date }, closure: ClosedContractualCompetence | null, now: Date) {
  return closure ? "closed" as const : now < range.to ? "open" as const : "snapshot" as const; }

function deliveryEvidence(events: any[]) {
  const all = events.flatMap((event) => { const payload = record(event.payloadJson);
    const status = text(payload.deliveryStatus || payload.status).toLowerCase();
    if (!["billing.active_message.delivered", "meta.usage.updated"].includes(event.eventName)) return [];
    if (event.eventName === "meta.usage.updated" && !["delivered", "read"].includes(status)) return [];
    const at = asDate(payload.deliveredAt);
    const historicalPayload = event.eventName === "billing.active_message.delivered" && !text(payload.source)
      ? { ...payload, source: "campaign" } : payload;
    return at ? [{ at, status: status === "read" ? "read" : "delivered", payload: historicalPayload, event }] : [];
  }).sort((a, b) => a.at.getTime() - b.at.getTime() || text(a.event.id).localeCompare(text(b.event.id)));
  return all.length ? { first: all[0], latestStatus: all.some((item) => item.status === "read") ? "read" as const : "delivered" as const } : null;
}

export async function buildContractualMeasurementReport(params: { prisma: any; clientId: string; tenantKey: string;
  month: string; campaignId?: string | null; now?: Date }): Promise<ContractualMeasurementReport> {
  const operational = await params.prisma.tenantOperationalConfig.findUnique({ where: { clientId: params.clientId }, select: { config: true } });
  const read = readContractualMeasurementConfig(operational?.config);
  if (read.state === "absent") throw new Error("contractual_measurement_not_configured");
  if (read.state === "invalid") throw new Error(`contractual_measurement_config_invalid:${read.reasons.join(",")}`);
  const config: ContractualMeasurementConfig = read.config, range = contractualMonthRange(params.month, config.timezone);
  const now = params.now ?? new Date(), closure = config.closedCompetencies.find((item) => item.month === params.month) ?? null;
  const rule = closure?.sessionRule ?? (params.month < config.rollingEffectiveMonth ? "historical_fixed_anchor" : "rolling_24h");
  const selectedCampaignId = text(params.campaignId) || null;
  if (closure) return closedReport(params, read.compatibility, config, range, now, closure, selectedCampaignId);

  const inboundRows = await params.prisma.inboundMessage.findMany({ where: { clientId: params.clientId,
    createdAt: { gte: new Date(config.coverage.sessionBoundaryProvenAt), lt: range.to } },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }], select: { id: true, waId: true, waIdCanonical: true,
      messageId: true, externalMessageId: true, channel: true, provider: true, channelAccountId: true,
      createdAt: true, rawPayload: true } });
  const sessions = buildSessions(inboundRows, rule, params.month, config.timezone);
  const campaigns = await params.prisma.campaign.findMany({ where: { clientId: params.clientId,
    ...(selectedCampaignId ? { id: selectedCampaignId } : {}), createdAt: { lt: range.to } },
    select: { id: true, name: true, templateName: true, totalRecipients: true, sentCount: true,
      blockedCount: true, createdAt: true } });
  const campaignById = new Map(campaigns.map((item: any) => [item.id, item]));
  const outbounds = await params.prisma.outboundMessage.findMany({ where: { clientId: params.clientId, type: "TEMPLATE",
    createdAt: { gte: new Date(config.coverage.deliveryEventsCompleteFrom), lt: range.to } },
    orderBy: [{ createdAt: "asc" }, { id: "asc" }], select: { id: true, waId: true, waIdCanonical: true,
      messageId: true, metaMessageId: true, externalMessageId: true, status: true, templateName: true,
      createdAt: true, rawPayload: true } });
  const candidateIds = outbounds.map((row: any) => row.messageId).filter(Boolean);
  const events = candidateIds.length ? await params.prisma.event.findMany({ where: { clientId: params.clientId,
    eventName: { in: ["campaign.message.provider_accepted", "meta.usage.updated", "billing.active_message.delivered"] },
    messageId: { in: candidateIds } }, orderBy: [{ createdAt: "asc" }, { id: "asc" }],
    select: { id: true, messageId: true, requestId: true, eventName: true, payloadJson: true,
      createdAt: true, waIdCanonical: true } }) : [];
  const eventMap = new Map<string, any[]>();
  for (const event of events) { const key = text(event.messageId); if (!key) continue;
    const list = eventMap.get(key) ?? []; list.push(event); eventMap.set(key, list); }
  const accepted = new Map<string, { at: Date; logicalKey: string }>();
  for (const [messageId, list] of eventMap) { const first = list.filter((item) => item.eventName === "campaign.message.provider_accepted")
    .map((event) => ({ event, at: asDate(record(event.payloadJson).acceptedAt) ?? asDate(event.createdAt) }))
    .filter((item): item is { event: any; at: Date } => Boolean(item.at)).sort((a, b) => a.at.getTime() - b.at.getTime())[0];
    if (first) accepted.set(messageId, { at: first.at, logicalKey: text(first.event.requestId) || messageId }); }
  const inboundMap = new Map<string, any[]>();
  for (const inbound of inboundRows) { if (!eligibleInbound(inbound)) continue; const key = identity(inbound); if (!key) continue;
    const list = inboundMap.get(key) ?? []; list.push(inbound); inboundMap.set(key, list); }
  const optOuts = await params.prisma.event.findMany({ where: { clientId: params.clientId,
    eventName: "campaign.recipient.opt_out_blocked", createdAt: { lt: range.to } }, orderBy: { createdAt: "asc" },
    select: { waIdCanonical: true, payloadJson: true, createdAt: true } });
  const rows = new Map<string, ContractualCampaignRow>();
  for (const campaign of campaigns) rows.set(campaign.id, { campaignId: campaign.id, campaignName: campaign.name,
    template: campaign.templateName, category: null, processed: campaign.totalRecipients, sent: 0, delivered: 0,
    read: 0, failed: 0, rejected: 0, blocked: campaign.blockedCount,
    optOut: optOuts.filter((event: any) => text(record(event.payloadJson).campaignId) === campaign.id).length,
    billableDelivered: 0 });
  let insufficientEvidence = 0, duplicateEvidence = 0, noPriorInboundProven = 0, insideWindow = 0;
  const issues = new Set<EvidenceIssue>(), seenProvider = new Set<string>(), seenLogical = new Set<string>();
  for (const outbound of outbounds) {
    const messageEvents = eventMap.get(text(outbound.messageId)) ?? [];
    const delivery = deliveryEvidence(messageEvents);
    if (!delivery) {
      const acceptedRow = accepted.get(text(outbound.messageId));
      const hasUnusableDelivery = messageEvents.some((event) => event.eventName === "billing.active_message.delivered" ||
        (event.eventName === "meta.usage.updated" && ["delivered", "read"].includes(
          text(record(event.payloadJson).deliveryStatus || record(event.payloadJson).status).toLowerCase())));
      if (acceptedRow && monthAt(acceptedRow.at, config.timezone) === params.month && hasUnusableDelivery) {
        insufficientEvidence += 1; issues.add("delivery_evidence_insufficient");
      }
      continue;
    }
    if (monthAt(delivery.first.at, config.timezone) !== params.month) continue;
    const payload = delivery.first.payload;
    const campaignId = text(payload.campaignId) || campaignIdOf(outbound);
    if (!campaignId || !campaignById.has(campaignId)) continue;
    const summary = rows.get(campaignId)!;
    const category = text(payload.templateCategory || payload.metaCategory).toLowerCase();
    const source = text(payload.source), template = text(payload.templateName);
    if (category) summary.category = category; if (template) summary.template = template;
    if (delivery.latestStatus === "read") summary.read += 1; else summary.delivered += 1;
    const raw = record(outbound.rawPayload), usage = record(raw.metaUsage);
    if (raw.campaignTestSend === true || usage.campaignTestSend === true) continue;
    if (category !== "utility" || !["campaign", "manual_campaign_send"].includes(source) || !template) {
      if (!category || !source || !template) { insufficientEvidence += 1; issues.add("delivery_evidence_insufficient"); } continue;
    }
    const acceptedRow = accepted.get(text(outbound.messageId));
    const providerId = text(outbound.metaMessageId) || text(outbound.externalMessageId);
    if (!providerId || !acceptedRow) { insufficientEvidence += 1; issues.add("delivery_evidence_insufficient"); continue; }
    if (seenProvider.has(providerId) || seenLogical.has(acceptedRow.logicalKey)) { duplicateEvidence += 1; continue; }
    seenProvider.add(providerId); seenLogical.add(acceptedRow.logicalKey);
    const canonicalIdentity = identity(outbound);
    if (!canonicalIdentity) { insufficientEvidence += 1; issues.add("identity_insufficient"); continue; }
    if (new Date(config.coverage.inboundCompleteFrom).getTime() > acceptedRow.at.getTime() - DAY_MS) {
      insufficientEvidence += 1; issues.add("temporal_insufficient"); continue;
    }
    if (optOuts.some((event: any) => text(event.waIdCanonical) === canonicalIdentity &&
      text(record(event.payloadJson).campaignId) === campaignId && event.createdAt <= acceptedRow.at)) continue;
    const priorCandidates = (inboundMap.get(canonicalIdentity) ?? []).filter((item) => item.createdAt < acceptedRow.at)
      .sort((a, b) => a.createdAt.getTime() - b.createdAt.getTime());
    const prior = priorCandidates[priorCandidates.length - 1];
    if (!prior) { noPriorInboundProven += 1; summary.billableDelivered += 1; }
    else if (acceptedRow.at.getTime() - prior.createdAt.getTime() >= DAY_MS) summary.billableDelivered += 1;
    else insideWindow += 1;
  }
  if (sessions.insufficientIdentityEvidence) issues.add("identity_insufficient");
  if (sessions.unresolvedConflictEvidence) issues.add("message_identity_conflict");
  if (new Date(config.coverage.sessionBoundaryProvenAt).getTime() > range.from.getTime() - DAY_MS) issues.add("temporal_insufficient");
  const prices = selectContractualPrices(config, params.month); if (!prices) issues.add("price_authority_missing");
  const campaignRows = Array.from(rows.values()).sort((a, b) => a.campaignName.localeCompare(b.campaignName));
  const utility = campaignRows.reduce((total, row) => total + row.billableDelivered, 0);
  const equivalence = issues.size ? "insufficient" as const : "proven" as const;
  return { ok: true, reportType: "contractual_measurement", clientId: params.clientId, tenantKey: params.tenantKey,
    month: params.month, from: range.from.toISOString(), to: range.to.toISOString(), generatedAt: now.toISOString(), campaignId: selectedCampaignId,
    authority: { schemaVersion: 2, configurationCompatibility: read.compatibility, timezone: config.timezone,
      receptionTimestamp: "inbound_message_created_at", deliveryTimestamp: "first_persisted_delivery_or_read_event",
      sessionRule: rule, rollingEffectiveMonth: config.rollingEffectiveMonth,
      evidenceCompleteFrom: config.coverage.inboundCompleteFrom, channel: "whatsapp",
      competenceState: state(range, closure, now), contractualEquivalence: equivalence,
      evidenceIssues: Array.from(issues).sort(), closureAuthority: null },
    receptiveSessions: { quantity: sessions.rows.length, rows: sessions.rows,
      insufficientIdentityEvidence: sessions.insufficientIdentityEvidence,
      resolvedDuplicateEvidence: sessions.resolvedDuplicateEvidence,
      unresolvedConflictEvidence: sessions.unresolvedConflictEvidence },
    utilityMessages: { quantity: utility, rows: campaignRows, insufficientEvidence, duplicateEvidence,
      noPriorInboundProven, insideWindow },
    financial: equivalence === "proven" && prices ? financial(prices, sessions.rows.length, utility) : null };
}

function closedReport(params: { clientId: string; tenantKey: string; month: string }, compatibility: "schema_2" | "schema_1",
  config: ContractualMeasurementConfig, range: { from: Date; to: Date }, now: Date,
  closure: ClosedContractualCompetence, campaignId: string | null): ContractualMeasurementReport {
  const campaignRows = closure.campaignBreakdown.filter((row) => !campaignId || row.campaignId === campaignId);
  const utilityMessages = campaignId
    ? campaignRows.reduce((sum, row) => sum + row.billableDelivered, 0)
    : closure.utilityMessages;
  return { ok: true, reportType: "contractual_measurement", clientId: params.clientId, tenantKey: params.tenantKey,
    month: params.month, from: range.from.toISOString(), to: range.to.toISOString(), generatedAt: now.toISOString(), campaignId,
    authority: { schemaVersion: 2, configurationCompatibility: compatibility, timezone: config.timezone,
      receptionTimestamp: "inbound_message_created_at", deliveryTimestamp: "first_persisted_delivery_or_read_event",
      sessionRule: closure.sessionRule, rollingEffectiveMonth: config.rollingEffectiveMonth,
      evidenceCompleteFrom: config.coverage.inboundCompleteFrom, channel: "whatsapp", competenceState: "closed",
      contractualEquivalence: "proven", evidenceIssues: [], closureAuthority: { authorityId: closure.authorityId,
        authoritySha256: closure.authoritySha256, closedAt: closure.closedAt } },
    receptiveSessions: { quantity: closure.receptiveSessions, rows: [], insufficientIdentityEvidence: 0,
      resolvedDuplicateEvidence: 0, unresolvedConflictEvidence: 0 },
    utilityMessages: { quantity: utilityMessages, rows: campaignRows, insufficientEvidence: 0, duplicateEvidence: 0,
      noPriorInboundProven: 0, insideWindow: 0 },
    financial: campaignId ? null : financial(closure.prices, closure.receptiveSessions, closure.utilityMessages) };
}

export function projectTenantContractualMeasurement(report: ContractualMeasurementReport) {
  return { ok: true, reportType: report.reportType, tenantKey: report.tenantKey, month: report.month,
    from: report.from, to: report.to, generatedAt: report.generatedAt,
    authority: { channel: "whatsapp", competenceState: report.authority.competenceState,
      contractualEquivalence: report.authority.contractualEquivalence,
      availability: report.authority.contractualEquivalence === "proven" ? "available" : "evidence_insufficient" },
    receptiveSessions: { quantity: report.receptiveSessions.quantity,
      insufficientIdentityEvidence: report.receptiveSessions.insufficientIdentityEvidence,
      rows: report.receptiveSessions.rows.map((row) => ({ maskedContact: row.maskedContact,
        sessionStartedAt: row.sessionStartedAt, sessionEndsAt: row.sessionEndsAt,
        lastInboundAt: row.lastInboundAt, inboundCount: row.inboundCount, authority: row.authority })) },
    utilityMessages: { quantity: report.utilityMessages.quantity,
      insufficientEvidence: report.utilityMessages.insufficientEvidence,
      duplicateEvidence: report.utilityMessages.duplicateEvidence,
      rows: report.utilityMessages.rows.map((row) => ({ campaignName: row.campaignName, template: row.template,
        category: row.category, processed: row.processed, sent: row.sent, delivered: row.delivered, read: row.read,
        failed: row.failed, rejected: row.rejected, blocked: row.blocked, optOut: row.optOut,
        billableDelivered: row.billableDelivered })) } };
}
