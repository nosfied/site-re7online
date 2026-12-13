import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";

const pageSource = fs.readFileSync(path.join(process.cwd(), "src/app/app/reports/page.tsx"), "utf8");

test("reports print action keeps the existing browser HTML/PDF path and loads complete pages", () => {
  assert.ok(pageSource.includes("Imprimir / Salvar PDF"));
  assert.ok(pageSource.includes('window.open("", "_blank"'));
  assert.ok(pageSource.includes("page <= first.totalPages"));
  assert.ok(pageSource.includes("fetchCompleteSatisfactionSnapshot"));
  assert.ok(pageSource.includes("fetchAppCompletedServiceReport(session"));
  assert.ok(pageSource.includes("details: true"));
  assert.ok(pageSource.includes("REPORT_PRINT_SAFE_ROW_LIMIT"));
  assert.ok(pageSource.includes("session_print_snapshot_changed"));
  assert.ok(pageSource.includes("satisfaction_print_snapshot_changed"));
  assert.ok(pageSource.includes("session_print_snapshot_content_changed"));
  assert.ok(pageSource.includes("satisfaction_print_snapshot_content_changed"));
  assert.ok(pageSource.includes("report.conversations.map((item)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 12)"));
  assert.ok(!pageSource.includes("report.conversations.slice(0, 100)"));
});

test("each active report tab exposes one integral CSV/native print pair while consolidated exports remain", () => {
  assert.ok(pageSource.includes('id: "automation"'));
  assert.ok(!pageSource.includes("SectionOutputActions"));
  assert.ok(!pageSource.includes("Escolhas iniciais comprovadas"));
  assert.ok(pageSource.includes("initialChoiceFilterApplicable"));
  assert.ok(pageSource.includes("IA conversacional"));
  assert.ok(pageSource.includes("Fluxo visual"));
  assert.ok(pageSource.includes("Ciclos e participação"));
  assert.ok(pageSource.includes("Saídas deste recorte"));
  assert.ok(pageSource.includes('data-report-output-actions="active-tab"'));
  assert.ok(pageSource.includes('handleGeneratePdf(activeTab)'));
  assert.ok(pageSource.includes('handleGeneratePdf("consolidated")'));
  assert.ok(pageSource.includes("exportReportRows"));
  assert.ok(pageSource.includes("Total filtrado:"));
  assert.ok(pageSource.includes("Fotografia capturada em"));
  assert.ok(pageSource.includes("abrangem todos os registros, não apenas a página visível"));
  assert.ok(pageSource.includes('exportReportRows("automacao-completa.csv"'));
  assert.ok(pageSource.includes('"conversas-completo.csv"'));
  assert.ok(pageSource.includes('exportReportRows("medicao-completa.csv"'));
  assert.ok(pageSource.includes('["Atendimentos concluídos", item.name'));
  assert.ok(pageSource.includes("receptiveMeasurementRows"));
  assert.ok(pageSource.includes("activeMeasurementRows"));
  assert.ok(!pageSource.includes('"Indisponível por sessão"'));
  assert.ok(!pageSource.includes('item.maskedContact ?? "Anonimizado", "", receptiveSessionReport?.total'));
  assert.ok(!pageSource.includes(">CSV completo</button>"));
  assert.ok(!pageSource.includes(">CSV receptivo</button>"));
  assert.ok(!pageSource.includes(">CSV ativo</button>"));
  assert.ok(pageSource.includes("assignedConversationDetailRows"));
  assert.ok(pageSource.includes("satisfactionDistributionRows"));
  assert.ok(pageSource.includes("satisfactionByAgentRows"));
  assert.ok(pageSource.includes("satisfactionByDepartmentRows"));
  assert.ok(pageSource.includes("completedDailyRows"));
  assert.ok(pageSource.includes("completedByDepartmentRows"));
  assert.ok(pageSource.includes("completedByDepartmentAgentRows"));
  assert.ok(pageSource.includes("Escolha de departamento"));
});

