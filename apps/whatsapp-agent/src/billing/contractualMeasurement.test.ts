/* eslint-disable @typescript-eslint/no-explicit-any */
import assert from "node:assert/strict";
import crypto from "node:crypto";
import test from "node:test";
import { buildContractualMeasurementReport, projectTenantContractualMeasurement } from "./contractualMeasurement.js";
import { contractualClosureAuthoritySha256, contractualPriceAuthoritySha256,
  canonical, readContractualMeasurementConfig } from "./contractualMeasurementAuthority.js";
import { prepareContractualMeasurementConfigAuthorization,
  prepareContractualMeasurementConfigRequest, consumeContractualMeasurementConfigRequest }
  from "./contractualMeasurementConfigStore.js";
import { projectCanonicalActiveMessageReport, projectCanonicalReceptiveSessionReport,
  buildTenantActiveMessageCsv, buildTenantReceptiveSessionCsv } from "../reports/tenantBillingReportProjection.js";

function prices(authorityId: string, effectiveFrom: string, effectiveTo: string | null = null) {
  const value = { authorityId, effectiveFrom, effectiveTo, currency: "BRL", monthlyLicense: "150",
    receptiveSessionUnitPrice: "0.0050", utilityMessageUnitPrice: "0.0444167" };
  return { ...value, authoritySha256: contractualPriceAuthoritySha256(value) };
}
function closure(month: string, receptiveSessions: number, utilityMessages: number) {
  const value = { month, closedAt: `${month}-28T15:00:00.000Z`, authorityId: `closure-${month}`,
    sessionRule: "historical_fixed_anchor" as const, receptiveSessions, utilityMessages,
    campaignBreakdown: [],
    prices: prices(`price-${month}`, month, month) };
  return { ...value, authoritySha256: contractualClosureAuthoritySha256(value) };
}
const config = { contractualMeasurement: { schemaVersion: 2, timezone: "America/Fortaleza",
  rollingEffectiveMonth: "2026-11", coverage: { inboundCompleteFrom: "2026-08-01T03:00:00.000Z",
    sessionBoundaryProvenAt: "2026-08-01T03:00:00.000Z", deliveryEventsCompleteFrom: "2026-08-01T03:00:00.000Z" },
  pricePeriods: [prices("price-rolling", "2026-11")],
  closedCompetencies: [closure("2026-09", 15, 0), closure("2026-10", 208, 0)] } };

function inbound(id: string, identity: string | null, createdAt: string, provider = "meta", rawPayload: Record<string, unknown> = {}, extra: Record<string, unknown> = {}) {
  return { id, waId: identity ?? "anon:removed", waIdCanonical: identity, messageId: `inbound-${id}`,
    externalMessageId: `external-${id}`, channel: "whatsapp", provider, channelAccountId: `${provider}-account`,
    createdAt: new Date(createdAt), rawPayload, ...extra };
}
function accepted(messageId: string, at: string, requestId = `accepted:${messageId}`) {
  return { id: `accepted-${messageId}`, eventName: "campaign.message.provider_accepted", messageId, requestId,
    payloadJson: { acceptedAt: at }, createdAt: new Date(at), waIdCanonical: null };
}
function status(messageId: string, at: string, deliveryStatus: "delivered" | "read", input: Record<string, unknown> = {}) {
  return { id: `${deliveryStatus}-${messageId}-${at}`, eventName: "meta.usage.updated", messageId,
    requestId: `meta:${messageId}:${deliveryStatus}:${at}`, createdAt: new Date(at), waIdCanonical: null,
    payloadJson: { deliveredAt: at, deliveryStatus, campaignId: "campaign-a", source: "campaign",
      metaCategory: "utility", templateName: "cra_utility", ...input } };
}
function outbound(id: string, identity = `558499${id.padStart(7, "0")}`, campaignId = "campaign-a", raw: Record<string, unknown> = {}): any {
  return { id: `out-${id}`, waId: identity, waIdCanonical: identity, messageId: `campaign.${campaignId}.${id}`,
    metaMessageId: `wamid-${id}`, externalMessageId: null, status: "SENT", templateName: "cra_utility",
    createdAt: new Date("2026-11-15T15:00:00.000Z"), rawPayload: { source: "campaign", campaignId,
      metaUsage: { source: "campaign", metaCategory: "utility" }, ...raw } };
}
function campaign(id = "campaign-a") { return { id, name: id, templateName: "cra_utility", totalRecipients: 256,
  sentCount: 256, blockedCount: 0, createdAt: new Date("2026-11-01T03:00:00.000Z") }; }

