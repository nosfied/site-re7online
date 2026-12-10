/* eslint-disable @typescript-eslint/no-explicit-any */
import assert from "node:assert/strict";
import test from "node:test";
import { buildContractualMeasurementReport, projectTenantContractualMeasurement } from "./contractualMeasurement.js";
import { projectCanonicalActiveMessageReport, projectCanonicalReceptiveSessionReport,
  buildTenantActiveMessageCsv, buildTenantReceptiveSessionCsv } from "../reports/tenantBillingReportProjection.js";

const config = {
  contractualMeasurement: { schemaVersion: 1, timezone: "America/Fortaleza", rollingEffectiveMonth: "2026-11",
    evidenceCompleteFrom: "2026-09-01T00:00:00.000Z", currency: "BRL", monthlyLicense: "150",
    receptiveSessionUnitPrice: "0.0050", utilityMessageUnitPrice: "0.0444167" },
};

function inbound(id: string, identity: string, createdAt: string, provider = "meta", rawPayload: Record<string, unknown> = {}) {
  return { id, waId: identity, waIdCanonical: identity, messageId: `inbound-${id}`, channel: "whatsapp",
    provider, createdAt: new Date(createdAt), rawPayload };
}

function fixturePrisma(input: { inbounds: any[]; outbounds?: any[]; events?: any[]; campaigns?: any[]; config?: unknown }) {
  return {
    tenantOperationalConfig: { findUnique: async () => input.config === null ? null : { config: input.config ?? config } },
    inboundMessage: { findMany: async ({ where }: any) => input.inbounds.filter((row) => row.createdAt < where.createdAt.lt)
      .sort((a, b) => a.createdAt.getTime() - b.createdAt.getTime() || a.id.localeCompare(b.id)) },
    template: { findMany: async () => [{ name: "cra_utility", category: "UTILITY", status: "APPROVED" }] },
    outboundMessage: { findMany: async ({ where }: any) => (input.outbounds ?? []).filter((row) => row.createdAt < where.createdAt.lt) },
    event: { findMany: async ({ where }: any) => (input.events ?? []).filter((row) => !where.eventName || row.eventName === where.eventName) },
    campaign: { findMany: async () => input.campaigns ?? [] },
  };
}

function goldenInbounds() {
  const rows: any[] = [];
  // Thirteen identities, with two fixed-anchor splits. Rolling sees 13; the closed historical authority sees 15.
  for (let index = 0; index < 13; index += 1) rows.push(inbound(`sep-${index}`, `558400001${String(index).padStart(3, "0")}`, `2026-09-${String(index + 2).padStart(2, "0")}T12:00:00-03:00`));
  rows.push(inbound("sep-renew-a", "558400001000", "2026-09-03T11:00:00-03:00"));
  rows.push(inbound("sep-split-a", "558400001000", "2026-09-04T10:00:00-03:00"));
  rows.push(inbound("sep-renew-b", "558400001001", "2026-09-04T11:00:00-03:00"));
  rows.push(inbound("sep-split-b", "558400001001", "2026-09-05T10:00:00-03:00"));
  for (let index = 0; index < 208; index += 1) rows.push(inbound(`oct-${index}`, `558410${String(index).padStart(7, "0")}`, `2026-10-${String((index % 27) + 2).padStart(2, "0")}T10:00:00-03:00`, index % 2 ? "meta" : "web_session"));
  for (let index = 0; index < 221; index += 1) rows.push(inbound(`nov-${index}`, `558420${String(index).padStart(7, "0")}`, `2026-11-${String((index % 27) + 2).padStart(2, "0")}T09:00:00-03:00`, index % 2 ? "meta" : "web_session",
    index === 0 ? { inboxVisibility: "management_only", inboxInteractionKind: "consent_positive" } : {}));
  // A genuine hidden consent message renews the same rolling session across transports.
  rows.push(inbound("nov-renew", "5584200000000", "2026-11-03T08:00:00-03:00", "meta",
    { inboxVisibility: "management_only", inboxInteractionKind: "consent_invalid" }));
  // Administrative/synthetic evidence never creates a contractual session.
  rows.push(inbound("nov-synthetic", "5584999999999", "2026-11-10T10:00:00-03:00", "meta", { synthetic: true }));
  rows.push(inbound("nov-internal-note", "5584999999998", "2026-11-10T11:00:00-03:00", "meta",
    { inboxVisibility: "management_only", inboxInteractionKind: "internal_management_note" }));
  return rows;
}

