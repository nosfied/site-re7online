import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const pageSource = fs.readFileSync(path.join(process.cwd(), "src/app/app/reports/page.tsx"), "utf8");

test("reports print action keeps the existing browser HTML/PDF path and loads complete pages", () => {
  assert.ok(pageSource.includes("Imprimir / Salvar PDF"));
  assert.ok(pageSource.includes('window.open("", "_blank"'));
  assert.ok(pageSource.includes("page <= first.totalPages"));
  assert.ok(pageSource.includes("page <= firstSatisfaction.totalPages"));
  assert.ok(pageSource.includes("fetchAppCompletedServiceReport(session"));
  assert.ok(pageSource.includes("details: true"));
  assert.ok(pageSource.includes("REPORT_PRINT_SAFE_ROW_LIMIT"));
  assert.ok(pageSource.includes("session_print_snapshot_changed"));
  assert.ok(pageSource.includes("satisfaction_print_snapshot_changed"));
  assert.ok(pageSource.includes("report.conversations.map((item)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 12)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 100)"));
});

test("tenant management surface is transport neutral and hides provider internals", () => {
  assert.ok(pageSource.includes('id: "measurement"'));
  assert.ok(pageSource.includes("Conversas operacionais"));
  assert.ok(pageSource.includes("Evidências técnicas de sessões receptivas"));
  assert.ok(pageSource.includes("Evidências técnicas de mensagens ativas"));
  assert.ok(pageSource.includes("Equivalência contratual não comprovada"));
  assert.ok(pageSource.includes("contractualAuthority"));
  assert.ok(!pageSource.includes("Custo Meta estimado"));
  assert.ok(!pageSource.includes("metaEstimatedCostUsd"));
  assert.ok(!pageSource.includes("fetchAppMetaUsageMonthlyReport"));
  assert.ok(pageSource.includes("não configurado"));
  assert.ok(pageSource.includes("Nenhuma política de billing foi alterada."));
  assert.ok(!pageSource.includes('>Código interno</th>'));
  assert.ok(pageSource.includes("Conversas atribuídas — detalhamento"));
});