function matchesEvent(row: any, where: any) {
  if (row.clientId && row.clientId !== where.clientId) return false;
  const eventName = where.eventName;
  if (typeof eventName === "string" && row.eventName !== eventName) return false;
  if (eventName?.in && !eventName.in.includes(row.eventName)) return false;
  if (where.messageId?.in && !where.messageId.in.includes(row.messageId)) return false;
  if (where.createdAt?.gte && row.createdAt < where.createdAt.gte) return false;
  if (where.createdAt?.lt && row.createdAt >= where.createdAt.lt) return false;
  return true;
}
function matchesOutbound(row: any, where: any) {
  if (row.clientId && row.clientId !== where.clientId) return false;
  const range = (candidate: any) => (!candidate.createdAt?.gte || row.createdAt >= candidate.createdAt.gte) &&
    (!candidate.createdAt?.lt || row.createdAt < candidate.createdAt.lt) &&
    (!candidate.messageId?.in || candidate.messageId.in.includes(row.messageId));
  return where.OR ? where.OR.some(range) : range(where);
}
function matchesCampaign(row: any, where: any) {
  if (row.clientId && row.clientId !== where.clientId) return false;
  if (typeof where.id === "string" && row.id !== where.id) return false;
  if (where.id?.in && !where.id.in.includes(row.id)) return false;
  if (where.OR && !where.OR.some((candidate: any) => matchesCampaign(row, candidate))) return false;
  if (where.createdAt?.gte && row.createdAt < where.createdAt.gte) return false;
  if (where.createdAt?.lt && row.createdAt >= where.createdAt.lt) return false;
  return true;
}
function fixture(input: { inbounds?: any[]; outbounds?: any[]; events?: any[]; campaigns?: any[]; config?: unknown }) {
  return {
    tenantOperationalConfig: { findUnique: async () => input.config === null ? null : { config: input.config ?? config } },
    inboundMessage: { findMany: async ({ where }: any) => (input.inbounds ?? []).filter((row) =>
      row.createdAt >= where.createdAt.gte && row.createdAt < where.createdAt.lt).sort((a, b) => a.createdAt - b.createdAt) },
    outboundMessage: { findMany: async ({ where }: any) => (input.outbounds ?? []).filter((row) => matchesOutbound(row, where)) },
    event: { findMany: async ({ where }: any) => (input.events ?? []).filter((row) => matchesEvent(row, where)) },
    campaign: { findMany: async ({ where }: any) => (input.campaigns ?? []).filter((row) => matchesCampaign(row, where)) },
  };
}

function goldenInbounds() {
  const rows: any[] = [];
  for (let i = 0; i < 221; i += 1) rows.push(inbound(`nov-${i}`, `558420${String(i).padStart(7, "0")}`,
    `2026-11-${String((i % 27) + 2).padStart(2, "0")}T12:00:00.000Z`, i % 2 ? "meta" : "web_session"));
  rows.push(inbound("renew", "5584200000000", "2026-11-03T11:00:00.000Z", "meta",
    { inboxVisibility: "management_only", inboxInteractionKind: "consent_invalid" }));
  rows.push(inbound("synthetic", "5584999999999", "2026-11-10T13:00:00.000Z", "meta", { synthetic: true }));
  return rows;
}

test("configuration distinguishes absent, invalid, legacy and authenticated schema 2", () => {
  assert.equal(readContractualMeasurementConfig({}).state, "absent");
  assert.equal(readContractualMeasurementConfig({ contractualMeasurement: { schemaVersion: 2 } }).state, "invalid");
  assert.equal(readContractualMeasurementConfig({ contractualMeasurement: { schemaVersion: 1,
    timezone: "America/Fortaleza", rollingEffectiveMonth: "2026-11", evidenceCompleteFrom: "2026-08-01T03:00:00Z",
    currency: "BRL", monthlyLicense: "150", receptiveSessionUnitPrice: "0.005", utilityMessageUnitPrice: "0.0444167" } }).state, "valid");
  assert.equal(readContractualMeasurementConfig(config).state, "valid");
  const corrupted: any = structuredClone(config); corrupted.contractualMeasurement.pricePeriods[0].monthlyLicense = "151";
  assert.deepEqual(readContractualMeasurementConfig(corrupted).state, "invalid");
});

test("internal config producer binds tenant and current JSON without exposing or replacing unrelated properties", () => {
  const current = { inboxVisibilityPolicy: "shared", chatbot: { enabled: true } };
  const prepared = prepareContractualMeasurementConfigRequest({ clientId: "tenant-a", action: "INITIALIZE", currentConfig: current,
    contractualMeasurement: config.contractualMeasurement as unknown as Record<string, unknown> });
  const authorization = prepareContractualMeasurementConfigAuthorization({ request: prepared.request,
    requestSha256: prepared.sha256, authorizationId: "owner-cra-contract-v1", owner: "Owner da Converta" });
  assert.equal(prepared.request.clientId, "tenant-a");
  assert.equal(authorization.authorization.requestSha256, prepared.sha256);
  assert.notEqual(authorization.sha256, prepared.sha256);
  assert.match(prepared.sha256, /^[a-f0-9]{64}$/);
  assert.equal(prepared.bytes.includes("monthlyLicense"), true);
  assert.deepEqual(current, { inboxVisibilityPolicy: "shared", chatbot: { enabled: true } });
});

