/* eslint-disable @typescript-eslint/no-explicit-any */
import assert from "node:assert/strict";
import test from "node:test";
import { buildContractualMeasurementReport, projectTenantContractualMeasurement } from "./contractualMeasurement.js";
import { contractualClosureAuthoritySha256, contractualPriceAuthoritySha256,
  readContractualMeasurementConfig } from "./contractualMeasurementAuthority.js";
import { prepareContractualMeasurementConfigRequest } from "./contractualMeasurementConfigStore.js";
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
function outbound(id: string, identity = `558499${id.padStart(7, "0")}`, campaignId = "campaign-a", raw: Record<string, unknown> = {}) {
  return { id: `out-${id}`, waId: identity, waIdCanonical: identity, messageId: `campaign.${campaignId}.${id}`,
    metaMessageId: `wamid-${id}`, externalMessageId: null, status: "SENT", templateName: "cra_utility",
    createdAt: new Date("2026-11-15T15:00:00.000Z"), rawPayload: { source: "campaign", campaignId,
      metaUsage: { source: "campaign", metaCategory: "utility" }, ...raw } };
}
function campaign(id = "campaign-a") { return { id, name: id, templateName: "cra_utility", totalRecipients: 256,
  sentCount: 256, blockedCount: 0, createdAt: new Date("2026-11-01T03:00:00.000Z") }; }

function matchesEvent(row: any, where: any) {
  const eventName = where.eventName;
  if (typeof eventName === "string" && row.eventName !== eventName) return false;
  if (eventName?.in && !eventName.in.includes(row.eventName)) return false;
  if (where.messageId?.in && !where.messageId.in.includes(row.messageId)) return false;
  return true;
}
function fixture(input: { inbounds?: any[]; outbounds?: any[]; events?: any[]; campaigns?: any[]; config?: unknown }) {
  return {
    tenantOperationalConfig: { findUnique: async () => input.config === null ? null : { config: input.config ?? config } },
    inboundMessage: { findMany: async ({ where }: any) => (input.inbounds ?? []).filter((row) =>
      row.createdAt >= where.createdAt.gte && row.createdAt < where.createdAt.lt).sort((a, b) => a.createdAt - b.createdAt) },
    outboundMessage: { findMany: async ({ where }: any) => (input.outbounds ?? []).filter((row) =>
      row.createdAt >= where.createdAt.gte && row.createdAt < where.createdAt.lt) },
    event: { findMany: async ({ where }: any) => (input.events ?? []).filter((row) => matchesEvent(row, where) &&
      (!where.createdAt?.lt || row.createdAt < where.createdAt.lt)) },
    campaign: { findMany: async ({ where }: any) => (input.campaigns ?? []).filter((row) =>
      (!where.id || row.id === where.id) && row.createdAt < where.createdAt.lt) },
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
  const prepared = prepareContractualMeasurementConfigRequest({ clientId: "tenant-a",
    authorizationId: "owner-cra-contract-v1", currentConfig: current,
    contractualMeasurement: config.contractualMeasurement as unknown as Record<string, unknown> });
  assert.equal(prepared.request.clientId, "tenant-a");
  assert.match(prepared.sha256, /^[a-f0-9]{64}$/);
  assert.equal(prepared.bytes.includes("monthlyLicense"), true);
  assert.deepEqual(current, { inboxVisibilityPolicy: "shared", chatbot: { enabled: true } });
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
  const serialized = JSON.stringify({ tenant, receptive, active });
  const csv = buildTenantReceptiveSessionCsv(receptive) + buildTenantActiveMessageCsv(active);
  for (const forbidden of ["monthlyLicense", "priceAuthority", "exactTotal", "providers", "campaignId", "0.0444167", "162.48"]) {
    assert.equal(serialized.includes(forbidden), false, forbidden); assert.equal(csv.includes(forbidden), false, forbidden);
  }
});

test("first durable delivery fixes competence across later read, duplicates and out-of-order callbacks", async () => {
  const row = outbound("stable");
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

function campaignIdFrom(row: any) { return row.rawPayload.campaignId; }

test("absent config is distinct from corrupt existing authority", async () => {
  await assert.rejects(buildContractualMeasurementReport({ prisma: fixture({ config: null }), clientId: "x", tenantKey: "x", month: "2026-11" }),
    /not_configured/);
  await assert.rejects(buildContractualMeasurementReport({ prisma: fixture({ config: { contractualMeasurement: { schemaVersion: 2 } } }),
    clientId: "x", tenantKey: "x", month: "2026-11" }), /config_invalid/);
});