function utilityFixture() {
  const campaigns = [
    { id: "campaign-a", name: "Utility A", templateName: "cra_utility", totalRecipients: 128, sentCount: 128, blockedCount: 0, createdAt: new Date("2026-11-01T00:00:00Z") },
    { id: "campaign-b", name: "Utility B", templateName: "cra_utility", totalRecipients: 128, sentCount: 128, blockedCount: 0, createdAt: new Date("2026-11-01T00:00:00Z") },
    ...Array.from({ length: 4 }, (_, index) => ({ id: `campaign-cancelled-${index}`,
      name: `Utility cancelada ${index + 1}`, templateName: "cra_utility", totalRecipients: 25,
      sentCount: 0, blockedCount: 0, createdAt: new Date("2026-11-02T00:00:00Z") })),
  ];
  const outbounds = Array.from({ length: 256 }, (_, index) => {
    const campaignId = index < 128 ? "campaign-a" : "campaign-b";
    return { id: `out-${index}`, waId: `558499${String(index).padStart(7, "0")}`,
      waIdCanonical: `558499${String(index).padStart(7, "0")}`, messageId: `campaign.${campaignId}.${index}`,
      metaMessageId: `wamid-${index}`, status: "SENT", templateName: "cra_utility",
      createdAt: new Date("2026-11-15T12:00:00-03:00"), rawPayload: { source: "campaign", campaignId,
        templateCategory: "utility", metaStatus: { lastStatus: index % 2 ? "read" : "delivered",
          lastStatusAt: "2026-11-15T12:05:00-03:00", pricingCategory: "utility" } } };
  });
  const events = outbounds.map((row) => ({ eventName: "campaign.message.provider_accepted", messageId: row.messageId,
    payloadJson: { acceptedAt: "2026-11-15T12:00:00-03:00" }, createdAt: new Date("2026-11-15T15:00:00Z") }));
  return { campaigns, outbounds, events };
}

test("canonical authority preserves closed months and switches once to rolling 24h", async () => {
  const inbounds = goldenInbounds();
  const september = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds }), clientId: "cra", tenantKey: "cra-pr", month: "2026-09" });
  const october = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds }), clientId: "cra", tenantKey: "cra-pr", month: "2026-10" });
  const november = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds }), clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(september.authority.sessionRule, "historical_fixed_anchor");
  assert.equal(september.receptiveSessions.quantity, 15);
  assert.equal(october.receptiveSessions.quantity, 208);
  assert.equal(november.authority.sessionRule, "rolling_24h");
  assert.equal(november.receptiveSessions.quantity, 221);
  const rollingHistory = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds, config: {
    contractualMeasurement: { ...config.contractualMeasurement, rollingEffectiveMonth: "2026-09" } } }), clientId: "cra", tenantKey: "cra-pr", month: "2026-09" });
  assert.equal(rollingHistory.receptiveSessions.quantity, 13);
  assert.equal(november.receptiveSessions.rows.find((row) => row.identity === "5584200000000")?.providers.length, 2);
  assert.equal(november.receptiveSessions.rows.some((row) => row.identity === "5584999999999"), false);
  assert.equal(november.receptiveSessions.rows.some((row) => row.identity === "5584999999998"), false);
});

test("November golden uses one authority for tenant quantities and exact internal finance", async () => {
  const utility = utilityFixture();
  const report = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds: goldenInbounds(), ...utility }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11", now: new Date("2026-12-10T12:00:00Z") });
  assert.equal(report.receptiveSessions.quantity, 221);
  assert.equal(report.utilityMessages.quantity, 256);
  assert.equal(report.utilityMessages.rows.length, 6);
  assert.equal(report.utilityMessages.rows.filter((row) => row.billableDelivered > 0).length, 2);
  assert.equal(report.utilityMessages.rows.filter((row) => row.billableDelivered === 0).length, 4);
  assert.deepEqual(report.financial, { currency: "BRL", monthlyLicense: "150", receptiveSessionUnitPrice: "0.0050",
    receptiveSessionSubtotal: "1.105", utilityMessageUnitPrice: "0.0444167", utilityMessageSubtotal: "11.3706752",
    exactTotal: "162.4756752", roundedTotal: "162.48" });
  const tenant = projectTenantContractualMeasurement(report);
  const receptive = projectCanonicalReceptiveSessionReport(report);
  const active = projectCanonicalActiveMessageReport(report);
  assert.equal(tenant.receptiveSessions.quantity, report.receptiveSessions.quantity);
  assert.equal(tenant.utilityMessages.quantity, report.utilityMessages.quantity);
  const serialized = JSON.stringify({ tenant, receptive, active });
  const csv = buildTenantReceptiveSessionCsv(receptive) + buildTenantActiveMessageCsv(active);
  for (const forbidden of ["monthlyLicense", "UnitPrice", "Subtotal", "exactTotal", "roundedTotal", "providers", "campaignId", "metaMessageId", "providerMessageId", "meta_cloud", "web_session", "0.0444167", "162.48"]) {
    assert.equal(serialized.includes(forbidden), false, forbidden);
    assert.equal(csv.includes(forbidden), false, forbidden);
  }
});