test("config consumer requires an external authority, preserves closures and publishes durable readback", async () => {
  let stored: any = { ...structuredClone(config), inboxVisibilityPolicy: "shared" };
  const tx: any = { $queryRaw: async () => [{ id: "config-row" }], tenantOperationalConfig: {
    findUniqueOrThrow: async () => ({ config: stored }),
    update: async ({ data }: any) => { stored = data.config; return { config: stored }; },
  } };
  const prisma: any = { $transaction: async (operation: any) => operation(tx) };
  const prepared = prepareContractualMeasurementConfigRequest({ clientId: "tenant-a", action: "UPDATE_OPEN",
    currentConfig: stored, contractualMeasurement: structuredClone(config.contractualMeasurement) });
  const authorization = prepareContractualMeasurementConfigAuthorization({ request: prepared.request,
    requestSha256: prepared.sha256, authorizationId: "owner-update-open-v1", owner: "Owner da Converta" });
  await assert.rejects(consumeContractualMeasurementConfigRequest({ prisma, request: prepared.request,
    requestSha256: prepared.sha256, authorization: { ...authorization.authorization, clientId: "tenant-b" },
    authorizationSha256: authorization.sha256 }), /authorization_sha256|authorization_binding/);
  const consumed = await consumeContractualMeasurementConfigRequest({ prisma, request: prepared.request,
    requestSha256: prepared.sha256, authorization: authorization.authorization,
    authorizationSha256: authorization.sha256 });
  assert.equal(consumed.ok, true);
  assert.equal(stored.inboxVisibilityPolicy, "shared");
  assert.deepEqual(stored.contractualMeasurement.closedCompetencies, config.contractualMeasurement.closedCompetencies);
  assert.equal(stored.contractualMeasurementConfigReceipts[0].authorizationId, "owner-update-open-v1");

  const withoutClosures = structuredClone(config.contractualMeasurement);
  withoutClosures.closedCompetencies = [];
  const destructive = prepareContractualMeasurementConfigRequest({ clientId: "tenant-a", action: "UPDATE_OPEN",
    currentConfig: stored, contractualMeasurement: withoutClosures });
  const destructiveAuthorization = prepareContractualMeasurementConfigAuthorization({ request: destructive.request,
    requestSha256: destructive.sha256, authorizationId: "owner-update-open-v2", owner: "Owner da Converta" });
  await assert.rejects(consumeContractualMeasurementConfigRequest({ prisma, request: destructive.request,
    requestSha256: destructive.sha256, authorization: destructiveAuthorization.authorization,
    authorizationSha256: destructiveAuthorization.sha256 }), /closed_competence_immutable/);
});

test("authenticated closures preserve September 15 and October 208 independently of late data and current prices", async () => {
  const late = [inbound("late", "5584000000001", "2026-09-30T23:59:00.000Z")];
  const september = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: late }), clientId: "cra", tenantKey: "cra-pr", month: "2026-09" });
  const october = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: late }), clientId: "cra", tenantKey: "cra-pr", month: "2026-10" });
  assert.equal(september.authority.competenceState, "closed"); assert.equal(september.receptiveSessions.quantity, 15);
  assert.equal(october.receptiveSessions.quantity, 208); assert.equal(september.authority.contractualEquivalence, "proven");
  assert.equal(september.financial?.priceAuthorityId, "price-2026-09");
  const filtered = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: late }), clientId: "cra",
    tenantKey: "cra-pr", month: "2026-09", campaignId: "nonexistent" });
  assert.equal(filtered.authority.competenceState, "closed");
  assert.equal(filtered.utilityMessages.quantity, 0);
  assert.equal(filtered.financial, null);
});

test("November golden remains 221/256 and tenant projections contain no finance or transport detail", async () => {
  const outbounds = Array.from({ length: 256 }, (_, i) => outbound(String(i)));
  const events = outbounds.flatMap((row, i) => [accepted(row.messageId, "2026-11-15T15:00:00.000Z"),
    status(row.messageId, "2026-11-15T15:05:00.000Z", i % 2 ? "read" : "delivered")]);
  const report = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: goldenInbounds(), outbounds, events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11",
    now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(report.receptiveSessions.quantity, 221); assert.equal(report.utilityMessages.quantity, 256);
  assert.equal(report.authority.contractualEquivalence, "proven");
  assert.deepEqual(report.financial && { exactTotal: report.financial.exactTotal, roundedTotal: report.financial.roundedTotal },
    { exactTotal: "162.4756752", roundedTotal: "162.48" });
  const tenant = projectTenantContractualMeasurement(report);
  const receptive = projectCanonicalReceptiveSessionReport(report), active = projectCanonicalActiveMessageReport(report);
  assert.equal(receptive.contractualAuthority.snapshotSha256, active.contractualAuthority.snapshotSha256);
  const serialized = JSON.stringify({ tenant, receptive, active });
  const csv = buildTenantReceptiveSessionCsv(receptive) + buildTenantActiveMessageCsv(active);
  assert.match(csv, /consolidated,,,WhatsApp,,221,contractual_read_model,proven,available/);
  for (const forbidden of ["monthlyLicense", "priceAuthority", "exactTotal", "providers", "campaignId", "0.0444167", "162.48"]) {
    assert.equal(serialized.includes(forbidden), false, forbidden); assert.equal(csv.includes(forbidden), false, forbidden);
  }
});

test("first durable delivery fixes competence across later read, duplicates and out-of-order callbacks", async () => {
  const row = outbound("stable");
  row.rawPayload = { ...row.rawPayload, metaStatus: { lastStatus: "read" } };
  const events = [accepted(row.messageId, "2026-12-01T02:50:00.000Z"),
    status(row.messageId, "2026-12-01T04:10:00.000Z", "read"),
    status(row.messageId, "2026-12-01T02:55:00.000Z", "delivered"),
    status(row.messageId, "2026-12-01T02:55:00.000Z", "delivered")];
  const november = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [row], events, campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  const december = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [row], events, campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-12" });
  assert.equal(november.utilityMessages.quantity, 1); assert.equal(november.utilityMessages.rows[0]?.read, 1);
  assert.equal(december.utilityMessages.quantity, 0);
});

