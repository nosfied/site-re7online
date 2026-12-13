import assert from "node:assert/strict";
import test from "node:test";
import {
  buildTenantActiveMessageCsv,
  buildTenantReceptiveSessionCsv,
  projectTenantActiveMessageReport,
  projectTenantReceptiveSessionReport,
} from "./tenantBillingReportProjection.js";

test("tenant billing projections expose functional WhatsApp without provider identities or costs", () => {
  const receptive = projectTenantReceptiveSessionReport({
    ok: true, reportType: "receptive_sessions_monthly", tenantKey: "tenant-a", tenantName: "Tenant A",
    month: "2032-01", generatedAt: "2032-02-01T00:00:00.000Z", currency: null, unitPrice: null, total: null,
    summary: { sessionCount: 1, evidenceCount: 1, channel: "whatsapp", provider: "meta_cloud", windowHours: 24, meterVersion: "receptive-session-meter-v1" },
    rows: [{ sessionStartedAt: "2032-01-01T00:00:00.000Z", sessionEndsAt: "2032-01-02T00:00:00.000Z", channel: "whatsapp", provider: "meta_cloud", maskedContact: "***1234", sourceInboundMessageId: "internal-inbound", providerMessageId: "provider-id", meterVersion: "receptive-session-meter-v1" }],
    notes: [],
  });
  const active = projectTenantActiveMessageReport({
    ok: true, reportType: "active_message_billing", month: "2032-01", from: "2032-01-01T00:00:00.000Z", to: "2032-02-01T00:00:00.000Z", generatedAt: "2032-02-01T00:00:00.000Z", unitPrice: null, currency: "BRL",
    summary: { campaigns: 1, processed: 1, sent: 1, delivered: 1, read: 0, failed: 0, rejected: 0, blocked: 0, optOut: 0, billableDelivered: 1, total: null },
    rows: [{ campaignId: "internal-campaign", campaignName: "Utility", template: "notice", category: "UTILITY", firstActivityAt: null, processed: 1, sent: 1, delivered: 1, read: 0, failed: 0, rejected: 0, blocked: 0, optOut: 0, billableDelivered: 1, metaEstimatedCostUsd: "0.01", unitPrice: null, total: null }],
    notes: [],
  });

  const tenantJson = JSON.stringify({ receptive, active });
  const tenantCsv = `${buildTenantReceptiveSessionCsv(receptive)}${buildTenantActiveMessageCsv(active)}`;
  for (const forbidden of ["meta_cloud", "provider-id", "internal-inbound", "internal-campaign", "metaEstimatedCostUsd", "0.01"]) {
    assert.equal(tenantJson.includes(forbidden), false, forbidden);
    assert.equal(tenantCsv.includes(forbidden), false, forbidden);
  }
  assert.equal(receptive.summary.channelName, "WhatsApp");
  assert.equal(receptive.contractualAuthority.contractualEquivalence, "not_proven");
  assert.equal(active.contractualAuthority.contractualEquivalence, "not_proven");
  assert.equal(active.contractualAuthority.quantityEvidence, "technical_ledger");
  assert.equal(active.from, "2032-01-01T00:00:00.000Z");
  assert.equal(active.to, "2032-02-01T00:00:00.000Z");
  assert.match(tenantCsv, /WhatsApp/);
  assert.match(tenantCsv, /technical_ledger/);
  assert.match(tenantCsv, /not_proven/);
  assert.match(tenantCsv, /contractualUtilityMessages/);
  assert.doesNotMatch(tenantCsv, /unitPrice|total|currency|priceAuthority|billableDelivered/);
});
