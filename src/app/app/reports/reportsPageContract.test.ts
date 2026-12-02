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
  assert.ok(pageSource.includes("report.conversations.map((item)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 12)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 100)"));
});

test("reports management surface separates measurement authorities and hides internal user ids", () => {
  assert.ok(pageSource.includes('id: "measurement"'));
  assert.ok(pageSource.includes("Conversas operacionais"));
  assert.ok(pageSource.includes("Sessões receptivas Meta"));
  assert.ok(pageSource.includes("Mensagens ativas faturáveis"));
  assert.ok(pageSource.includes("Custo Meta estimado"));
  assert.ok(pageSource.includes("não configurado"));
  assert.ok(pageSource.includes("Nenhuma política de billing foi alterada."));
  assert.ok(!pageSource.includes('>Código interno</th>'));
});