test("first qualifying read is authoritative and delivery month may differ from send month", async () => {
  const readOnly = outbound("read-only"), deliveredLater = outbound("delivered-later");
  readOnly.rawPayload = { ...readOnly.rawPayload, metaStatus: { lastStatus: "read" } };
  deliveredLater.rawPayload = { ...deliveredLater.rawPayload, metaStatus: { lastStatus: "delivered" } };
  const events = [accepted(readOnly.messageId, "2026-12-01T04:00:00.000Z"),
    status(readOnly.messageId, "2026-12-01T04:05:00.000Z", "read"),
    accepted(deliveredLater.messageId, "2026-12-01T02:50:00.000Z"),
    status(deliveredLater.messageId, "2026-12-01T04:05:00.000Z", "delivered")];
  const november = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [readOnly, deliveredLater], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  const december = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [readOnly, deliveredLater], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-12" });
  assert.equal(november.utilityMessages.quantity, 0);
  assert.equal(december.utilityMessages.quantity, 2);
  assert.equal(december.utilityMessages.rows[0]?.read, 1);
  assert.equal(december.utilityMessages.rows[0]?.delivered, 1);
});

test("immutable billing delivery is a campaign authority without depending on mutable status", async () => {
  const row = outbound("billing-ledger");
  const delivery = { id: "billing-delivery", eventName: "billing.active_message.delivered", messageId: row.messageId,
    requestId: "billing:active_message:delivered:cra:provider-id", createdAt: new Date("2026-11-15T15:05:00Z"),
    waIdCanonical: row.waIdCanonical, payloadJson: { deliveredAt: "2026-11-15T15:05:00Z", campaignId: "campaign-a",
      providerMessageId: row.metaMessageId, templateCategory: "utility", templateName: "cra_utility" } };
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [row],
    events: [accepted(row.messageId, "2026-11-15T15:00:00Z"), delivery], campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.quantity, 1);
  assert.equal(report.authority.contractualEquivalence, "proven");
});

test("declared cross-provider mirror is one logical inbound while nearby distinct messages remain distinct", async () => {
  const identity = "5584999111111";
  const mirrored = [
    inbound("meta-copy", identity, "2026-11-03T12:00:00.000Z", "meta", { logicalMessageId: "logical-1" }),
    inbound("web-copy", identity, "2026-11-03T12:00:01.000Z", "web_session", { logicalMessageId: "logical-1" }),
    inbound("legitimate", identity, "2026-11-03T12:00:01.000Z", "web_session"),
  ];
  const report = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: mirrored }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.receptiveSessions.quantity, 1);
  assert.equal(report.receptiveSessions.rows[0]?.inboundCount, 2);
  assert.equal(report.receptiveSessions.resolvedDuplicateEvidence, 1);
  assert.equal(report.authority.contractualEquivalence, "proven");
});

test("anonymized and explicitly conflicting identities stop equivalence without phone heuristics", async () => {
  const rows = [inbound("anonymous", null, "2026-11-03T12:00:00.000Z"),
    inbound("conflict", "5584999222222", "2026-11-03T13:00:00.000Z", "meta", { logicalMessageConflict: true })];
  const report = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: rows }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.authority.contractualEquivalence, "insufficient");
  assert.equal(report.financial, null);
  assert.deepEqual(report.authority.evidenceIssues, ["identity_insufficient", "message_identity_conflict"]);
});

test("missing delivery timestamp, identity or temporal coverage stops definitive finance", async () => {
  const row = outbound("gap"); (row as any).waIdCanonical = null;
  const events = [accepted(row.messageId, "2026-11-15T15:00:00Z"), { ...status(row.messageId, "2026-11-15T15:05:00Z", "delivered"),
    payloadJson: { deliveryStatus: "delivered", campaignId: "campaign-a", source: "campaign", metaCategory: "utility" } }];
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [row], events, campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.authority.contractualEquivalence, "insufficient"); assert.equal(report.financial, null);
  assert.ok(report.authority.evidenceIssues.includes("identity_insufficient") ||
    report.authority.evidenceIssues.includes("delivery_evidence_insufficient"));
});

test("logical retries dedupe by producer authority while similar legitimate messages remain distinct", async () => {
  const first = outbound("retry-a"), retry = outbound("retry-b"), distinct = outbound("distinct");
  const shared = "campaign-provider-accepted:campaign-a:7";
  const events = [accepted(first.messageId, "2026-11-15T15:00:00Z", shared),
    accepted(retry.messageId, "2026-11-15T15:00:01Z", shared),
    accepted(distinct.messageId, "2026-11-15T15:00:01Z", "campaign-provider-accepted:campaign-a:8"),
    status(first.messageId, "2026-11-15T15:05:00Z", "delivered"),
    status(retry.messageId, "2026-11-15T15:05:01Z", "delivered"),
    status(distinct.messageId, "2026-11-15T15:05:01Z", "delivered")];
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [first, retry, distinct], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.quantity, 2); assert.equal(report.utilityMessages.duplicateEvidence, 1);
  assert.equal(report.authority.contractualEquivalence, "proven");
});

test("campaign filter is tenant-scoped and applies identically to canonical full and empty results", async () => {
  const a = outbound("a", undefined, "campaign-a"), b = outbound("b", undefined, "campaign-b");
  const events = [a, b].flatMap((row) => [accepted(row.messageId, "2026-11-15T15:00:00Z"),
    status(row.messageId, "2026-11-15T15:05:00Z", "delivered", { campaignId: campaignIdFrom(row) })]);
  const all = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [a, b], events,
    campaigns: [campaign("campaign-a"), campaign("campaign-b")] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  const onlyA = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [a, b], events,
    campaigns: [campaign("campaign-a"), campaign("campaign-b")] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11", campaignId: "campaign-a" });
  const missing = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [a, b], events,
    campaigns: [campaign("campaign-a")] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11", campaignId: "foreign" });
  assert.equal(all.utilityMessages.quantity, 2); assert.equal(onlyA.utilityMessages.quantity, 1);
  assert.equal(missing.utilityMessages.quantity, 0); assert.deepEqual(missing.utilityMessages.rows, []);
});