test("report outputs bind authority, managerial context and conservative participation labels", () => {
  assert.ok(pageSource.includes("contextualOutputsValid"));
  assert.ok(pageSource.includes("activeScopeValid"));
  assert.ok(pageSource.includes("Referência dos dados"));
  assert.ok(pageSource.includes("Total — ${context.totalLabel}"));
  assert.ok(pageSource.includes("Subtotal — ${item.label}"));
  assert.ok(pageSource.includes("Filtros aplicados"));
  assert.ok(pageSource.includes("Filtros de conversa não aplicáveis"));
  assert.ok(pageSource.includes("Automação comprovada; exclusividade indeterminada"));
  assert.ok(pageSource.includes("Humano comprovado; exclusividade indeterminada"));
  assert.ok(pageSource.includes("Evidência insuficiente"));
  assert.ok(pageSource.includes("stableConversationSnapshot"));
  assert.ok(pageSource.includes("stableSatisfactionSnapshot"));
  assert.ok(pageSource.includes("conversationMatchesRequest"));
  assert.ok(pageSource.includes('range: "custom" as const'));
  assert.ok(pageSource.includes('totalLabel: "ciclos/protocolos"'));
  assert.ok(pageSource.includes('totalLabel: "respostas"'));
  assert.ok(pageSource.includes("readback completo antes e depois do CSV HTTP"));
  assert.ok(pageSource.includes("não constitui atomicidade transacional"));
  assert.ok(pageSource.includes("completedServiceSnapshotKey === currentCompletedServiceKey"));
  assert.ok(pageSource.includes("satisfactionSnapshotKey === currentSatisfactionKey"));
  assert.ok(pageSource.includes("protocolCsv.replace"));
  assert.ok(pageSource.includes("conversation_export_snapshot_changed"));
  assert.ok(pageSource.includes("satisfaction_export_snapshot_changed"));
  assert.ok(pageSource.includes("prependCsvContext(csv, exportedContext)"));
  assert.ok(pageSource.includes("Atendimentos concluídos por setor"));
  assert.ok(pageSource.includes("Autoridade independente de atendimentos concluídos"));
  assert.ok(!pageSource.includes("Participação comprovada; exclusividade indeterminada"));
});

test("tenant management surface is transport neutral and hides provider internals", () => {
  assert.ok(pageSource.includes('id: "measurement"'));
  assert.ok(pageSource.includes("Conversas operacionais"));
  assert.ok(pageSource.includes('kind === "receptive" ? "Sessões receptivas" : "Mensagens Utility"'));
  assert.ok(pageSource.includes('`${subject} faturáveis`'));
  assert.ok(pageSource.includes("evidência insuficiente"));
  assert.ok(pageSource.includes('equivalence === "proven"'));
  assert.ok(pageSource.includes("contractualSnapshotsMatch"));
  assert.ok(pageSource.includes("contractual_measurement_snapshot_changed"));
  assert.ok(pageSource.includes("Resultado contratual indisponível"));
  assert.ok(pageSource.includes("contractualAuthority"));
  assert.ok(!pageSource.includes("Custo Meta estimado"));
  assert.ok(!pageSource.includes("metaEstimatedCostUsd"));
  assert.ok(!pageSource.includes("fetchAppMetaUsageMonthlyReport"));
  assert.ok(!pageSource.includes("não configurado"));
  assert.ok(!pageSource.includes("Nenhuma política de billing foi alterada."));
  assert.ok(!pageSource.includes("Mantém separadas conversas operacionais"));
  assert.ok(!pageSource.includes('>Código interno</th>'));
  assert.ok(pageSource.includes("Conversas atribuídas — detalhamento"));
});

test("measurement uses one visible competence authority and keeps screen CSV and print projections aligned", () => {
  assert.ok(pageSource.includes("currentCompetenceMonth"));
  assert.ok(pageSource.includes("contractualMonthToOperationalBounds"));
  assert.ok(pageSource.includes('activeTab === "measurement" ? ('));
  assert.ok(pageSource.includes('<span className="text-white/70">Competência</span>'));
  assert.ok(!pageSource.includes("Mês de competência"));
  assert.ok(!pageSource.includes("billingMonth"));
  assert.ok(pageSource.includes("receptiveSessionReport.rows.map"));
  assert.ok(pageSource.includes("Total contratual — sessões receptivas"));
  assert.ok(pageSource.includes("Total de registros detalhados — sessões receptivas"));
  assert.ok(pageSource.includes("Total — campanhas e mensagens ativas"));
  assert.ok(pageSource.includes("ReportTableFooter"));
  assert.ok(pageSource.includes("report-table-total"));
  assert.ok(pageSource.includes('activeMessageReport.summary.delivered + activeMessageReport.summary.read'));
  assert.ok(pageSource.includes('activeMessageReport.contractualAuthority.contractualEquivalence === "proven"'));
});