test("tenant without contractual configuration is not silently priced", async () => {
  await assert.rejects(() => buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds: [], config: null }),
    clientId: "other", tenantKey: "other", month: "2026-11" }), /contractual_measurement_not_configured/);
});

test("Utility classification uses historical sentAt, strict prior inbound, 24h boundary and negative evidence", async () => {
  const campaign = { id: "rules", name: "Rules", templateName: "cra_utility", totalRecipients: 9,
    sentCount: 9, blockedCount: 0, createdAt: new Date("2026-11-01T00:00:00Z") };
  const definitions = [
    { key: "outside", identity: "5584300000001", status: "delivered", category: "utility", expected: true },
    { key: "exact", identity: "5584300000002", status: "read", category: "utility", expected: true },
    { key: "inside", identity: "5584300000003", status: "delivered", category: "utility", expected: false },
    { key: "later-only", identity: "5584300000004", status: "delivered", category: "utility", expected: true },
    { key: "test-send", identity: "5584300000005", status: "delivered", category: "utility", testSend: true, expected: false },
    { key: "marketing", identity: "5584300000006", status: "delivered", category: "marketing", expected: false },
    { key: "duplicate-a", identity: "5584300000007", status: "delivered", category: "utility", providerId: "same", expected: true },
    { key: "duplicate-b", identity: "5584300000008", status: "delivered", category: "utility", providerId: "same", expected: false },
    { key: "opted-out", identity: "5584300000009", status: "delivered", category: "utility", expected: false },
  ];
  const sentAt = "2026-11-20T12:00:00-03:00";
  const outbounds = definitions.map((item) => ({ id: item.key, waId: item.identity, waIdCanonical: item.identity,
    messageId: `campaign.rules.${item.key}`, metaMessageId: item.providerId ?? `wamid-${item.key}`, status: "SENT",
    templateName: "cra_utility", createdAt: new Date(sentAt), rawPayload: { source: "campaign", campaignId: "rules",
      campaignTestSend: item.testSend === true, templateCategory: item.category,
      metaStatus: { lastStatus: item.status, lastStatusAt: "2026-11-20T12:05:00-03:00", pricingCategory: item.category } } }));
  const events: any[] = outbounds.map((row) => ({ eventName: "campaign.message.provider_accepted", messageId: row.messageId,
    payloadJson: { acceptedAt: sentAt }, createdAt: new Date(sentAt) }));
  events.push({ eventName: "campaign.recipient.opt_out_blocked", waIdCanonical: "5584300000009",
    payloadJson: { campaignId: "rules", waIdCanonical: "5584300000009" }, createdAt: new Date("2026-11-19T12:00:00-03:00") });
  const inbounds = [
    inbound("exact-prior", "5584300000002", "2026-11-19T12:00:00-03:00"),
    inbound("inside-prior", "5584300000003", "2026-11-19T12:00:01-03:00", "web_session"),
    inbound("later", "5584300000004", "2026-11-20T12:00:01-03:00"),
  ];
  const report = await buildContractualMeasurementReport({ prisma: fixturePrisma({ inbounds, outbounds, events, campaigns: [campaign] }),
    clientId: "cra", tenantKey: "cra-pr", month: "2026-11" });
  assert.equal(report.utilityMessages.quantity, definitions.filter((item) => item.expected).length);
  assert.equal(report.utilityMessages.duplicateEvidence, 1);
  assert.equal(report.utilityMessages.rows[0]?.optOut, 1);
  assert.equal(report.utilityMessages.rows[0]?.read, 1);
  assert.equal(report.utilityMessages.rows[0]?.delivered, 8);
});