test("historical event category wins over current template and direct/nested test-send are excluded", async () => {
  const valid = outbound("valid"), direct = outbound("direct", undefined, "campaign-a", { campaignTestSend: true }),
    nested = outbound("nested", undefined, "campaign-a", { metaUsage: { source: "campaign", campaignTestSend: true } }),
    missing = outbound("missing");
  valid.templateName = "template_currently_changed_or_removed";
  const events = [valid, direct, nested].flatMap((row) => [accepted(row.messageId, "2026-11-15T15:00:00Z"),
    status(row.messageId, "2026-11-15T15:05:00Z", "delivered")]);
  events.push(accepted(missing.messageId, "2026-11-15T15:00:00Z"),
    status(missing.messageId, "2026-11-15T15:05:00Z", "delivered", { metaCategory: null }));
  const cancelledLater = { ...campaign(), templateName: "template_currently_changed_or_removed", status: "cancelled" };
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [valid, direct, nested, missing], events,
    campaigns: [cancelledLater] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.quantity, 1); assert.equal(report.authority.contractualEquivalence, "insufficient");
  assert.equal(report.utilityMessages.rows[0]?.template, "cra_utility");
  assert.equal(report.financial, null);
});

test("known delivery without immutable time is insufficient while a message with no delivery is a legitimate zero", async () => {
  const known = outbound("known-without-event"), sent = outbound("sent-only");
  known.status = "DELIVERED";
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [known, sent],
    events: [accepted(known.messageId, "2026-11-15T15:00:00Z"), accepted(sent.messageId, "2026-11-15T15:01:00Z")],
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.quantity, 0);
  assert.equal(report.utilityMessages.insufficientEvidence, 1);
  assert.deepEqual(report.authority.evidenceIssues, ["delivery_evidence_insufficient"]);
});

test("one normalized inbound universe prevents a mirrored inbound from renewing the financial window", async () => {
  const person = "5584999333333";
  const row = outbound("mirror-window", person);
  row.createdAt = new Date("2026-11-02T13:00:00Z");
  const report = await buildContractualMeasurementReport({ prisma: fixture({
    inbounds: [inbound("original", person, "2026-11-01T11:00:00Z", "meta", { logicalMessageId: "same-inbound" }),
      inbound("mirror", person, "2026-11-01T15:00:00Z", "web_session", { mirrorOfMessageId: "same-inbound" })],
    outbounds: [row], events: [accepted(row.messageId, "2026-11-02T13:00:00Z"),
      status(row.messageId, "2026-11-02T13:05:00Z", "delivered")], campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.receptiveSessions.resolvedDuplicateEvidence, 1);
  assert.equal(report.utilityMessages.quantity, 1);
  assert.equal(report.utilityMessages.insideWindow, 0);
});

test("a declared logical identity attached to distinct contacts is rejected without phone or time heuristics", async () => {
  const report = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: [
    inbound("conflict-a", "5584999000001", "2026-11-03T12:00:00Z", "meta", { canonicalMessageId: "shared" }),
    inbound("conflict-b", "5584999000002", "2026-11-03T12:01:00Z", "web_session", { canonicalMessageId: "shared" })] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.receptiveSessions.quantity, 0);
  assert.equal(report.receptiveSessions.unresolvedConflictEvidence, 2);
  assert.ok(report.authority.evidenceIssues.includes("message_identity_conflict"));
});

test("loaded coverage uses the earliest consumer boundary and includes an old outbound delivered in the competence", async () => {
  const variant: any = structuredClone(config);
  variant.contractualMeasurement.coverage.inboundCompleteFrom = "2026-08-01T03:00:00.000Z";
  variant.contractualMeasurement.coverage.sessionBoundaryProvenAt = "2026-10-30T03:00:00.000Z";
  const person = "5584999444444", row = outbound("old-outbound", person);
  row.createdAt = new Date("2026-07-20T12:00:00Z");
  const report = await buildContractualMeasurementReport({ prisma: fixture({ config: variant,
    inbounds: [inbound("historical", person, "2026-10-31T10:00:00Z")], outbounds: [row],
    events: [accepted(row.messageId, "2026-11-01T09:00:00Z"), status(row.messageId, "2026-11-01T09:05:00Z", "delivered")],
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.insideWindow, 1);
  assert.equal(report.utilityMessages.quantity, 0);
  assert.equal(report.receptiveSessions.quantity, 0);
});

test("a logical retry delivered in a later competence is not counted twice", async () => {
  const original = outbound("cross-month-original"), retry = outbound("cross-month-retry");
  retry.createdAt = new Date("2026-12-01T12:00:00Z");
  const logical = "provider-accepted:cross-month";
  const events = [accepted(original.messageId, "2026-11-30T12:00:00Z", logical),
    status(original.messageId, "2026-11-30T12:05:00Z", "delivered"),
    accepted(retry.messageId, "2026-12-01T12:00:00Z", logical),
    status(retry.messageId, "2026-12-01T12:05:00Z", "delivered")];
  const november = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [original, retry], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  const december = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [original, retry], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-12" });
  assert.equal(november.utilityMessages.quantity, 1);
  assert.equal(december.utilityMessages.quantity, 0);
  assert.equal(december.utilityMessages.duplicateEvidence, 1);
});

test("the operational campaign universe is preserved while contractual quantity enriches it", async () => {
  const totals = [200, 200, 200, 200, 200, 187];
  const campaigns = totals.map((total, index) => ({ ...campaign(`campaign-${index}`), totalRecipients: total,
    createdAt: index === 0 ? new Date("2026-10-01T03:00:00Z") : new Date("2026-11-01T03:00:00Z") }));
  const inactive = { ...campaign("old-inactive"), createdAt: new Date("2026-10-01T03:00:00Z") };
  const foreign = { ...campaign("foreign"), clientId: "other", createdAt: new Date("2026-11-01T03:00:00Z") };
  const outbounds = Array.from({ length: 256 }, (_, index) => outbound(`op-${index}`, undefined,
    `campaign-${index % 5}`));
  outbounds[0].rawPayload = { ...outbounds[0].rawPayload, metaStatus: { lastStatus: "failed", statusDetail: "rejected" } };
  const events = outbounds.flatMap((row) => [accepted(row.messageId, "2026-11-15T15:00:00Z"),
    status(row.messageId, "2026-11-15T15:05:00Z", "delivered", { campaignId: campaignIdFrom(row) })]);
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds, events,
    campaigns: [...campaigns, inactive, foreign] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.rows.length, 6);
  assert.equal(report.utilityMessages.rows.reduce((sum, item) => sum + item.processed, 0), 1187);
  assert.equal(report.utilityMessages.quantity, 256);
  assert.equal(report.utilityMessages.rows.some((item) => item.campaignId === "old-inactive"), false);
  assert.equal(report.utilityMessages.rows.reduce((sum, item) => sum + item.rejected, 0), 1);
});

test("closed competences export their consolidated quantity without fabricating detail rows", async () => {
  for (const [month, expected] of [["2026-09", 15], ["2026-10", 208]] as const) {
    const report = await buildContractualMeasurementReport({ prisma: fixture({}), clientId: "cra", tenantKey: "cra-pr", month });
    const projection = projectCanonicalReceptiveSessionReport(report);
    const csv = buildTenantReceptiveSessionCsv(projection);
    assert.equal(projection.summary.sessionCount, expected);
    assert.equal(projection.summary.evidenceCount, 0);
    assert.equal(projection.contractualAuthority.detailAvailability, "historical_detail_unavailable");
    assert.match(csv, new RegExp(`consolidated,,,WhatsApp,,${expected},contractual_read_model,proven,historical_detail_unavailable`));
  }
});

function campaignIdFrom(row: any) { return row.rawPayload.campaignId; }

test("absent config is distinct from corrupt existing authority", async () => {
  await assert.rejects(buildContractualMeasurementReport({ prisma: fixture({ config: null }), clientId: "x", tenantKey: "x", month: "2026-11" }),
    /not_configured/);
  await assert.rejects(buildContractualMeasurementReport({ prisma: fixture({ config: { contractualMeasurement: { schemaVersion: 2 } } }),
    clientId: "x", tenantKey: "x", month: "2026-11" }), /config_invalid/);
});

test("contractual timezone controls the reused operational campaign universe at both monthly edges", async () => {
  const inside = outbound("fortaleza-inside"), outside = outbound("fortaleza-outside");
  inside.createdAt = new Date("2026-11-30T20:00:00Z"); outside.createdAt = new Date("2026-10-31T20:00:00Z");
  const events = [accepted(inside.messageId, "2026-11-30T23:00:00Z"),
    status(inside.messageId, "2026-12-01T01:30:00Z", "delivered"),
    accepted(outside.messageId, "2026-11-01T01:00:00Z"),
    status(outside.messageId, "2026-11-01T02:30:00Z", "delivered")];
  const report = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [inside, outside], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11",
    now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(report.utilityMessages.quantity, 1);
  assert.equal(report.utilityMessages.rows.length, 1);
  assert.equal(report.utilityMessages.rows[0].campaignId, "campaign-a");
});

test("temporally unknown late delivery affects only demonstrated candidate competences", async () => {
  const known = outbound("late-unknown"); known.status = "DELIVERED";
  const sentOnly = outbound("never-delivered");
  const events = [accepted(known.messageId, "2026-11-30T20:00:00Z"),
    accepted(sentOnly.messageId, "2026-11-30T20:01:00Z")];
  const december = await buildContractualMeasurementReport({ prisma: fixture({ outbounds: [known, sentOnly], events,
    campaigns: [campaign()] }), clientId: "cra", tenantKey: "cra-pr", month: "2026-12",
    now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(december.authority.contractualEquivalence, "insufficient");
  assert.equal(december.utilityMessages.insufficientEvidence, 1);
  assert.ok(december.authority.evidenceIssues.includes("delivery_evidence_insufficient"));
});

test("prior identity conflict blocks only the competence it can influence", async () => {
  const boundary = [
    inbound("boundary-a", "5584999000001", "2026-12-01T02:00:00Z", "meta", { canonicalMessageId: "boundary-shared" }),
    inbound("boundary-b", "5584999000002", "2026-12-01T02:01:00Z", "web_session", { canonicalMessageId: "boundary-shared" }),
  ];
  const december = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: boundary }), clientId: "cra",
    tenantKey: "cra-pr", month: "2026-12", now: new Date("2026-12-10T12:00:00Z") });
  assert.ok(december.authority.evidenceIssues.includes("message_identity_conflict"));
  const irrelevant = boundary.map((row) => ({ ...row, createdAt: new Date("2026-11-20T02:00:00Z") }));
  const irrelevantDecember = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: irrelevant }), clientId: "cra",
    tenantKey: "cra-pr", month: "2026-12", now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(irrelevantDecember.authority.evidenceIssues.includes("message_identity_conflict"), false);
});

test("discarded evidence follows a rolling renewal chain and a pre-competence accepted Utility", async () => {
  const person = "5584999555555";
  const chain = [
    inbound("chain-conflict-a", person, "2026-11-27T10:00:00Z", "meta", { canonicalMessageId: "chain-conflict" }),
    inbound("chain-conflict-b", "5584999666666", "2026-11-27T10:01:00Z", "web_session", { canonicalMessageId: "chain-conflict" }),
    inbound("chain-1", person, "2026-11-28T05:00:00Z"), inbound("chain-2", person, "2026-11-29T00:00:00Z"),
    inbound("chain-3", person, "2026-11-29T19:00:00Z"), inbound("chain-4", person, "2026-11-30T14:00:00Z"),
    inbound("pre-send-a", person, "2026-11-29T12:00:00Z", "meta", { canonicalMessageId: "pre-send-conflict" }),
    inbound("pre-send-b", "5584999777777", "2026-11-29T12:01:00Z", "web_session", { canonicalMessageId: "pre-send-conflict" }),
  ];
  const row = outbound("pre-competence", person); row.createdAt = new Date("2026-11-29T20:00:00Z");
  const report = await buildContractualMeasurementReport({ prisma: fixture({ inbounds: chain, outbounds: [row],
    events: [accepted(row.messageId, "2026-11-29T20:00:00Z"),
      status(row.messageId, "2026-12-01T04:00:00Z", "delivered")], campaigns: [campaign()] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-12", now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(report.authority.contractualEquivalence, "insufficient");
  assert.ok(report.authority.evidenceIssues.includes("message_identity_conflict"));
  assert.ok(report.receptiveSessions.unresolvedConflictEvidence >= 2);
});

test("monthly closure rejects a campaign-filtered snapshot and preserves the integral route", async () => {
  const first = outbound("scope-a", "5584999000001", "campaign-a");
  const second = outbound("scope-b", "5584999000002", "campaign-b");
  const prisma = fixture({ outbounds: [first, second], campaigns: [campaign("campaign-a"), campaign("campaign-b")],
    events: [accepted(first.messageId, "2026-11-15T15:00:00Z"),
      status(first.messageId, "2026-11-15T15:05:00Z", "delivered", { campaignId: "campaign-a" }),
      accepted(second.messageId, "2026-11-15T16:00:00Z"),
      status(second.messageId, "2026-11-15T16:05:00Z", "delivered", { campaignId: "campaign-b" })] });
  const full = await buildContractualMeasurementReport({ prisma, clientId: "cra", tenantKey: "cra-pr",
    month: "2026-11", now: new Date("2026-12-10T12:00:00Z") });
  const filtered = await buildContractualMeasurementReport({ prisma, clientId: "cra", tenantKey: "cra-pr",
    month: "2026-11", campaignId: "campaign-a", now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(full.utilityMessages.quantity, 2);
  assert.equal(filtered.utilityMessages.quantity, 1);
  assert.equal(filtered.campaignId, "campaign-a");
  const closeWith = (report: typeof full) => {
    const candidate: any = structuredClone(config.contractualMeasurement);
    const value = { month: report.month, closedAt: "2026-12-10T12:00:00.000Z", authorityId: "scope-close",
      sessionRule: report.authority.sessionRule, receptiveSessions: report.receptiveSessions.quantity,
      utilityMessages: report.utilityMessages.quantity, campaignBreakdown: report.utilityMessages.rows,
      prices: candidate.pricePeriods[0] };
    candidate.closedCompetencies.push({ ...value, authoritySha256: contractualClosureAuthoritySha256(value) });
    return prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "CLOSE_COMPETENCE",
      currentConfig: config, contractualMeasurement: candidate, closureReport: report });
  };
  assert.throws(() => closeWith(filtered), /close_report_inadmissible/);
  assert.equal(closeWith(full).request.closureEvidence?.reportScope, "monthly_unfiltered");
});

test("ordinary monthly closure composes initialize, measurement, authorization, readback and replay denial", async () => {
  let stored: any = { inboxVisibilityPolicy: "shared" };
  const tx: any = { $queryRaw: async () => [{ id: "config-row" }], tenantOperationalConfig: {
    findUniqueOrThrow: async () => ({ config: stored }),
    update: async ({ data }: any) => { stored = data.config; return { config: stored }; },
  } };
  const prisma: any = { $transaction: async (operation: any) => operation(tx) };
  const initialize = prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "INITIALIZE",
    currentConfig: stored, contractualMeasurement: structuredClone(config.contractualMeasurement) });
  const initializeAuth = prepareContractualMeasurementConfigAuthorization({ request: initialize.request,
    requestSha256: initialize.sha256, authorizationId: "owner-initialize", owner: "Owner da Converta" });
  await consumeContractualMeasurementConfigRequest({ prisma, request: initialize.request, requestSha256: initialize.sha256,
    authorization: initializeAuth.authorization, authorizationSha256: initializeAuth.sha256 });
  const report = await buildContractualMeasurementReport({ prisma: fixture({ config: stored }), clientId: "cra",
    tenantKey: "cra-pr", month: "2026-11", now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(report.authority.competenceState, "snapshot"); assert.equal(report.authority.contractualEquivalence, "proven");
  const candidate: any = structuredClone(stored.contractualMeasurement);
  const closeValue = { month: report.month, closedAt: "2026-12-10T12:00:00.000Z", authorityId: "closure-2026-11",
    sessionRule: report.authority.sessionRule, receptiveSessions: report.receptiveSessions.quantity,
    utilityMessages: report.utilityMessages.quantity, campaignBreakdown: report.utilityMessages.rows,
    prices: candidate.pricePeriods[0] };
  candidate.closedCompetencies.push({ ...closeValue, authoritySha256: contractualClosureAuthoritySha256(closeValue) });
  assert.throws(() => prepareContractualMeasurementConfigRequest({ clientId: "another-tenant", action: "CLOSE_COMPETENCE",
    currentConfig: stored, contractualMeasurement: candidate, closureReport: report }), /inadmissible/);
  const divergentPrices = structuredClone(candidate);
  const changedPrices = prices("changed-price", "2026-11");
  divergentPrices.closedCompetencies[divergentPrices.closedCompetencies.length - 1].prices = changedPrices;
  const divergentClosure = divergentPrices.closedCompetencies[divergentPrices.closedCompetencies.length - 1];
  divergentClosure.authoritySha256 = contractualClosureAuthoritySha256(divergentClosure);
  assert.throws(() => prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "CLOSE_COMPETENCE",
    currentConfig: stored, contractualMeasurement: divergentPrices, closureReport: report }), /mismatch/);
  assert.throws(() => prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "CLOSE_COMPETENCE",
    currentConfig: stored, contractualMeasurement: candidate,
    closureReport: { ...report, authority: { ...report.authority, competenceState: "open" } } }), /inadmissible/);
  const replacingPrior = structuredClone(candidate);
  replacingPrior.closedCompetencies[0] = closure("2026-09", 16, 0);
  const replacement = prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "CLOSE_COMPETENCE",
    currentConfig: stored, contractualMeasurement: replacingPrior, closureReport: report });
  const replacementAuth = prepareContractualMeasurementConfigAuthorization({ request: replacement.request,
    requestSha256: replacement.sha256, authorizationId: "owner-invalid-replacement", owner: "Owner da Converta" });
  await assert.rejects(consumeContractualMeasurementConfigRequest({ prisma, request: replacement.request,
    requestSha256: replacement.sha256, authorization: replacementAuth.authorization,
    authorizationSha256: replacementAuth.sha256 }), /close_competence_authority/);
  const close = prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "CLOSE_COMPETENCE",
    currentConfig: stored, contractualMeasurement: candidate, closureReport: report });
  const alteredScope: any = structuredClone(close.request);
  alteredScope.closureEvidence.reportScope = "campaign_filtered";
  const alteredScopeSha = crypto.createHash("sha256").update(`${canonical(alteredScope)}\n`).digest("hex");
  const alteredScopeAuth = prepareContractualMeasurementConfigAuthorization({ request: alteredScope,
    requestSha256: alteredScopeSha, authorizationId: "owner-invalid-filtered-scope", owner: "Owner da Converta" });
  await assert.rejects(consumeContractualMeasurementConfigRequest({ prisma, request: alteredScope,
    requestSha256: alteredScopeSha, authorization: alteredScopeAuth.authorization,
    authorizationSha256: alteredScopeAuth.sha256 }), /close_competence_authority/);
  const closeAuth = prepareContractualMeasurementConfigAuthorization({ request: close.request,
    requestSha256: close.sha256, authorizationId: "owner-close-2026-11", owner: "Owner da Converta" });
  const receipt = await consumeContractualMeasurementConfigRequest({ prisma, request: close.request,
    requestSha256: close.sha256, authorization: closeAuth.authorization, authorizationSha256: closeAuth.sha256 });
  assert.match(receipt.receiptSha256, /^[a-f0-9]{64}$/);
  const readback = await buildContractualMeasurementReport({ prisma: fixture({ config: stored }), clientId: "cra",
    tenantKey: "cra-pr", month: "2026-11", now: new Date("2027-01-10T12:00:00Z") });
  assert.equal(readback.authority.competenceState, "closed");
  assert.equal(readback.authority.closureAuthority?.authorityId, "closure-2026-11");
  await assert.rejects(consumeContractualMeasurementConfigRequest({ prisma, request: close.request,
    requestSha256: close.sha256, authorization: closeAuth.authorization, authorizationSha256: closeAuth.sha256 }),
  /stale|consumed/);

  const rectified: any = structuredClone(stored.contractualMeasurement);
  const superseded = structuredClone(rectified.closedCompetencies[0]);
  rectified.closedCompetencies[0] = closure("2026-09", 14, 0);
  const rectify = prepareContractualMeasurementConfigRequest({ clientId: "cra", action: "RECTIFY_CLOSED",
    currentConfig: stored, contractualMeasurement: rectified,
    supersededClosureAuthorities: [superseded.authoritySha256] });
  const rectifyAuth = prepareContractualMeasurementConfigAuthorization({ request: rectify.request,
    requestSha256: rectify.sha256, authorizationId: "owner-rectify-2026-09", owner: "Owner da Converta" });
  await consumeContractualMeasurementConfigRequest({ prisma, request: rectify.request,
    requestSha256: rectify.sha256, authorization: rectifyAuth.authorization,
    authorizationSha256: rectifyAuth.sha256 });
  const rectificationReceipt = stored.contractualMeasurementConfigReceipts.at(-1);
  assert.equal(rectificationReceipt.action, "RECTIFY_CLOSED");
  assert.deepEqual(rectificationReceipt.supersededClosures, [superseded]);
});
