"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import {
  assignedConversationTotal,
  contractualMonthToOperationalBounds,
  currentCompetenceMonth,
  dateTimeLocalToIso,
  getReportPeriodIsoBounds,
  measurementSnapshotKey,
  operationalPeriodMatchesMonthlyBounds,
  operationalPeriodCandidateCompetence,
} from "./reportPeriod";
import AppShell from "@/components/app/AppShell";
import { FeedbackToast, usePausableFeedbackAutoDismiss } from "@/components/ui/FeedbackToast";
import {
  getConversationStatusUxLabel,
  getSessionAuditStatusUxLabel,
  getSessionEndReasonUxLabel,
  getUserRoleUxLabel,
  getAppErrorUxMessage,
} from "@/lib/appUxLabels";
import {
  AppApiError,
  AppCompletedServiceReport,
  AppActiveMessageBillingReport,
  AppReceptiveSessionMonthlyReport,
  AppSession,
  AppSessionAuditReport,
  AppSessionAuditStatus,
  AppSatisfactionReport,
  clearAppSession,
  exportAppCompletedServiceReportCsv,
  exportAppConversationReportCsv,
  exportAppSessionAuditReportCsv,
  exportAppSatisfactionReportCsv,
  fetchAppActiveMessageBillingReport,
  fetchAppCompletedServiceReport,
  fetchAppConversationReport,
  fetchAppDepartments,
  fetchAppReceptiveSessionMonthlyReport,
  fetchAppRetentionConfig,
  fetchAppSatisfactionReport,
  fetchAppSessionAuditReport,
  fetchAppTenantSummary,
  fetchAppUsers,
  loadAppSession,
  saveAppSession,
  type AppTenantSummary,
} from "@/lib/appClientApi";
import type {
  AdminDepartmentItem,
  AdminUserItem,
  ConversationReportRange,
  ConversationReportResponse,
} from "@/lib/whatsappAdminApi";
import { formatUserDisplayName } from "@/lib/userDisplayName";

const REPORT_RANGES: ConversationReportRange[] = ["1d", "7d", "30d", "month"];

const RANGE_LABELS: Record<ConversationReportRange, string> = {
  "1d": "Últimas 24 horas",
  "7d": "Últimos 7 dias",
  "30d": "Últimos 30 dias",
  month: "Mês fechado anterior",
  custom: "Período exato",
};

const REPORT_CHANNELS = [
  { value: "", label: "Todos" },
  { value: "whatsapp", label: "WhatsApp" },
  { value: "messenger", label: "Facebook/Messenger" },
  { value: "instagram", label: "Instagram" },
] as const;

const AGENT_ACTIVITY_HISTORY_NOTE =
  "Mensagens por atendente usa a autoria registrada no momento do envio; mensagens históricas anteriores à captura de autoria podem não ser atribuíveis.";
const APP_SESSION_OPEN_LOOKBACK_MS = 12 * 60 * 60 * 1000;
const SESSION_STARTED_AT_FILTER_COPY =
  "Este relatório considera a data e hora de início da sessão. Uma sessão iniciada antes do período selecionado não será exibida, mesmo que continue aberta.";
const SESSION_AUDIT_DISCLAIMER_COPY =
  "Sessões refletem autenticação e atividade observada. Não representam controle de jornada.";
const REPORT_PRINT_SAFE_ROW_LIMIT = 5_000;
const HISTORICAL_DETAIL_UNAVAILABLE_COPY =
  "Detalhamento individual histórico indisponível. O total corresponde ao fechamento preservado da competência.";

type ReportsTab = "overview" | "conversations" | "automation" | "sla" | "agents" | "satisfaction" | "sessions" | "measurement" | "exports";

const REPORT_TABS: Array<{ id: ReportsTab; label: string; description: string }> = [
  { id: "overview", label: "Visão geral", description: "Resumo executivo do período" },
  { id: "conversations", label: "Conversas", description: "Volume, canais, setores e protocolos" },
  { id: "automation", label: "Automação", description: "Participação e escolhas comprovadas" },
  { id: "sla", label: "SLA de atendimento", description: "Tempos e pontos de atenção" },
  { id: "agents", label: "Atendentes", description: "Atividade humana e atribuição" },
  { id: "satisfaction", label: "Satisfação", description: "CSAT, distribuição e comentários" },
  { id: "sessions", label: "Acessos/Sessões", description: "Auditoria de autenticação" },
  { id: "measurement", label: "Medição", description: "Uso e unidades contratuais" },
  { id: "exports", label: "Exportações", description: "CSV e impressão/PDF" },
];

const CURRENT_STATE_BASIS = "Estado operacional na consulta, fora da janela histórica. A referência indica a leitura do relatório.";
const REPORT_TEMPORAL_BASIS: Record<ReportsTab, string> = {
  overview: "Conversas e tempos pelo início da conversa. Atribuições pelos eventos do ciclo. Atendimentos concluídos pela hora de fechamento. " + CURRENT_STATE_BASIS,
  conversations: "Volume pelo início da conversa e detalhe por ciclo/protocolo. Concluídos pelo fechamento, com o setor registrado nessa hora. A situação indica estado atual ou estado no fechamento, conforme a linha.",
  automation: "Participação e primeira escolha comprovadas por ciclo/protocolo do recorte. Participações humana e automatizada podem se sobrepor.",
  sla: "Médias e violações para as conversas iniciadas no período, conforme a regra de SLA da consulta. " + CURRENT_STATE_BASIS,
  agents: "Mensagens pela hora do envio, atribuições pelos eventos do ciclo e concluídos pela hora, setor e responsável do fechamento.",
  satisfaction: "Pesquisas criadas no período. Respostas vinculadas disponíveis na consulta podem ter sido recebidas depois do fim do período.",
  sessions: "Histórico pelo início da sessão; situação observada na consulta. Sessões abertas agora usam uma janela própria de 12 horas.",
  measurement: "Competência mensal e fuso da autoridade. Conversas operacionais, sessões receptivas e unidades contratuais de mensagens têm critérios próprios.",
  exports: "Cada saída identifica seu período, unidade, critérios de contagem e a referência da consulta, quando disponível.",
};

const SATISFACTION_SCORE_LABELS = [
  { score: 5, label: "Muito Satisfeito", tone: "ok" },
  { score: 4, label: "Satisfeito", tone: "ok" },
  { score: 3, label: "Neutro", tone: "neutral" },
  { score: 2, label: "Insatisfeito", tone: "warn" },
  { score: 1, label: "Muito Insatisfeito", tone: "risk" },
] as const;

function canAccessReports(role: string) {
  const normalized = role.trim().toUpperCase();
  return normalized === "SUPERVISOR" || normalized === "ADMIN";
}

function isAdminRole(role: string) {
  return role.trim().toUpperCase() === "ADMIN";
}

function isSupervisorRole(role: string) {
  return role.trim().toUpperCase() === "SUPERVISOR";
}

function formatSeconds(value: number | null) {
  if (value === null || value === undefined) return "-";
  if (value < 60) return `${value}s`;
  const minutes = Math.floor(value / 60);
  const seconds = value % 60;
  if (minutes < 60) return seconds > 0 ? `${minutes}m ${seconds}s` : `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`;
}

function formatObservedDuration(value: number | null) {
  return value === null || value === undefined ? "Em aberto" : formatSeconds(value);
}

const SESSION_ROLE_FILTERS = [
  { value: "", label: "Todos" },
  { value: "ADMIN", label: "Administrador" },
  { value: "SUPERVISOR", label: "Supervisor" },
  { value: "AGENT", label: "Atendente" },
] as const;

const SESSION_STATUS_FILTERS: Array<{ value: "" | AppSessionAuditStatus; label: string }> = [
  { value: "", label: "Todas" },
  { value: "OPEN", label: "Abertas" },
  { value: "CLOSED", label: "Encerradas" },
  { value: "EXPIRED", label: "Expiradas" },
];

function toDateTimeLocalValue(date: Date) {
  const offsetMs = date.getTimezoneOffset() * 60 * 1000;
  return new Date(date.getTime() - offsetMs).toISOString().slice(0, 16);
}

function formatDateTime(value?: string | null) {
  if (!value) return "-";
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "-";
  return new Intl.DateTimeFormat("pt-BR", {
    dateStyle: "short",
    timeStyle: "short",
  }).format(date);
}

function formatPercent(value?: number | null) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "-";
  return new Intl.NumberFormat("pt-BR", {
    style: "percent",
    minimumFractionDigits: 0,
    maximumFractionDigits: 1,
  }).format(value);
}

function formatScore(value?: number | null) {
  if (typeof value !== "number" || !Number.isFinite(value)) return "-";
  return new Intl.NumberFormat("pt-BR", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 2,
  }).format(value);
}

function formatCompetenceMonth(value: string) {
  if (!/^\d{4}-\d{2}$/.test(value)) return "Competência inválida";
  const [year, month] = value.split("-").map(Number);
  return new Intl.DateTimeFormat("pt-BR", { month: "long", year: "numeric", timeZone: "UTC" })
    .format(new Date(Date.UTC(year, month - 1, 1)));
}

type ContractualMetricKind = "receptive" | "utility";
type ContractualEquivalence = "proven" | "not_proven" | "insufficient";
type ContractualMetricPresentation = {
  label: string;
  value: string | number;
  detail: string;
  stateLabel: string;
  historicalDetail: string | null;
};

function contractualMetricPresentation(kind: ContractualMetricKind, quantity: number | null | undefined,
  equivalence: ContractualEquivalence | null | undefined, detailAvailability?: "available" | "historical_detail_unavailable"):
  ContractualMetricPresentation {
  const subject = kind === "receptive" ? "Sessões receptivas" : "Mensagens Utility";
  if (equivalence === "proven") {
    return { label: `${subject} faturáveis`, value: quantity ?? 0,
      detail: "Autoridade contratual comprovada.", stateLabel: "comprovada",
      historicalDetail: kind === "receptive" && detailAvailability === "historical_detail_unavailable"
        ? HISTORICAL_DETAIL_UNAVAILABLE_COPY : null };
  }
  if (equivalence === "insufficient") return { label: `${subject} — evidência insuficiente`, value: "Indisponível",
    detail: "Resultado indisponível para esta competência.", stateLabel: "evidência insuficiente",
    historicalDetail: null };
  return { label: `${subject} — equivalência não comprovada`, value: "Indisponível",
    detail: "Resultado contratual indisponível.", stateLabel: "não comprovada", historicalDetail: null };
}

function contractualMetricFullDetail(presentation: ContractualMetricPresentation) {
  return [presentation.detail, presentation.historicalDetail].filter(Boolean).join(" ");
}

function contractualSnapshotsMatch(receptive: AppReceptiveSessionMonthlyReport,
  active: AppActiveMessageBillingReport) {
  const left = receptive.contractualAuthority.snapshotSha256;
  const right = active.contractualAuthority.snapshotSha256;
  return left || right ? Boolean(left && right && left === right) : true;
}

function assignedConversationTotalPresentation(report: ConversationReportResponse | null, userId?: string) {
  const loadedItems = (report?.conversations ?? [])
    .filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId)));
  const selectedAuthorityTotal = userId
    ? (report?.assignedConversationsByAgent ?? report?.byAgent ?? []).find((item) => item.userId === userId)?.conversations
    : null;
  const total = assignedConversationTotal({
    loadedItems,
    loadedCycleCount: report?.conversations?.length ?? 0,
    totalCycleCount: report?.totalCycles,
    selectedAuthorityTotal,
  });
  if (total.scope === "integral") {
    return { ...total, label: "Conversas únicas atribuídas", detail: null };
  }
  if (total.scope === "selected_authority") {
    return { ...total, label: "Conversas únicas atribuídas — autoridade integral", detail: null };
  }
  return {
    ...total,
    label: "Conversas únicas atribuídas nas linhas exibidas",
    detail: "O detalhamento está truncado; sem uma autoridade integral para o recorte, o número abrange somente as linhas exibidas.",
  };
}

function getSlaOperational(report: ConversationReportResponse | null) {
  const operational = report?.slaOperational;
  const fallback = operational?.currentStateAvailable === false || (report &&
    (report.participant || (report.initialChoiceId && report.initialChoiceFilterApplicable)))
    ? "Não aplicável" : "Indisponível";
  const showState = operational && fallback !== "Não aplicável";
  return {
    waitingFirstResponse: showState ? operational.waitingFirstResponse : fallback,
    inProgress: showState ? operational.inProgress : fallback,
    waitingUser: showState ? operational.waitingUser : fallback,
    closed: showState ? operational.closed : fallback,
    avgFirstResponseTimeSec: operational?.avgFirstResponseTimeSec ?? report?.avgFirstResponseTimeSec ?? null,
    avgResolutionTimeSec: operational?.avgResolutionTimeSec ?? report?.avgResolutionTimeSec ?? null,
  };
}

function reportDepartmentCount(report: ConversationReportResponse) {
  return report.departmentCoverage?.counted ?? report.byDepartment.reduce((sum, row) => sum + row.conversations, 0);
}

function reportCoverageNotes(report: ConversationReportResponse | null) {
  if (!report) return [];
  const notes: string[] = [];
  const timing = report.timingMetricConversationCount;
  if (typeof timing === "number" && timing < report.totalConversations) {
    notes.push(`Cobertura de tempos e SLA: ${timing} de ${report.totalConversations} conversas. Tempos de conversas parcialmente elegíveis não são atribuídos a ciclos isolados.`);
  }
  const departments = report.departmentCoverage;
  if (departments?.omitted) {
    notes.push(`Cobertura por setor: ${departments.counted} de ${report.totalConversations} conversas. ${departments.omitted} sem setor único no recorte autorizado.`);
  }
  const legacy = report.legacyClosureCoverage;
  if (legacy?.retained) {
    notes.push(`Ciclos legados preservados na seleção de escopo da conversa: ${legacy.retained}. O setor do cadastro não comprova o setor no fechamento.`);
  }
  if (legacy?.omittedWithoutAuthority) {
    notes.push(`Ciclos encerrados excluídos na seleção de escopo, antes dos demais filtros, por falta de autoridade histórica: ${legacy.omittedWithoutAuthority}.`);
  }
  return notes;
}

function reportSlaBreaches(report: ConversationReportResponse | null) {
  if (!report || (report.totalConversations > 0 && report.timingMetricConversationCount === 0)) return "Indisponível";
  return report.slaBreaches;
}

function reportAssigneeNames(
  item: NonNullable<ConversationReportResponse["conversations"]>[number],
  userNameById: Map<string, string>
) {
  return item.assignedUserIds.map((id) => item.assignedUsers
    ? item.assignedUsers.find((user) => user.id === id)?.name ?? "Nome indisponível neste relatório"
    : userNameById.get(id) ?? "Nome indisponível neste relatório").join(", ");
}

function reportStatusReference(reference?: "current" | "closure" | null) {
  return reference === "current" ? "Estado na consulta"
    : reference === "closure" ? "Estado no fechamento" : "Referência indisponível";
}

function getSessionStatusTone(status: AppSessionAuditStatus) {
  if (status === "OPEN") return "border-sky-300/25 bg-sky-500/10 text-sky-100";
  if (status === "EXPIRED") return "border-amber-300/25 bg-amber-500/10 text-amber-100";
  return "border-emerald-300/20 bg-emerald-500/10 text-emerald-100";
}

function getReportStatusTone(status?: string | null) {
  const normalized = String(status ?? "").trim().toUpperCase();
  if (normalized === "WAITING") return "border-amber-300/25 bg-amber-500/10 text-amber-100";
  if (normalized === "IN_PROGRESS") return "border-sky-300/25 bg-sky-500/10 text-sky-100";
  if (normalized === "WAITING_USER") return "border-teal-300/25 bg-teal-500/10 text-teal-100";
  if (normalized === "CLOSED") return "border-white/15 bg-white/10 text-white/70";
  return "border-white/15 bg-white/5 text-white/65";
}

function ReportBadge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "info" | "ok" | "warn" | "risk" }) {
  const toneClass =
    tone === "info"
      ? "border-sky-300/25 bg-sky-500/10 text-sky-100"
      : tone === "ok"
        ? "border-emerald-300/25 bg-emerald-500/10 text-emerald-100"
        : tone === "warn"
          ? "border-amber-300/25 bg-amber-500/10 text-amber-100"
          : tone === "risk"
            ? "border-rose-300/25 bg-rose-500/10 text-rose-100"
            : "border-white/15 bg-white/5 text-white/70";
  return (
    <span className={`inline-flex w-fit items-center rounded-full border px-2.5 py-1 text-xs font-medium ${toneClass}`}>
      {children}
    </span>
  );
}

function KpiCard({
  label,
  value,
  detail,
  tone = "neutral",
}: {
  label: string;
  value: ReactNode;
  detail?: string;
  tone?: "neutral" | "info" | "ok" | "warn" | "risk";
}) {
  const toneClass =
    tone === "info"
      ? "border-sky-300/20 bg-sky-500/10"
      : tone === "ok"
        ? "border-emerald-300/20 bg-emerald-500/10"
        : tone === "warn"
          ? "border-amber-300/20 bg-amber-500/10"
          : tone === "risk"
            ? "border-rose-300/20 bg-rose-500/10"
            : "border-white/10 bg-white/5";
  return (
    <article className={`report-kpi-card min-w-0 rounded-lg border p-3 ${toneClass}`}>
      <p className="truncate text-xs font-medium uppercase tracking-wide text-white/55">{label}</p>
      <p className="mt-2 text-2xl font-semibold text-white">{value}</p>
      {detail ? <p className="mt-1 text-xs leading-relaxed text-white/55">{detail}</p> : null}
    </article>
  );
}

function ReportSection({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="report-section rounded-xl border border-white/10 bg-white/5">
      <div className="report-section-header flex flex-col gap-3 border-b border-white/10 px-4 py-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-sm font-semibold text-white">{title}</h2>
          {description ? <p className="mt-1 max-w-3xl text-xs leading-relaxed text-white/55">{description}</p> : null}
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap gap-2">{actions}</div> : null}
      </div>
      {children}
    </section>
  );
}

function EmptyState({ children }: { children: ReactNode }) {
  return <p className="report-empty-state p-4 text-sm text-white/65">{children}</p>;
}

function ReportTableFooter({ cells }: { cells: Array<{ value: ReactNode; align?: "left" | "right"; colSpan?: number }> }) {
  return (
    <tfoot className="border-t-2 border-white/20 bg-white/10 font-semibold text-white">
      <tr>
        {cells.map((cell, index) => (
          <td key={index} colSpan={cell.colSpan} className={`px-3 py-2 ${cell.align === "right" ? "text-right tabular-nums" : "text-left"}`}>
            {cell.value}
          </td>
        ))}
      </tr>
    </tfoot>
  );
}

function SatisfactionAggregateTable({
  titleColumn,
  rows,
  totals,
  emptyMessage,
  fallbackName,
}: {
  titleColumn: string;
  rows: AppSatisfactionReport["summary"]["byAgent"];
  totals: Pick<AppSatisfactionReport["summary"], "sent" | "responded" | "responseRate" | "averageScore" | "distribution">;
  emptyMessage: string;
  fallbackName: string;
}) {
  return rows.length ? (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[900px] text-sm">
        <thead className="bg-white/10 text-left">
          <tr>
            <th className="px-3 py-2">{titleColumn}</th>
            <th className="px-3 py-2 text-right">Pesquisas enviadas</th>
            <th className="px-3 py-2 text-right">Respostas</th>
            <th className="px-3 py-2 text-right">Taxa</th>
            <th className="px-3 py-2 text-right">Nota média</th>
            {SATISFACTION_SCORE_LABELS.map((item) => (
              <th key={item.score} className="px-3 py-2 text-right">
                {item.score} {item.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((item) => (
            <tr key={item.id} className="border-t border-white/10">
              <td className="px-3 py-2">{item.name ?? fallbackName}</td>
              <td className="px-3 py-2 text-right tabular-nums">{item.sent}</td>
              <td className="px-3 py-2 text-right tabular-nums">{item.responded}</td>
              <td className="px-3 py-2 text-right tabular-nums">{formatPercent(item.responseRate)}</td>
              <td className="px-3 py-2 text-right tabular-nums">{formatScore(item.averageScore)}</td>
              {SATISFACTION_SCORE_LABELS.map((scoreLabel) => (
                <td key={scoreLabel.score} className="px-3 py-2 text-right tabular-nums">
                  {item.distribution[String(scoreLabel.score)] ?? 0}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
        <ReportTableFooter cells={[
          { value: "Total" },
          { value: totals.sent, align: "right" },
          { value: totals.responded, align: "right" },
          { value: formatPercent(totals.responseRate), align: "right" },
          { value: formatScore(totals.averageScore), align: "right" },
          ...SATISFACTION_SCORE_LABELS.map((scoreLabel) => ({
            value: totals.distribution[String(scoreLabel.score)] ?? 0,
            align: "right" as const,
          })),
        ]} />
      </table>
    </div>
  ) : (
    <EmptyState>{emptyMessage}</EmptyState>
  );
}

function CompletedServiceBucketTable({
  titleColumn,
  rows,
  emptyMessage,
}: {
  titleColumn: string;
  rows: AppCompletedServiceReport["byAgent"];
  emptyMessage: string;
}) {
  return rows.length ? (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[480px] text-sm">
        <thead className="bg-white/10 text-left">
          <tr>
            <th className="px-3 py-2">{titleColumn}</th>
            <th className="px-3 py-2 text-right">Atendimentos concluídos</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((item) => (
            <tr key={item.id ?? `none-${item.name}`} className="border-t border-white/10">
              <td className="px-3 py-2">{item.name}</td>
              <td className="px-3 py-2 text-right tabular-nums">{item.completedCount}</td>
            </tr>
          ))}
        </tbody>
        <ReportTableFooter cells={[
          { value: "Total" },
          { value: rows.reduce((total, item) => total + item.completedCount, 0), align: "right" },
        ]} />
      </table>
    </div>
  ) : (
    <EmptyState>{emptyMessage}</EmptyState>
  );
}

function completedServiceHistoryMessage(report: AppCompletedServiceReport | null) {
  if (!report) return null;
  if (!report.availableSince) return "Este indicador ainda não possui histórico disponível.";
  return `Dados disponíveis a partir de ${formatDateTime(report.availableSince)}.`;
}

function printEmptyRow(columns: number, message = "Não há dados para o período selecionado.") {
  return `<tr><td colspan="${columns}" class="empty">${escapeHtml(message)}</td></tr>`;
}

type PrintTableFooterCell = { value: string | number | null | undefined; colSpan?: number };

function printTableRows(
  rows: Array<Array<string | number | null | undefined>>,
  columns: number,
  emptyMessage?: string,
  footerCells?: PrintTableFooterCell[],
  includeRecordCount = true
) {
  if (!rows.length) return printEmptyRow(columns, emptyMessage);
  const body = rows
    .map(
      (row) => `
        <tr>
          ${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}
        </tr>`
    )
    .join("");
  if (!includeRecordCount && !footerCells) return body;
  const footer = footerCells ?? [
    { value: "Total de registros", colSpan: Math.max(1, columns - 1) },
    { value: rows.length },
  ];
  return `${body}<tr class="report-table-total">${footer.map((cell) =>
    `<td${cell.colSpan ? ` colspan="${cell.colSpan}"` : ""}>${escapeHtml(cell.value)}</td>`).join("")}</tr>`;
}

function printMetricCards(cards: Array<{ label: string; value: string | number; tone?: "neutral" | "info" | "ok" | "warn" | "risk" }>) {
  return cards
    .map(
      (card) => `
        <div class="metric metric-${card.tone ?? "neutral"}">
          <span>${escapeHtml(card.label)}</span>
          <strong>${escapeHtml(card.value)}</strong>
        </div>`
    )
    .join("");
}

function averageObservedDuration(items: AppSessionAuditReport["items"]) {
  const durations = items
    .map((item) => item.durationObservedSec)
    .filter((value): value is number => typeof value === "number" && Number.isFinite(value));
  if (!durations.length) return null;
  return Math.round(durations.reduce((sum, value) => sum + value, 0) / durations.length);
}

function countSessionReason(items: AppSessionAuditReport["items"], reason: string) {
  return items.filter((item) => item.endReason === reason).length;
}

function escapeHtml(value: string | number | null | undefined) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

type ReportOutputCell = string | number | null | undefined;
let currentEventOutputContext: ReportOutputContext | undefined;

type ReportOutputContext = {
  organization: string;
  report: string;
  period: string;
  filters: string[];
  dataReference: string;
  generatedAt: string;
  temporalBasis: string;
  timezone: string;
  total: number;
  totalLabel: string;
  subtotals?: Array<{ label: string; value: ReportOutputCell }>;
  limitations?: string[];
};

function participationLabel(item: { automationProven?: boolean; humanProven?: boolean }) {
  if (item.automationProven && item.humanProven) return "Automação e humano comprovados";
  if (item.automationProven) return "Automação comprovada; exclusividade indeterminada";
  if (item.humanProven) return "Humano comprovado; exclusividade indeterminada";
  return "Evidência insuficiente";
}

function automationProfileLabel(item: { automationProfiles?: Array<"AI_ORCHESTRATOR" | "VISUAL_FLOW"> }) {
  const profiles = new Set(item.automationProfiles ?? []);
  if (profiles.has("AI_ORCHESTRATOR") && profiles.has("VISUAL_FLOW")) {
    return "IA conversacional e fluxo visual";
  }
  if (profiles.has("AI_ORCHESTRATOR")) return "IA conversacional";
  if (profiles.has("VISUAL_FLOW")) return "Fluxo visual";
  return "Perfil indisponível";
}

function initialChoiceEvidenceLabel(item: {
  initialChoiceEvidence?: "proven" | "not_applicable" | "unavailable";
  automationChoice?: { optionLabel?: string | null } | null;
}) {
  if (item.initialChoiceEvidence === "not_applicable") return "Não aplicável";
  if (item.initialChoiceEvidence === "unavailable") return "Indisponível";
  if (item.initialChoiceEvidence === "proven") {
    return item.automationChoice?.optionLabel?.trim() || "Indisponível";
  }
  return item.automationChoice?.optionLabel?.trim() || "Indisponível";
}

function outputContextRows(context: ReportOutputContext): ReportOutputCell[][] {
  return [
    ["Organização", context.organization],
    ["Relatório", context.report],
    ["Período / competência", context.period],
    ["Filtros aplicados", context.filters.length ? context.filters.join("; ") : "Nenhum filtro adicional"],
    ["Critério temporal", context.temporalBasis],
    ["Fuso de exibição", context.timezone],
    ["Referência dos dados", context.dataReference],
    ["Gerado em", context.generatedAt],
    [`Total — ${context.totalLabel}`, context.total],
    ...(context.subtotals ?? []).map((item) => [`Subtotal — ${item.label}`, item.value]),
    ["Limitações", context.limitations?.length ? context.limitations.join("; ") : "Nenhuma limitação adicional declarada"],
  ];
}

function prependCsvContext(csv: string, context?: ReportOutputContext) {
  if (!context) return csv;
  const quote = (value: ReportOutputCell) => {
    const raw = String(value ?? "");
    const protectedValue = /^[=+\-@]/.test(raw) ? `'${raw}` : raw;
    return `"${protectedValue.replaceAll('"', '""')}"`;
  };
  const prefix = outputContextRows(context).map((row) => row.map(quote).join(",")).join("\r\n");
  return `\uFEFF${prefix}\r\n\r\n${csv.replace(/^\uFEFF/, "")}`;
}

function serializeCsvRows(rows: ReportOutputCell[][]) {
  const quote = (value: ReportOutputCell) => {
    const raw = String(value ?? "");
    const protectedValue = /^[=+\-@]/.test(raw) ? `'${raw}` : raw;
    return `"${protectedValue.replaceAll('"', '""')}"`;
  };
  return rows.map((row) => row.map(quote).join(",")).join("\r\n");
}

function reportAuthorityKey(values: {
  from: string | null;
  to: string | null;
  channel?: string | null;
  departmentId?: string | null;
  userId?: string | null;
  participant?: string | null;
  initialChoiceId?: string | null;
}) {
  return JSON.stringify(values);
}

function stableConversationSnapshot(report: ConversationReportResponse) {
  return JSON.stringify({ ...report, generatedAt: undefined, dataAsOf: undefined });
}

function conversationMatchesRequest(
  report: ConversationReportResponse,
  expected: {
    from: string;
    to: string;
    channel: string | null;
    departmentId: string | null;
    userId: string | null;
    participant: "automation" | null;
    initialChoiceId: string | null;
  }
) {
  return (
    report.periodFrom != null &&
    report.periodTo != null &&
    Date.parse(report.periodFrom) === Date.parse(expected.from) &&
    Date.parse(report.periodTo) === Date.parse(expected.to) &&
    (report.channel ?? null) === expected.channel &&
    report.departmentId === expected.departmentId &&
    report.userId === expected.userId &&
    (report.participant ?? null) === expected.participant &&
    (report.initialChoiceId ?? null) === expected.initialChoiceId
  );
}

function stableSatisfactionSnapshot(report: AppSatisfactionReport) {
  return JSON.stringify({
    filters: report.filters,
    summary: report.summary,
    rows: report.rows,
    total: report.total,
  });
}

function satisfactionMatchesRequest(
  report: AppSatisfactionReport,
  expected: { from: string; to: string; channel: string | null; departmentId: string | null; userId: string | null }
) {
  return (
    report.filters.from !== null &&
    report.filters.to !== null &&
    Date.parse(report.filters.from) === Date.parse(expected.from) &&
    Date.parse(report.filters.to) === Date.parse(expected.to) &&
    report.filters.channel === expected.channel &&
    report.filters.departmentId === expected.departmentId &&
    report.filters.assignedUserId === expected.userId
  );
}

function completedServiceMatchesRequest(
  report: AppCompletedServiceReport,
  expected: { from: string; to: string; departmentId: string | null; userId: string | null }
) {
  return (
    Date.parse(report.periodFrom) === Date.parse(expected.from) &&
    report.periodTo !== null &&
    Date.parse(report.periodTo) === Date.parse(expected.to) &&
    report.departmentId === expected.departmentId &&
    report.assignedUserId === expected.userId
  );
}

function exportReportRows(fileName: string, headers: string[], rows: ReportOutputCell[][], context = currentEventOutputContext) {
  if (rows.length > REPORT_PRINT_SAFE_ROW_LIMIT) {
    window.dispatchEvent(new CustomEvent("converta:report-output-limit"));
    return false;
  }
  const quote = (value: ReportOutputCell) => {
    const raw = String(value ?? "");
    const protectedValue = /^[=+\-@]/.test(raw) ? `'${raw}` : raw;
    return `"${protectedValue.replaceAll('"', '""')}"`;
  };
  const contextualRows = context ? [...outputContextRows(context), [], headers, ...rows] : [headers, ...rows];
  const csv = `\uFEFF${contextualRows.map((row) => row.map(quote).join(",")).join("\r\n")}`;
  const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = fileName;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
  return true;
}

export default function AppReportsPage() {
  const router = useRouter();
  const [session, setSession] = useState<AppSession | null>(null);
  const [users, setUsers] = useState<AdminUserItem[]>([]);
  const [departments, setDepartments] = useState<AdminDepartmentItem[]>([]);
  const [range, setRange] = useState<ConversationReportRange>("7d");
  const [periodMode, setPeriodMode] = useState<"preset" | "custom">("preset");
  const [customFrom, setCustomFrom] = useState(() => toDateTimeLocalValue(new Date(Date.now() - 7 * 24 * 60 * 60 * 1000)));
  const [customTo, setCustomTo] = useState(() => toDateTimeLocalValue(new Date()));
  const [dedupe, setDedupe] = useState(false);
  const [channel, setChannel] = useState("");
  const [userId, setUserId] = useState("");
  const [participantFilter, setParticipantFilter] = useState<"" | "automation">("");
  const [initialChoiceId, setInitialChoiceId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [loading, setLoading] = useState(true);
  const [exporting, setExporting] = useState(false);
  const [exportingSessions, setExportingSessions] = useState(false);
  const [exportingSatisfaction, setExportingSatisfaction] = useState(false);
  const [exportingCompletedServices, setExportingCompletedServices] = useState<"by-agent" | "department-agent" | "detail" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [report, setReport] = useState<ConversationReportResponse | null>(null);
  const [satisfactionReport, setSatisfactionReport] = useState<AppSatisfactionReport | null>(null);
  const [satisfactionLoading, setSatisfactionLoading] = useState(false);
  const [satisfactionSnapshotKey, setSatisfactionSnapshotKey] = useState<string | null>(null);
  const [satisfactionPage, setSatisfactionPage] = useState(1);
  const [sessionReport, setSessionReport] = useState<AppSessionAuditReport | null>(null);
  const [completedServiceReport, setCompletedServiceReport] = useState<AppCompletedServiceReport | null>(null);
  const [completedServiceLoading, setCompletedServiceLoading] = useState(false);
  const [completedServiceSnapshotKey, setCompletedServiceSnapshotKey] = useState<string | null>(null);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [sessionFrom, setSessionFrom] = useState(() => toDateTimeLocalValue(new Date(Date.now() - 7 * 24 * 60 * 60 * 1000)));
  const [sessionTo, setSessionTo] = useState(() => toDateTimeLocalValue(new Date()));
  const [sessionUserId, setSessionUserId] = useState("");
  const [sessionRole, setSessionRole] = useState("");
  const [sessionStatus, setSessionStatus] = useState<"" | AppSessionAuditStatus>("");
  const [sessionOpenNowMode, setSessionOpenNowMode] = useState(false);
  const [sessionPage, setSessionPage] = useState(1);
  const [retentionDays, setRetentionDays] = useState<number | null>(null);
  const [tenant, setTenant] = useState<AppTenantSummary | null>(null);
  const [activeTab, setActiveTab] = useState<ReportsTab>("overview");
  const measurementTabActive = activeTab === "measurement";
  const [competenceMonth, setCompetenceMonth] = useState(() => currentCompetenceMonth());
  const [receptiveSessionReport, setReceptiveSessionReport] = useState<AppReceptiveSessionMonthlyReport | null>(null);
  const [activeMessageReport, setActiveMessageReport] = useState<AppActiveMessageBillingReport | null>(null);
  const measurementAuthorityBounds = useMemo(() => activeMessageReport
    ? contractualMonthToOperationalBounds({
        competence: competenceMonth,
        authorityMonth: activeMessageReport.month,
        fromInclusive: activeMessageReport.from,
        toExclusive: activeMessageReport.to,
        quantityEvidence: activeMessageReport.contractualAuthority.quantityEvidence,
      })
    : null, [activeMessageReport, competenceMonth]);
  const receptiveContractualPresentation = contractualMetricPresentation("receptive",
    receptiveSessionReport?.summary.sessionCount,
    receptiveSessionReport?.contractualAuthority.contractualEquivalence,
    receptiveSessionReport?.contractualAuthority.detailAvailability);
  const utilityContractualPresentation = contractualMetricPresentation("utility",
    activeMessageReport?.summary.billableDelivered,
    activeMessageReport?.contractualAuthority.contractualEquivalence);
  const [measurementLoading, setMeasurementLoading] = useState(false);
  const outputGenerationKey = JSON.stringify({
    activeTab, competenceMonth, periodMode, range, customFrom, customTo, channel, departmentId, userId,
    participantFilter, initialChoiceId, report: report ? stableConversationSnapshot(report) : null,
    sessionFrom, sessionTo, sessionUserId, sessionRole, sessionStatus, sessionOpenNowMode,
    sessionReport, satisfactionReport, completedServiceReport,
    measurement: receptiveSessionReport && activeMessageReport
      ? measurementSnapshotKey(receptiveSessionReport, activeMessageReport)
      : null,
  });
  const outputGenerationKeyRef = useRef(outputGenerationKey);
  outputGenerationKeyRef.current = outputGenerationKey;

  const handleUnauthorized = useCallback(() => {
    clearAppSession();
    router.replace("/app/login");
  }, [router]);

  useEffect(() => {
    const reportPrintBlocked = () => setError("Não foi possível abrir a janela de impressão. Verifique o bloqueador de pop-ups.");
    const reportOutputLimit = () => setError(`O recorte excede o limite seguro de ${REPORT_PRINT_SAFE_ROW_LIMIT.toLocaleString("pt-BR")} registros. Refine os filtros; nenhuma saída parcial foi gerada.`);
    window.addEventListener("converta:report-print-blocked", reportPrintBlocked);
    window.addEventListener("converta:report-output-limit", reportOutputLimit);
    return () => {
      window.removeEventListener("converta:report-print-blocked", reportPrintBlocked);
      window.removeEventListener("converta:report-output-limit", reportOutputLimit);
    };
  }, []);

  useEffect(() => {
    const stored = loadAppSession();
    if (!stored?.token) {
      router.replace("/app/login");
      return;
    }
    if (!canAccessReports(stored.user.role)) {
      router.replace("/app/inbox");
      return;
    }
    setSession(stored);
    saveAppSession(stored);
  }, [router]);

  useEffect(() => {
    const search = new URLSearchParams(window.location.search);
    const rawTab = search.get("tab");
    const rawCompetence = search.get("competence");
    if (REPORT_TABS.some((item) => item.id === rawTab)) {
      setActiveTab(rawTab as ReportsTab);
    }
    if (/^\d{4}-(0[1-9]|1[0-2])$/.test(rawCompetence ?? "")) setCompetenceMonth(rawCompetence!);
  }, []);

  const handleTabChange = useCallback((tab: ReportsTab) => {
    setActiveTab(tab);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", tab);
    if (tab === "measurement") url.searchParams.set("competence", competenceMonth);
    window.history.replaceState(null, "", `${url.pathname}?${url.searchParams.toString()}`);
  }, [competenceMonth]);

  const handleCompetenceChange = useCallback((value: string) => {
    setCompetenceMonth(value);
    const url = new URL(window.location.href);
    url.searchParams.set("tab", "measurement");
    url.searchParams.set("competence", value);
    window.history.replaceState(null, "", `${url.pathname}?${url.searchParams.toString()}`);
  }, []);

  const toastHandlers = usePausableFeedbackAutoDismiss(Boolean(error || success), () => {
      setError(null);
      setSuccess(null);
    });

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    Promise.all([fetchAppUsers(session), fetchAppDepartments(session, { purpose: "reports" }), fetchAppTenantSummary(session)])
      .then(([usersResponse, departmentsResponse, tenantResponse]) => {
        if (cancelled) return;
        setUsers(usersResponse.items);
        setDepartments(departmentsResponse.items);
        setTenant(tenantResponse.tenant);
      })
      .catch((err) => {
        if (cancelled) return;
        const typed = err as AppApiError;
        if (typed.status === 401) {
          handleUnauthorized();
          return;
        }
        setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar os filtros do relatório." }));
      });
    return () => {
      cancelled = true;
    };
  }, [handleUnauthorized, session]);

  useEffect(() => {
    if (!session || !isAdminRole(session.user.role)) return;
    let cancelled = false;
    fetchAppRetentionConfig(session)
      .then((response) => {
        if (!cancelled) setRetentionDays(response.retentionDays);
      })
      .catch(() => {
        if (!cancelled) setRetentionDays(null);
      });
    return () => {
      cancelled = true;
    };
  }, [session]);

  useEffect(() => {
    if (!session || !/^\d{4}-(0[1-9]|1[0-2])$/.test(competenceMonth)) {
      setReceptiveSessionReport(null);
      setActiveMessageReport(null);
      setMeasurementLoading(false);
      return;
    }
    let cancelled = false;
    setReceptiveSessionReport(null);
    setActiveMessageReport(null);
    setMeasurementLoading(true);
    Promise.allSettled([
      fetchAppReceptiveSessionMonthlyReport(session, competenceMonth),
      fetchAppActiveMessageBillingReport(session, competenceMonth),
    ]).then(([receptiveResult, activeResult]) => {
      if (cancelled) return;
      if ((receptiveResult.status === "fulfilled" && receptiveResult.value.month !== competenceMonth) ||
        (activeResult.status === "fulfilled" && activeResult.value.month !== competenceMonth)) {
        setError("A medição recebida não corresponde à competência selecionada.");
        return;
      }
      if (receptiveResult.status === "fulfilled" && activeResult.status === "fulfilled" &&
        !contractualSnapshotsMatch(receptiveResult.value, activeResult.value)) {
        setReceptiveSessionReport(null); setActiveMessageReport(null);
        setError("A medição mudou entre as leituras. Atualize para obter uma fotografia coerente.");
        return;
      }
      setReceptiveSessionReport(receptiveResult.status === "fulfilled" ? receptiveResult.value : null);
      setActiveMessageReport(activeResult.status === "fulfilled" ? activeResult.value : null);
      const rejected = [receptiveResult, activeResult].filter((item) => item.status === "rejected");
      if (rejected.length) {
        const typed = (rejected[0] as PromiseRejectedResult).reason as AppApiError;
        if (typed.status === 401) handleUnauthorized();
        else setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar todos os resultados da competência." }));
      }
    }).finally(() => {
      if (!cancelled) setMeasurementLoading(false);
    });
    return () => { cancelled = true; };
  }, [competenceMonth, handleUnauthorized, session]);

  useEffect(() => {
    if (!session) return;
    if (measurementTabActive && !measurementAuthorityBounds) {
      setLoading(measurementLoading);
      setReport(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    if (!measurementTabActive) setError(null);
    const fromIso = measurementTabActive ? measurementAuthorityBounds?.from ?? null
      : periodMode === "custom" ? dateTimeLocalToIso(customFrom) : null;
    const toIso = measurementTabActive ? measurementAuthorityBounds?.to ?? null
      : periodMode === "custom" ? dateTimeLocalToIso(customTo) : null;
    if (periodMode === "custom" && (!fromIso || !toIso || Date.parse(fromIso) > Date.parse(toIso))) {
      setLoading(false);
      setReport(null);
      setError("Informe um período exato válido.");
      return;
    }
    fetchAppConversationReport(session, {
      range: measurementTabActive || periodMode === "custom" ? "custom" : range,
      from: fromIso,
      to: toIso,
      dedupe,
      channel: channel || null,
      userId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
    })
      .then((response) => {
        if (cancelled) return;
        setReport(response);
        if (!isAdminRole(session.user.role) && !isSupervisorRole(session.user.role)) {
          setDepartmentId(response.departmentId || "");
        }
      })
      .catch((err) => {
        if (cancelled) return;
        const typed = err as AppApiError;
        if (typed.status === 401) {
          handleUnauthorized();
          return;
        }
        if (typed.status === 403) {
          router.replace("/app/inbox");
          return;
        }
        setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar o relatório." }));
        setReport(null);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [channel, customFrom, customTo, dedupe, departmentId, handleUnauthorized, initialChoiceId, measurementAuthorityBounds, measurementLoading, measurementTabActive, participantFilter, periodMode, range, router, session, userId]);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    const { from, to } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    if (!from || !to || Date.parse(from) > Date.parse(to)) {
      setSatisfactionReport(null);
      setSatisfactionSnapshotKey(null);
      setError("Informe um período exato válido para satisfação.");
      return;
    }
    const expected = {
      from,
      to,
      channel: channel || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      userId: userId || null,
    };
    const requestKey = reportAuthorityKey({
      ...expected,
      from: periodMode === "custom" ? from : `range:${range}`,
      to: periodMode === "custom" ? to : null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
    });
    setSatisfactionLoading(true);
    fetchAppSatisfactionReport(session, {
      from,
      to,
      channel: channel || null,
      assignedUserId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      page: satisfactionPage,
      limit: 25,
    })
      .then((response) => {
        if (cancelled) return;
        if (!satisfactionMatchesRequest(response, expected)) {
          setSatisfactionReport(null);
          setSatisfactionSnapshotKey(null);
          setError("A autoridade de satisfação não corresponde ao recorte atual.");
          return;
        }
        setSatisfactionReport(response);
        setSatisfactionSnapshotKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        const typed = err as AppApiError;
        if (typed.status === 401) {
          handleUnauthorized();
          return;
        }
        if (typed.status === 403) {
          router.replace("/app/inbox");
          return;
        }
        setSatisfactionReport(null);
        setSatisfactionSnapshotKey(null);
        setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar o relatório de satisfação." }));
      })
      .finally(() => {
        if (!cancelled) setSatisfactionLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [channel, customFrom, customTo, departmentId, handleUnauthorized, initialChoiceId, participantFilter, periodMode, range, router, satisfactionPage, session, userId]);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    const { from, to } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    if (!from || !to || Date.parse(from) > Date.parse(to)) {
      setCompletedServiceReport(null);
      setCompletedServiceSnapshotKey(null);
      setError("Informe um período válido para atendimentos concluídos.");
      return;
    }
    const expected = {
      from,
      to,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      userId: userId || null,
    };
    const requestKey = reportAuthorityKey({
      ...expected,
      from: periodMode === "custom" ? from : `range:${range}`,
      to: periodMode === "custom" ? to : null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
    });
    setCompletedServiceLoading(true);
    fetchAppCompletedServiceReport(session, {
      from,
      to,
      assignedUserId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      details: true,
    })
      .then((response) => {
        if (cancelled) return;
        if (!completedServiceMatchesRequest(response, expected)) {
          setCompletedServiceReport(null);
          setCompletedServiceSnapshotKey(null);
          setError("A autoridade de atendimentos concluídos não corresponde ao recorte atual.");
          return;
        }
        setCompletedServiceReport(response);
        setCompletedServiceSnapshotKey(requestKey);
      })
      .catch((err) => {
        if (cancelled) return;
        const typed = err as AppApiError;
        if (typed.status === 401) {
          handleUnauthorized();
          return;
        }
        if (typed.status === 403) {
          router.replace("/app/inbox");
          return;
        }
        setCompletedServiceReport(null);
        setCompletedServiceSnapshotKey(null);
        setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar atendimentos concluídos." }));
      })
      .finally(() => {
        if (!cancelled) setCompletedServiceLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [customFrom, customTo, departmentId, handleUnauthorized, initialChoiceId, participantFilter, periodMode, range, router, session, userId]);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    const fromIso = sessionOpenNowMode
      ? new Date(Date.now() - APP_SESSION_OPEN_LOOKBACK_MS).toISOString()
      : dateTimeLocalToIso(sessionFrom);
    const toIso = sessionOpenNowMode ? new Date().toISOString() : dateTimeLocalToIso(sessionTo);
    if (!fromIso || !toIso || Date.parse(fromIso) > Date.parse(toIso)) {
      setSessionReport(null);
      setError("Informe um período válido para Acessos/Sessões.");
      return;
    }
    setSessionsLoading(true);
    fetchAppSessionAuditReport(session, {
      from: fromIso,
      to: toIso,
      userId: sessionUserId || null,
      role: sessionRole || null,
      status: sessionOpenNowMode ? "OPEN" : sessionStatus || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      page: sessionPage,
      limit: 25,
    })
      .then((response) => {
        if (!cancelled) setSessionReport(response);
      })
      .catch((err) => {
        if (cancelled) return;
        const typed = err as AppApiError;
        if (typed.status === 401) {
          handleUnauthorized();
          return;
        }
        if (typed.status === 403) {
          router.replace("/app/inbox");
          return;
        }
        setSessionReport(null);
        setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar acessos/sessões." }));
      })
      .finally(() => {
        if (!cancelled) setSessionsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [departmentId, handleUnauthorized, router, session, sessionFrom, sessionOpenNowMode, sessionPage, sessionRole, sessionStatus, sessionTo, sessionUserId]);

  useEffect(() => {
    setSessionPage(1);
  }, [sessionFrom, sessionOpenNowMode, sessionRole, sessionStatus, sessionTo, sessionUserId]);

  useEffect(() => {
    setSatisfactionPage(1);
  }, [channel, customFrom, customTo, departmentId, initialChoiceId, participantFilter, periodMode, range, userId]);

  useEffect(() => {
    if (report && report.initialChoiceFilterApplicable === false && initialChoiceId) {
      setInitialChoiceId("");
    }
  }, [initialChoiceId, report]);

  const userNameById = useMemo(
    () => new Map(users.map((item) => [item.id, formatUserDisplayName(item.name, item.email)])),
    [users]
  );
  const visibleReportUsers = useMemo(() => {
    if (!session || isAdminRole(session.user.role)) return users;
    if (!isSupervisorRole(session.user.role)) return users;
    const allowedDepartmentIds = new Set((departmentId ? [departmentId] : departments.map((item) => item.id)).filter(Boolean));
    return users.filter((item) =>
      (item.departmentIds ?? []).some((currentDepartmentId) => allowedDepartmentIds.has(currentDepartmentId))
    );
  }, [departmentId, departments, session, users]);
  const sessionOpenCountInResult = useMemo(
    () => sessionReport?.items.filter((item) => item.status === "OPEN").length ?? 0,
    [sessionReport]
  );

  useEffect(() => {
    if (!session || isAdminRole(session.user.role)) return;
    const visibleUserIds = new Set(visibleReportUsers.map((item) => item.id));
    if (userId && !visibleUserIds.has(userId)) setUserId("");
    if (sessionUserId && !visibleUserIds.has(sessionUserId)) setSessionUserId("");
  }, [session, sessionUserId, userId, visibleReportUsers]);

  const handleExport = async () => {
    if (!session) return;
    const outputContextAtInvocation = currentEventOutputContext;
    setExporting(true);
    setError(null);
    setSuccess(null);
    try {
      const fromIso = periodMode === "custom" ? dateTimeLocalToIso(customFrom) : null;
      const toIso = periodMode === "custom" ? dateTimeLocalToIso(customTo) : null;
      const csv = await exportAppConversationReportCsv(session, {
        range: periodMode === "custom" ? "custom" : range,
        from: fromIso,
        to: toIso,
        dedupe,
        channel: channel || null,
        userId: userId || null,
        participant: participantFilter || null,
        initialChoiceId: initialChoiceId || null,
        departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      });
      const blob = new Blob([prependCsvContext(csv, outputContextAtInvocation)], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `conversation-report-app-${periodMode === "custom" ? "custom" : range}${dedupe ? "-dedupe" : ""}.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setSuccess("CSV exportado com sucesso.");
    } catch (err) {
      const typed = err as AppApiError;
      if (typed.status === 401) {
        handleUnauthorized();
        return;
      }
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível exportar o CSV." }));
    } finally {
      setExporting(false);
    }
  };

  const handleExportSessions = async () => {
    if (!session) return;
    const outputContextAtInvocation = currentEventOutputContext;
    const fromIso = sessionOpenNowMode
      ? new Date(Date.now() - APP_SESSION_OPEN_LOOKBACK_MS).toISOString()
      : dateTimeLocalToIso(sessionFrom);
    const toIso = sessionOpenNowMode ? new Date().toISOString() : dateTimeLocalToIso(sessionTo);
    if (!fromIso || !toIso || Date.parse(fromIso) > Date.parse(toIso)) {
      setError("Informe um período válido para exportar Acessos/Sessões.");
      return;
    }
    setExportingSessions(true);
    setError(null);
    setSuccess(null);
    try {
      const csv = await exportAppSessionAuditReportCsv(session, {
        from: fromIso,
        to: toIso,
        userId: sessionUserId || null,
        role: sessionRole || null,
        status: sessionOpenNowMode ? "OPEN" : sessionStatus || null,
        departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      });
      const blob = new Blob([prependCsvContext(csv, outputContextAtInvocation)], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "session-audit.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setSuccess("CSV de acessos/sessões exportado com sucesso.");
    } catch (err) {
      const typed = err as AppApiError;
      if (typed.status === 401) {
        handleUnauthorized();
        return;
      }
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível exportar acessos/sessões." }));
    } finally {
      setExportingSessions(false);
    }
  };

  const fetchCompleteSatisfactionSnapshot = async (from: string, to: string) => {
    if (!session) throw new Error("missing_session");
    const params = {
      from,
      to,
      channel: channel || null,
      assignedUserId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
    };
    const first = await fetchAppSatisfactionReport(session, { ...params, page: 1, limit: 100 });
    if (!satisfactionMatchesRequest(first, {
      from,
      to,
      channel: params.channel,
      departmentId: params.departmentId,
      userId: params.assignedUserId,
    })) {
      throw new Error("satisfaction_snapshot_filter_mismatch");
    }
    if (first.total > REPORT_PRINT_SAFE_ROW_LIMIT) throw new Error("satisfaction_print_limit_exceeded");
    const pages = [first];
    for (let page = 2; page <= first.totalPages; page += 1) {
      const nextPage = await fetchAppSatisfactionReport(session, { ...params, page, limit: 100 });
      if (nextPage.total !== first.total || stableSatisfactionSnapshot({ ...nextPage, rows: [] }) !== stableSatisfactionSnapshot({ ...first, rows: [] })) {
        throw new Error("satisfaction_print_snapshot_changed");
      }
      pages.push(nextPage);
    }
    const rows = pages.flatMap((item) => item.rows);
    if (rows.length !== first.total || new Set(rows.map((item) => item.surveyId)).size !== rows.length) {
      throw new Error("satisfaction_print_incomplete");
    }
    return { ...first, page: 1, limit: Math.max(first.total, 1), totalPages: 1, rows };
  };

  const handleExportSatisfaction = async () => {
    if (!session) return;
    const { from, to } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    if (!from || !to || Date.parse(from) > Date.parse(to)) {
      setError("Informe um período válido para exportar satisfação.");
      return;
    }
    setExportingSatisfaction(true);
    setError(null);
    setSuccess(null);
    try {
      const before = await fetchCompleteSatisfactionSnapshot(from, to);
      const responseCsv = await exportAppSatisfactionReportCsv(session, {
        from,
        to,
        channel: channel || null,
        assignedUserId: userId || null,
        participant: participantFilter || null,
        initialChoiceId: initialChoiceId || null,
        departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
      });
      const after = await fetchCompleteSatisfactionSnapshot(from, to);
      if (stableSatisfactionSnapshot(before) !== stableSatisfactionSnapshot(after)) {
        throw new Error("satisfaction_export_snapshot_changed");
      }
      const exportedContext = outputContext("Satisfação", before.total, {
        period: `${formatDateTime(before.filters.from)} a ${formatDateTime(before.filters.to)}`,
        dataReference: `${formatDateTime(before.filters.from)} a ${formatDateTime(before.filters.to)}`,
        totalLabel: "respostas",
        subtotals: [
          { label: "pesquisas enviadas", value: before.summary.sent },
          { label: "respostas recebidas", value: before.summary.responded },
          { label: "respostas pendentes", value: before.summary.pending },
          { label: "pesquisas expiradas", value: before.summary.expired },
        ],
        limitations: [
          ...before.notes,
          "A API de satisfação não declara timestamp transacional; a coerência é comprovada por readback completo antes e depois do CSV HTTP.",
        ],
      });
      const scoreValues = (distribution: Record<string, number>) =>
        SATISFACTION_SCORE_LABELS.map((item) => distribution[String(item.score)] ?? 0);
      const managementRows: ReportOutputCell[][] = [
        ["Resumo", "Autoridade do recorte", before.summary.sent, before.summary.responded,
          formatPercent(before.summary.responseRate), formatScore(before.summary.averageScore), ...scoreValues(before.summary.distribution)],
        ...before.summary.byAgent.map((item) => ["Por atendente", item.name ?? "Atendente sem nome", item.sent, item.responded,
          formatPercent(item.responseRate), formatScore(item.averageScore), ...scoreValues(item.distribution)]),
        ["Total — por atendente", "Autoridade do recorte", before.summary.sent, before.summary.responded,
          formatPercent(before.summary.responseRate), formatScore(before.summary.averageScore), ...scoreValues(before.summary.distribution)],
        ...before.summary.byDepartment.map((item) => ["Por setor", item.name ?? "Setor sem nome", item.sent, item.responded,
          formatPercent(item.responseRate), formatScore(item.averageScore), ...scoreValues(item.distribution)]),
        ["Total — por setor", "Autoridade do recorte", before.summary.sent, before.summary.responded,
          formatPercent(before.summary.responseRate), formatScore(before.summary.averageScore), ...scoreValues(before.summary.distribution)],
      ];
      const managementCsv = serializeCsvRows([
        ["SEÇÃO", "IDENTIFICAÇÃO", "ENVIADAS", "RESPOSTAS", "TAXA", "MÉDIA",
          ...SATISFACTION_SCORE_LABELS.map((item) => `${item.score} ${item.label}`)],
        ...managementRows,
      ]);
      const csv = `${managementCsv}\r\n\r\n${responseCsv.replace(/^\uFEFF/, "")}`;
      const blob = new Blob([prependCsvContext(csv, exportedContext)], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "satisfaction-report.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setSuccess("CSV de satisfação exportado com sucesso.");
    } catch (err) {
      const typed = err as AppApiError;
      if (typed.status === 401) {
        handleUnauthorized();
        return;
      }
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível exportar satisfação." }));
    } finally {
      setExportingSatisfaction(false);
    }
  };

  const handleExportCompletedServices = async (view: "by-agent" | "department-agent" | "detail") => {
    if (!session) return;
    const outputContextAtInvocation = currentEventOutputContext;
    const { from, to } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    if (!from || !to || Date.parse(from) > Date.parse(to)) {
      setError("Informe um período válido para exportar atendimentos concluídos.");
      return;
    }
    if (view === "detail" && completedServiceReport?.totalCompleted === 0) {
      const historyMessage = completedServiceHistoryMessage(completedServiceReport);
      setError(
        historyMessage
          ? `Não há atendimentos detalhados disponíveis para o período selecionado. ${historyMessage}`
          : "Não há atendimentos detalhados disponíveis para o período selecionado."
      );
      return;
    }
    setExportingCompletedServices(view);
    setError(null);
    setSuccess(null);
    try {
      const csv = await exportAppCompletedServiceReportCsv(session, {
        from,
        to,
        assignedUserId: userId || null,
        participant: participantFilter || null,
        initialChoiceId: initialChoiceId || null,
        departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
        view,
      });
      const blob = new Blob([prependCsvContext(csv, outputContextAtInvocation)], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download =
        view === "detail"
          ? "completed-services-detail.csv"
          : view === "department-agent"
            ? "completed-services-department-agent.csv"
            : "completed-services-by-agent.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setSuccess("CSV de atendimentos concluídos exportado com sucesso.");
    } catch (err) {
      const typed = err as AppApiError;
      if (typed.status === 401) {
        handleUnauthorized();
        return;
      }
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível exportar atendimentos concluídos." }));
    } finally {
      setExportingCompletedServices(null);
    }
  };

  const handleGeneratePdf = async (scope: ReportsTab | "completed" | "consolidated" = "consolidated") => {
    if (!session || !report) {
      setError("Carregue um relatório antes de gerar o PDF.");
      return;
    }
    const invocationOutputGenerationKey = outputGenerationKeyRef.current;
    const displayedMeasurementSnapshot = receptiveSessionReport && activeMessageReport
      ? measurementSnapshotKey(receptiveSessionReport, activeMessageReport)
      : null;
    const consolidatedMeasurementCandidate = scope === "consolidated"
      ? operationalPeriodCandidateCompetence(report.periodFrom, report.periodTo)
      : null;
    let includeMeasurement = scope === "measurement";
    let outputMeasurementCompetence = competenceMonth;
    const popup = window.open("", "_blank", "width=960,height=720");
    if (!popup) {
      setError("Não foi possível abrir a janela do PDF. Verifique o bloqueador de pop-ups.");
      return;
    }
    popup.document.open();
    popup.document.write("<!doctype html><html lang=\"pt-BR\"><body style=\"font-family:Arial,sans-serif;padding:24px\">Preparando relatório completo...</body></html>");
    popup.document.close();

    const { from: reportFrom, to: reportTo } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    let completeSessionReport = sessionReport;
    let completeSatisfactionReport = satisfactionReport;
    let completeCompletedServiceReport = completedServiceReport;
    let completeReceptiveSessionReport = receptiveSessionReport;
    let completeActiveMessageReport = activeMessageReport;
    const needsSessions = scope === "sessions" || scope === "consolidated";
    const needsSatisfaction = scope === "satisfaction" || scope === "consolidated";
    const needsCompleted = scope === "completed" || scope === "agents" || scope === "overview" || scope === "conversations" || scope === "consolidated";
    const needsMeasurement = scope === "measurement" || Boolean(consolidatedMeasurementCandidate);
    try {
      const sessionFromIso = sessionOpenNowMode
        ? new Date(Date.now() - APP_SESSION_OPEN_LOOKBACK_MS).toISOString()
        : dateTimeLocalToIso(sessionFrom);
      const sessionToIso = sessionOpenNowMode ? new Date().toISOString() : dateTimeLocalToIso(sessionTo);
      if (needsSessions && sessionFromIso && sessionToIso) {
        const first = await fetchAppSessionAuditReport(session, {
          from: sessionFromIso,
          to: sessionToIso,
          userId: sessionUserId || null,
          role: sessionRole || null,
          status: sessionOpenNowMode ? "OPEN" : sessionStatus || null,
          departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
          page: 1,
          limit: 100,
        });
        if (first.total > REPORT_PRINT_SAFE_ROW_LIMIT) {
          throw new Error("session_print_limit_exceeded");
        }
        const pages = [first];
        for (let page = 2; page <= first.totalPages; page += 1) {
          const nextPage = await fetchAppSessionAuditReport(session, {
            from: sessionFromIso,
            to: sessionToIso,
            userId: sessionUserId || null,
            role: sessionRole || null,
            status: sessionOpenNowMode ? "OPEN" : sessionStatus || null,
            departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
            page,
            limit: 100,
          });
          if (nextPage.total !== first.total) throw new Error("session_print_snapshot_changed");
          pages.push(nextPage);
        }
        const sessionRows = pages.flatMap((item) => item.items);
        if (sessionRows.length !== first.total || new Set(sessionRows.map((item) => item.id)).size !== sessionRows.length) {
          throw new Error("session_print_incomplete");
        }
        const sessionReadbackRows: typeof sessionRows = [];
        for (let page = 1; page <= first.totalPages; page += 1) {
          const readback = await fetchAppSessionAuditReport(session, {
            from: sessionFromIso, to: sessionToIso, userId: sessionUserId || null, role: sessionRole || null,
            status: sessionOpenNowMode ? "OPEN" : sessionStatus || null,
            departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
            page, limit: 100,
          });
          if (readback.total !== first.total) throw new Error("session_print_snapshot_changed");
          sessionReadbackRows.push(...readback.items);
        }
        if (JSON.stringify(sessionReadbackRows) !== JSON.stringify(sessionRows)) {
          throw new Error("session_print_snapshot_content_changed");
        }
        completeSessionReport = { ...first, page: 1, limit: Math.max(first.total, 1), totalPages: 1, items: sessionRows };
      }
      if (needsSatisfaction && reportFrom && reportTo) {
        const firstSatisfaction = await fetchCompleteSatisfactionSnapshot(reportFrom, reportTo);
        const satisfactionReadback = await fetchCompleteSatisfactionSnapshot(reportFrom, reportTo);
        if (stableSatisfactionSnapshot(satisfactionReadback) !== stableSatisfactionSnapshot(firstSatisfaction)) {
          throw new Error("satisfaction_print_snapshot_content_changed");
        }
        completeSatisfactionReport = firstSatisfaction;
      }
      if (needsCompleted && reportFrom && reportTo) {
        const expectedCompleted = {
          from: reportFrom,
          to: reportTo,
          departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
          userId: userId || null,
        };
        completeCompletedServiceReport = await fetchAppCompletedServiceReport(session, {
          from: reportFrom,
          to: reportTo,
          assignedUserId: userId || null,
          participant: participantFilter || null,
          initialChoiceId: initialChoiceId || null,
          departmentId: isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null,
          details: true,
        });
        if (!completedServiceMatchesRequest(completeCompletedServiceReport, expectedCompleted)) {
          throw new Error("completed_service_snapshot_mismatch");
        }
      }
      if (needsMeasurement) {
        const requestedMeasurementCompetence = scope === "measurement"
          ? competenceMonth
          : consolidatedMeasurementCandidate as string;
        [completeReceptiveSessionReport, completeActiveMessageReport] = await Promise.all([
          fetchAppReceptiveSessionMonthlyReport(session, requestedMeasurementCompetence),
          fetchAppActiveMessageBillingReport(session, requestedMeasurementCompetence),
        ]);
        const completeMeasurementBounds = contractualMonthToOperationalBounds({
          competence: requestedMeasurementCompetence,
          authorityMonth: completeActiveMessageReport.month,
          fromInclusive: completeActiveMessageReport.from,
          toExclusive: completeActiveMessageReport.to,
          quantityEvidence: completeActiveMessageReport.contractualAuthority.quantityEvidence,
        });
        if (completeReceptiveSessionReport.month !== requestedMeasurementCompetence || !completeMeasurementBounds ||
          !contractualSnapshotsMatch(completeReceptiveSessionReport, completeActiveMessageReport)) {
          throw new Error("contractual_measurement_snapshot_changed");
        }
        if (scope === "measurement" && (!displayedMeasurementSnapshot ||
          measurementSnapshotKey(completeReceptiveSessionReport, completeActiveMessageReport) !== displayedMeasurementSnapshot ||
          !operationalPeriodMatchesMonthlyBounds(report.periodFrom, report.periodTo, completeMeasurementBounds))) {
          throw new Error("contractual_measurement_snapshot_changed");
        }
        if (scope === "consolidated" && operationalPeriodMatchesMonthlyBounds(
          report.periodFrom, report.periodTo, completeMeasurementBounds)) {
          includeMeasurement = true;
          outputMeasurementCompetence = requestedMeasurementCompetence;
        }
      }
      if (outputGenerationKeyRef.current !== invocationOutputGenerationKey) {
        throw new Error("report_output_context_changed");
      }
    } catch (err) {
      popup.close();
      const typed = err as AppApiError;
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível carregar o detalhamento completo para impressão." }));
      return;
    }
    const tenantName = tenant?.name || "Organização autenticada";
    const departmentLabel = departmentId
      ? departments.find((item) => item.id === departmentId)?.name ?? "Setor selecionado"
      : "Todos";
    const userLabel = userId ? userNameById.get(userId) ?? "Atendente selecionado" : "Todos";
    const channelLabel = REPORT_CHANNELS.find((item) => item.value === channel)?.label ?? "Todos";
    const periodLabel = scope === "measurement"
      ? `Competência ${formatCompetenceMonth(competenceMonth)}`
      : periodMode === "custom"
        ? `${formatDateTime(report.periodFrom)} a ${formatDateTime(report.periodTo)}`
        : RANGE_LABELS[range];
    const slaOperational = getSlaOperational(report);
    const assignedConversationRows = report.assignedConversationsByAgent ?? report.byAgent;
    const filters = [
      ["Período", periodLabel],
      ["Fuso de exibição", Intl.DateTimeFormat().resolvedOptions().timeZone],
      channel ? ["Canal", channelLabel] : null,
      departmentId ? ["Setor", departmentLabel] : null,
      userId ? ["Atendente", userLabel] : null,
      participantFilter ? ["Participação", "Automação comprovada"] : null,
      initialChoiceId ? ["Escolha inicial", initialChoiceLabel] : null,
      dedupe ? ["Duplicados", "Desconsiderados"] : null,
    ].filter((item): item is string[] => Boolean(item));
    const sessionFilters = [
      [
        "Janela de sessões",
        `${formatDateTime(completeSessionReport?.periodFrom ?? dateTimeLocalToIso(sessionFrom))} a ${formatDateTime(completeSessionReport?.periodTo ?? dateTimeLocalToIso(sessionTo))}`,
      ],
      ["Modo", sessionOpenNowMode ? "Sessões abertas agora" : "Histórico pelo início da sessão"],
      sessionUserId ? ["Usuário", userNameById.get(sessionUserId) ?? "Usuário filtrado"] : null,
      sessionRole ? ["Perfil", getUserRoleUxLabel(sessionRole)] : null,
      sessionOpenNowMode
        ? ["Situação", "Abertas"]
        : sessionStatus
          ? ["Situação", SESSION_STATUS_FILTERS.find((item) => item.value === sessionStatus)?.label ?? getSessionAuditStatusUxLabel(sessionStatus)]
          : null,
    ].filter((item): item is string[] => Boolean(item));
    const sessionItems = completeSessionReport?.items ?? [];
    const sessionOpenCount = sessionItems.filter((item) => item.status === "OPEN").length;
    const sessionClosedCount = sessionItems.filter((item) => item.status === "CLOSED").length;
    const sessionExpiredCount = sessionItems.filter((item) => item.status === "EXPIRED").length;
    const sessionRenewedCount = countSessionReason(sessionItems, "session_renewed");
    const sessionRevokedCount = sessionItems.filter((item) => item.endedAt && item.endReason !== "logout" && item.endReason !== "session_renewed").length;
    const sessionAverageDuration = averageObservedDuration(sessionItems);
    const includeSessionDetails = Boolean(sessionItems.length);
    const htmlGeneratedAt = formatDateTime(new Date().toISOString());
    const filterRows = printTableRows(filters, 2, undefined, undefined, false);
    const sessionFilterRows = printTableRows(sessionFilters, 2, undefined, undefined, false);
    const byChannelRows = printTableRows(
      (report.byChannel ?? []).map((item) => [item.channelName, item.conversations]),
      2,
      "Não há dados por canal no período selecionado.",
      [{ value: "Total de conversas" }, { value: report.totalConversations }]
    );
    const byDepartmentRows = printTableRows(
      report.byDepartment.map((item) => [item.departmentName ?? "Sem setor / legado", item.conversations, formatSeconds(item.avgResponseTimeSec)]),
      3,
      "Não há dados por setor no período selecionado.",
      [{ value: "Subtotal agrupado por setor", colSpan: 2 }, { value: reportDepartmentCount(report) }]
    );
    const statusRows = printTableRows(
      [
        ["Aguardando primeira resposta agora", slaOperational.waitingFirstResponse],
        ["Em atendimento agora", slaOperational.inProgress],
        ["Aguardando cliente agora", slaOperational.waitingUser],
        ["Fechadas agora", slaOperational.closed],
      ],
      2
    );
    const slaRows = printTableRows(
      [
        ["Aguardando primeira resposta agora", slaOperational.waitingFirstResponse, "Estado na consulta"],
        ["Em atendimento agora", slaOperational.inProgress, "Estado na consulta"],
        ["Aguardando cliente agora", slaOperational.waitingUser, "Estado na consulta"],
        ["Fechadas agora", slaOperational.closed, "Estado na consulta"],
        ["Tempo médio de primeira resposta", formatSeconds(slaOperational.avgFirstResponseTimeSec), "Conversas iniciadas no período"],
        ["Tempo médio de resolução", formatSeconds(slaOperational.avgResolutionTimeSec), "Fórmula atual do relatório"],
        ["Pontos fora do SLA de atendimento", reportSlaBreaches(report), "Conversas iniciadas no período"],
      ],
      3
    );
    const agentActivityRows = printTableRows(
      (report.agentMessageActivity ?? []).map((item) => [
        formatUserDisplayName(item.userName, userNameById.get(item.userId) ?? "Atendente sem nome"),
        item.outboundMessages,
      ]),
      2,
      "Nenhuma mensagem humana atribuível no período selecionado.",
      [{ value: "Total de mensagens" }, { value: (report.agentMessageActivity ?? []).reduce((total, item) => total + item.outboundMessages, 0) }]
    );
    const assignedTotal = assignedConversationTotalPresentation(report, userId);
    const assignedRows = printTableRows(
      assignedConversationRows.map((item) => [
        userNameById.get(item.userId) ?? "Atendente sem nome",
        item.conversations,
        formatSeconds(item.avgResponseTimeSec),
      ]),
      3,
      "Nenhuma conversa atribuída por atendente no período selecionado.",
      [{ value: assignedTotal.label, colSpan: 2 }, { value: assignedTotal.value }]
    );
    const assignedConversationDetailRows = printTableRows(
      (report.conversations ?? [])
        .filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId)))
        .map((item) => [
          item.protocol,
          item.contactPhone ?? "Indisponível",
          reportAssigneeNames(item, userNameById),
          item.channelName,
          formatDateTime(item.startedAt),
        ]),
      5,
      "Nenhuma conversa atribuída no período selecionado.",
      [{ value: "Total de ciclos/protocolos detalhados", colSpan: 4 }, {
        value: (report.conversations ?? []).filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId))).length,
      }]
    );
    const protocolRows = printTableRows(
      (report.conversations ?? []).map((item) => [
        item.protocol,
        item.contactPhone ?? "Indisponível",
        item.channelName,
        item.departmentName
          ? item.departmentAuthority === "conversation" ? `${item.departmentName} · Cadastro da conversa` : item.departmentName
          : "Indisponível",
        initialChoiceEvidenceLabel(item),
        item.departmentChoice?.optionLabel ?? "Indisponível",
        item.status
          ? `${getConversationStatusUxLabel(item.status as Parameters<typeof getConversationStatusUxLabel>[0])} · ${reportStatusReference(item.statusReference)}`
          : "Indisponível",
        formatDateTime(item.startedAt),
      ]),
      8,
      "Não há protocolos no período selecionado.",
      [{ value: "Total de ciclos/protocolos", colSpan: 7 }, { value: report.totalCycles ?? report.conversations?.length ?? 0 }]
    );
    const automationClassificationRows = printTableRows(
      [
        ["Automação comprovada", report.participationEvidence?.automationProven ?? 0],
        ["Humano comprovado", report.participationEvidence?.humanProven ?? 0],
        ["Automação e humano comprovados", report.participationEvidence?.bothProven ?? 0],
        ["Evidência insuficiente", report.participationEvidence?.neitherProven ?? 0],
      ],
      2,
      undefined,
      [{ value: "Total de ciclos" }, { value: report.totalCycles ?? report.conversations?.length ?? 0 }]
    );
    const automationCycleRows = printTableRows(
      (report.conversations ?? []).map((item) => [
        item.protocol,
        item.contactPhone ?? "Indisponível",
        automationProfileLabel(item),
        initialChoiceEvidenceLabel(item),
        item.departmentChoice?.optionLabel ?? "Indisponível",
        participationLabel(item),
        formatDateTime(item.startedAt),
      ]),
      7,
      "Não há ciclos no recorte selecionado."
    );
    const sessionDetailRows = printTableRows(
      sessionItems.map((item) => [
        formatUserDisplayName(item.userName, item.userName),
        getUserRoleUxLabel(item.role),
        formatDateTime(item.loginAt),
        item.endedAt ? formatDateTime(item.endedAt) : "-",
        getSessionEndReasonUxLabel(item.endReason, item.endReasonLabel),
        formatObservedDuration(item.durationObservedSec),
        getSessionAuditStatusUxLabel(item.status),
      ]),
      7,
      "Não há sessões no período selecionado.",
      [{ value: "Total de sessões", colSpan: 6 }, { value: completeSessionReport?.total ?? sessionItems.length }]
    );
    const completedServiceRows = printTableRows(
      (completeCompletedServiceReport?.details ?? []).map((item) => [
        item.protocol,
        formatDateTime(item.closedAt),
        item.agentName,
        item.contactName ?? "Indisponível",
        item.contactPhone ?? "Indisponível",
        item.departmentName,
      ]),
      6,
      "Não há atendimentos concluídos detalhados no período selecionado.",
      [{ value: "Total de registros", colSpan: 5 }, { value: completeCompletedServiceReport?.totalCompleted ?? 0 }]
    );
    const completedDailyRows = printTableRows(
      (completeCompletedServiceReport?.daily ?? []).map((item) => [item.date.split("-").reverse().join("/"), item.completedCount]),
      2,
      "Não há atendimentos concluídos por dia no período selecionado.",
      [{ value: "Total de atendimentos" }, { value: completeCompletedServiceReport?.totalCompleted ?? 0 }]
    );
    const completedByDepartmentRows = printTableRows(
      (completeCompletedServiceReport?.byDepartment ?? []).map((item) => [item.name, item.completedCount]),
      2,
      "Não há atendimentos concluídos por setor no período selecionado.",
      [{ value: "Total de atendimentos" }, { value: completeCompletedServiceReport?.totalCompleted ?? 0 }]
    );
    const completedByAgentRows = printTableRows(
      (completeCompletedServiceReport?.byAgent ?? []).map((item) => [item.name, item.completedCount]),
      2,
      "Não há atendimentos concluídos por atendente no período selecionado.",
      [{ value: "Total de atendimentos" }, { value: completeCompletedServiceReport?.totalCompleted ?? 0 }]
    );
    const completedByDepartmentAgentRows = printTableRows(
      (completeCompletedServiceReport?.byDepartmentAgent ?? []).map((item) => [item.departmentName, item.agentName, item.completedCount]),
      3,
      "Não há atendimentos concluídos por setor e atendente no período selecionado.",
      [{ value: "Total de atendimentos", colSpan: 2 }, { value: completeCompletedServiceReport?.totalCompleted ?? 0 }]
    );
    const satisfactionRows = printTableRows(
      (completeSatisfactionReport?.rows ?? []).map((item) => [
        formatDateTime(item.answeredAt ?? item.sentAt),
        item.protocol ?? "-",
        item.departmentName ?? "Sem setor",
        item.assignedUserName ?? "Sem atendente",
        `${item.score} - ${item.scoreLabel}`,
        item.comment ?? "-",
      ]),
      6,
      "Não há respostas de satisfação no período selecionado.",
      [{ value: "Total de respostas", colSpan: 5 }, { value: completeSatisfactionReport?.total ?? 0 }]
    );
    const satisfactionDistributionRows = printTableRows(
      SATISFACTION_SCORE_LABELS.map((item) => {
        const count = completeSatisfactionReport?.summary.distribution[String(item.score)] ?? 0;
        const total = completeSatisfactionReport?.summary.responded ?? 0;
        return [item.score, item.label, count, formatPercent(total ? count / total : 0)];
      }),
      4,
      undefined,
      [{ value: "Total", colSpan: 2 }, { value: completeSatisfactionReport?.summary.responded ?? 0 }, { value: formatPercent((completeSatisfactionReport?.summary.responded ?? 0) ? 1 : 0) }]
    );
    const satisfactionByAgentRows = printTableRows(
      (completeSatisfactionReport?.summary.byAgent ?? []).map((item) => [
        item.name ?? "Atendente sem nome", item.sent, item.responded, formatPercent(item.responseRate), formatScore(item.averageScore),
        ...SATISFACTION_SCORE_LABELS.map((scoreLabel) => item.distribution[String(scoreLabel.score)] ?? 0),
      ]),
      10,
      "Nenhum resultado por atendente no período selecionado.",
      [{ value: "Total" }, { value: completeSatisfactionReport?.summary.sent ?? 0 },
        { value: completeSatisfactionReport?.summary.responded ?? 0 },
        { value: formatPercent(completeSatisfactionReport?.summary.responseRate) },
        { value: formatScore(completeSatisfactionReport?.summary.averageScore) },
        ...SATISFACTION_SCORE_LABELS.map((scoreLabel) => ({
          value: completeSatisfactionReport?.summary.distribution[String(scoreLabel.score)] ?? 0,
        }))]
    );
    const satisfactionByDepartmentRows = printTableRows(
      (completeSatisfactionReport?.summary.byDepartment ?? []).map((item) => [
        item.name ?? "Setor sem nome", item.sent, item.responded, formatPercent(item.responseRate), formatScore(item.averageScore),
        ...SATISFACTION_SCORE_LABELS.map((scoreLabel) => item.distribution[String(scoreLabel.score)] ?? 0),
      ]),
      10,
      "Nenhum resultado por setor no período selecionado.",
      [{ value: "Total" }, { value: completeSatisfactionReport?.summary.sent ?? 0 },
        { value: completeSatisfactionReport?.summary.responded ?? 0 },
        { value: formatPercent(completeSatisfactionReport?.summary.responseRate) },
        { value: formatScore(completeSatisfactionReport?.summary.averageScore) },
        ...SATISFACTION_SCORE_LABELS.map((scoreLabel) => ({
          value: completeSatisfactionReport?.summary.distribution[String(scoreLabel.score)] ?? 0,
        }))]
    );
    const satisfactionScorePrintHeaders = SATISFACTION_SCORE_LABELS
      .map((item) => `<th>${item.score} ${escapeHtml(item.label)}</th>`).join("");
    const receptiveContractual = contractualMetricPresentation("receptive",
      completeReceptiveSessionReport?.summary.sessionCount,
      completeReceptiveSessionReport?.contractualAuthority.contractualEquivalence,
      completeReceptiveSessionReport?.contractualAuthority.detailAvailability);
    const utilityContractual = contractualMetricPresentation("utility",
      completeActiveMessageReport?.summary.billableDelivered,
      completeActiveMessageReport?.contractualAuthority.contractualEquivalence);
    const measurementRows = printTableRows(
      [
        ["Conversas operacionais", report.totalConversations, "Autoridade operacional do período"],
        [receptiveContractual.label, receptiveContractual.value, contractualMetricFullDetail(receptiveContractual)],
        [utilityContractual.label, utilityContractual.value, utilityContractual.detail],
      ],
      3
    );
    const receptiveMeasurementRows = printTableRows(
      (completeReceptiveSessionReport?.rows ?? []).map((item) => [
        formatDateTime(item.sessionStartedAt), formatDateTime(item.sessionEndsAt), item.channelName, item.maskedContact ?? "Anonimizado",
      ]),
      4,
      completeReceptiveSessionReport?.contractualAuthority.contractualEquivalence === "proven" &&
        completeReceptiveSessionReport.contractualAuthority.detailAvailability === "historical_detail_unavailable"
        ? HISTORICAL_DETAIL_UNAVAILABLE_COPY
        : "Nenhuma sessão receptiva disponível para a competência.",
      [{ value: "Total de registros detalhados", colSpan: 3 }, { value: completeReceptiveSessionReport?.rows.length ?? 0 }]
    );
    const activeMeasurementRows = printTableRows(
      (completeActiveMessageReport?.rows ?? []).map((item) => [
        item.campaignName, item.template, item.category ?? "Não classificada", item.processed,
        item.delivered + item.read,
        completeActiveMessageReport?.contractualAuthority.contractualEquivalence === "proven"
          ? item.billableDelivered : "Indisponível",
      ]),
      6,
      "Nenhuma mensagem ativa disponível para a competência.",
      [
        { value: `Total — ${completeActiveMessageReport?.summary.campaigns ?? 0} campanhas`, colSpan: 3 },
        { value: completeActiveMessageReport?.summary.processed ?? 0 },
        { value: (completeActiveMessageReport?.summary.delivered ?? 0) + (completeActiveMessageReport?.summary.read ?? 0) },
        { value: completeActiveMessageReport?.contractualAuthority.contractualEquivalence === "proven"
          ? completeActiveMessageReport.summary.billableDelivered : "Indisponível" },
      ]
    );
    const executiveCards = printMetricCards([
      { label: "Conversas", value: report.totalConversations, tone: "info" },
      { label: "Fechadas agora", value: slaOperational.closed, tone: "neutral" },
      { label: "Em atendimento agora", value: slaOperational.inProgress, tone: "info" },
      { label: "Aguardando agora", value: slaOperational.waitingFirstResponse, tone: "warn" },
      { label: "Primeira resposta média", value: formatSeconds(report.avgFirstResponseTimeSec), tone: "ok" },
      { label: "Resolução média", value: formatSeconds(report.avgResolutionTimeSec), tone: "ok" },
      { label: "Pontos fora do SLA", value: reportSlaBreaches(report), tone: report.slaBreaches > 0 ? "risk" : "ok" },
    ]);
    const sessionCards = printMetricCards([
      { label: "Total filtrado", value: completeSessionReport?.total ?? "-", tone: "info" },
      { label: "Abertas carregadas", value: sessionOpenCount, tone: "info" },
      { label: "Encerradas carregadas", value: sessionClosedCount, tone: "ok" },
      { label: "Expiradas carregadas", value: sessionExpiredCount, tone: "warn" },
      { label: "Renovadas carregadas", value: sessionRenewedCount, tone: "neutral" },
      { label: "Revogadas carregadas", value: sessionRevokedCount, tone: "neutral" },
      { label: "Duração observada média", value: formatSeconds(sessionAverageDuration), tone: "neutral" },
    ]);
    const printTitle = scope === "consolidated"
      ? "Relatório Operacional"
      : REPORT_TABS.find((item) => item.id === scope)?.label ?? "Relatório Operacional";
    const scopeDataReference = scope === "measurement"
      ? [completeReceptiveSessionReport?.generatedAt, completeActiveMessageReport?.generatedAt].filter(Boolean).map((value) => formatDateTime(value)).join(" / ") || "Indisponível"
      : scope === "sessions"
        ? `${formatDateTime(completeSessionReport?.periodFrom)} a ${formatDateTime(completeSessionReport?.periodTo)}`
        : scope === "satisfaction"
          ? `${formatDateTime(completeSatisfactionReport?.filters.from)} a ${formatDateTime(completeSatisfactionReport?.filters.to)}`
          : scope === "completed"
            ? `${formatDateTime(completeCompletedServiceReport?.periodFrom)} a ${formatDateTime(completeCompletedServiceReport?.periodTo)}`
            : formatDateTime(report.dataAsOf);
    const html = `<!doctype html>
      <html lang="pt-BR">
        <head>
          <meta charset="utf-8" />
          <title>Relatório operacional - Converta</title>
          <style>
            @page { size: A4; margin: 16mm; }
            * { box-sizing: border-box; }
            html { background: #f8fafc; }
            body { margin: 0; font-family: Arial, sans-serif; color: #102033; background: #fff; line-height: 1.35; }
            .page { max-width: 1040px; margin: 0 auto; padding: 22px; }
            header { display: flex; align-items: flex-start; justify-content: space-between; gap: 24px; border-bottom: 2px solid #0ea5e9; padding-bottom: 16px; }
            .brand { display: flex; align-items: center; gap: 14px; }
            .brand img { width: 150px; height: auto; }
            .eyebrow { margin: 0 0 4px; color: #64748b; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; }
            h1 { margin: 0; font-size: 24px; color: #0f172a; }
            .subtitle { margin: 6px 0 0; color: #475569; font-size: 12px; }
            .generated { text-align: right; color: #64748b; font-size: 11px; }
            .meta-grid { display: grid; grid-template-columns: 1.15fr .85fr; gap: 12px; margin: 18px 0; }
            .panel { border: 1px solid #dbe4ef; border-radius: 12px; background: #fff; padding: 12px; break-inside: avoid; page-break-inside: avoid; }
            .panel-muted { background: #f8fafc; }
            .label { color: #64748b; font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
            .value { margin-top: 4px; font-size: 15px; font-weight: 700; color: #0f172a; }
            .filters { width: 100%; border-collapse: collapse; font-size: 11px; }
            .filters td { border-bottom: 1px solid #e2e8f0; padding: 5px 0; }
            .filters td:first-child { width: 34%; color: #64748b; font-weight: 700; }
            .section { margin-top: 18px; break-inside: avoid; page-break-inside: avoid; }
            .section-break { break-before: page; page-break-before: always; }
            .section-header { margin-bottom: 8px; }
            h2 { margin: 0; font-size: 16px; color: #0f172a; }
            .section-description { margin: 4px 0 0; color: #64748b; font-size: 11px; }
            .metrics { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 10px; }
            .metric { min-height: 66px; border: 1px solid #dbe4ef; border-left: 4px solid #94a3b8; border-radius: 10px; padding: 10px; background: #fff; break-inside: avoid; page-break-inside: avoid; }
            .metric span { display: block; color: #64748b; font-size: 9px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }
            .metric strong { display: block; margin-top: 7px; font-size: 18px; color: #0f172a; }
            .metric-info { border-left-color: #0ea5e9; }
            .metric-ok { border-left-color: #10b981; }
            .metric-warn { border-left-color: #f59e0b; }
            .metric-risk { border-left-color: #ef4444; }
            .two-col { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
            table { width: 100%; border-collapse: collapse; font-size: 11px; break-inside: auto; page-break-inside: auto; }
            thead { display: table-header-group; }
            .report-table-total { font-weight: 700; background: #e8eef5; border-top: 2px solid #9aabc0; }
            tr { break-inside: avoid; page-break-inside: avoid; }
            th { text-align: left; background: #eef6fc; color: #0f2742; border-bottom: 1px solid #bfd4e5; padding: 7px; font-size: 10px; text-transform: uppercase; letter-spacing: .04em; }
            td { border-bottom: 1px solid #e2e8f0; padding: 7px; vertical-align: top; }
            .empty { color: #64748b; font-style: italic; }
            .note { margin-top: 8px; border-left: 3px solid #0ea5e9; background: #f8fafc; color: #475569; padding: 8px 10px; font-size: 10.5px; }
            .footer { margin-top: 22px; padding-top: 12px; border-top: 1px solid #dbe4ef; color: #64748b; font-size: 10px; break-inside: avoid; page-break-inside: avoid; }
            .print-actions { position: sticky; top: 0; z-index: 10; display: flex; justify-content: flex-end; margin: 0 0 16px; padding: 10px 0; background: rgba(255, 255, 255, .94); backdrop-filter: blur(8px); }
            .print-actions button { border: 0; border-radius: 8px; background: #0f2742; color: #fff; cursor: pointer; font-size: 13px; font-weight: 700; padding: 10px 14px; }
            .print-actions button:hover { background: #123a62; }
            body[data-print-scope]:not([data-print-scope="consolidated"]) .print-scope { display: none; }
            body[data-print-scope="overview"] .print-scope-overview,
            body[data-print-scope="conversations"] .print-scope-conversations,
            body[data-print-scope="automation"] .print-scope-automation,
            body[data-print-scope="sla"] .print-scope-sla,
            body[data-print-scope="agents"] .print-scope-agents,
            body[data-print-scope="completed"] .print-scope-completed,
            body[data-print-scope="satisfaction"] .print-scope-satisfaction,
            body[data-print-scope="sessions"] .print-scope-sessions,
            body[data-print-scope="measurement"] .print-scope-measurement { display: block !important; }
            @media print {
              html, body { background: #fff; }
              .page { max-width: none; padding: 0; }
              .print-actions { display: none; }
              .section { margin-top: 14px; }
              .metrics { grid-template-columns: repeat(4, 1fr); }
            }
            @media screen and (max-width: 760px) {
              .meta-grid, .two-col { grid-template-columns: 1fr; }
              .metrics { grid-template-columns: repeat(2, 1fr); }
            }
          </style>
        </head>
        <body data-print-scope="${escapeHtml(scope)}">
          <main class="page">
            <div class="print-actions">
              <button type="button" onclick="window.print()">Imprimir / Salvar PDF</button>
            </div>
            <header>
              <div class="brand">
                <img src="${window.location.origin}/images/converta-logo-dark.png" alt="Converta" />
                <div>
                  <p class="eyebrow">Converta</p>
                  <h1>${escapeHtml(printTitle)}</h1>
                  <p class="subtitle">Resumo gerencial para acompanhamento interno de atendimento.</p>
                </div>
              </div>
              <div class="generated">Gerado em<br /><strong>${escapeHtml(htmlGeneratedAt)}</strong></div>
            </header>

            <section class="meta-grid">
              <div class="panel panel-muted">
                <div class="label">Organização</div>
                <div class="value">${escapeHtml(tenantName)}</div>
              </div>
              <div class="panel panel-muted">
                <div class="label">Filtros aplicados</div>
                <table class="filters"><tbody>${filterRows}</tbody></table>
              </div>
              <div class="panel panel-muted">
                <div class="label">Referência temporal dos dados</div>
                <div class="value">${escapeHtml(scopeDataReference)}</div>
              </div>
            </section>

            <section class="section print-scope print-scope-overview print-scope-conversations print-scope-automation print-scope-sla print-scope-agents">
              ${reportCoverageNotes(report).map((note) => `<div class="note">${escapeHtml(note)}</div>`).join("")}
            </section>
            <section class="section print-scope print-scope-overview">
              <div class="section-header">
                <h2>Resumo executivo</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.overview)}</p>
              </div>
              <div class="metrics">${executiveCards}</div>
              <h3 class="label" style="margin-top:14px;">Atendimentos concluídos por dia</h3>
              <table><thead><tr><th>Dia</th><th>Atendimentos concluídos</th></tr></thead><tbody>${completedDailyRows}</tbody></table>
            </section>

            <section class="section print-scope print-scope-conversations">
              <div class="section-header">
                <h2>Conversas</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.conversations)}</p>
              </div>
              <div class="two-col">
                <div>
                  <table><thead><tr><th>Situação</th><th>Conversas</th></tr></thead><tbody>${statusRows}</tbody></table>
                </div>
                <div>
                  <table><thead><tr><th>Canal</th><th>Conversas</th></tr></thead><tbody>${byChannelRows}</tbody></table>
                </div>
              </div>
              <div class="section" style="margin-top: 12px;">
                <table><thead><tr><th>Setor</th><th>Conversas</th><th>Tempo medio de resposta</th></tr></thead><tbody>${byDepartmentRows}</tbody></table>
              </div>
              <div class="section" style="margin-top: 12px;">
                <h3 class="label">Atendimentos concluídos por setor</h3>
                <div class="note">Autoridade independente de atendimentos concluídos no mesmo período e recorte aplicado.</div>
                <table><thead><tr><th>Setor</th><th>Atendimentos concluídos</th></tr></thead><tbody>${completedByDepartmentRows}</tbody></table>
              </div>
              <div class="note">A escolha inicial da automação aparece somente quando registrada prospectivamente; histórico ausente permanece indisponível.</div>
              <table style="margin-top: 8px;"><thead><tr><th>Protocolo</th><th>Contato comprovado</th><th>Canal</th><th>Setor</th><th>Escolha operacional</th><th>Escolha de departamento</th><th>Situação</th><th>Início</th></tr></thead><tbody>${protocolRows}</tbody></table>
            </section>

            <section class="section print-scope print-scope-automation">
              <div class="section-header">
                <h2>Automação</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.automation)}</p>
              </div>
              <table><thead><tr><th>Classificação</th><th>Ciclos</th></tr></thead><tbody>${automationClassificationRows}</tbody></table>
              <table style="margin-top: 12px;"><thead><tr><th>Protocolo</th><th>Contato</th><th>Perfil</th><th>Escolha operacional</th><th>Escolha de departamento</th><th>Participação comprovada</th><th>Início</th></tr></thead><tbody>${automationCycleRows}</tbody></table>
            </section>

            <section class="section print-scope print-scope-sla">
              <div class="section-header">
                <h2>SLA</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.sla)}</p>
              </div>
              <table><thead><tr><th>Indicador</th><th>Valor</th><th>Leitura</th></tr></thead><tbody>${slaRows}</tbody></table>
            </section>

            <section class="section section-break print-scope print-scope-agents">
              <div class="section-header">
                <h2>Atendentes</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.agents)}</p>
              </div>
              <h3 class="label">Mensagens enviadas por atendente</h3>
              <table><thead><tr><th>Atendente</th><th>Mensagens enviadas</th></tr></thead><tbody>${agentActivityRows}</tbody></table>
              <div class="note">Mensagens anteriores à captura de autoria podem não ser atribuíveis a um atendente.</div>
              <h3 class="label" style="margin-top: 14px;">Conversas atribuídas por atendente</h3>
              <table><thead><tr><th>Atendente</th><th>Conversas atribuídas</th><th>Tempo médio de resposta</th></tr></thead><tbody>${assignedRows}</tbody></table>
              ${assignedTotal.detail ? `<div class="note">${escapeHtml(assignedTotal.detail)}</div>` : ""}
              <h3 class="label" style="margin-top: 14px;">Conversas atribuídas — detalhamento</h3>
              <table><thead><tr><th>Protocolo</th><th>Contato</th><th>Atendentes</th><th>Canal</th><th>Início</th></tr></thead><tbody>${assignedConversationDetailRows}</tbody></table>
              <h3 class="label" style="margin-top: 14px;">Atendimentos concluídos por atendente</h3>
              <table><thead><tr><th>Atendente</th><th>Atendimentos concluídos</th></tr></thead><tbody>${completedByAgentRows}</tbody></table>
              <h3 class="label" style="margin-top: 14px;">Atendimentos concluídos por setor e atendente</h3>
              <table><thead><tr><th>Setor</th><th>Atendente</th><th>Atendimentos concluídos</th></tr></thead><tbody>${completedByDepartmentAgentRows}</tbody></table>
            </section>

            <section class="section print-scope print-scope-completed print-scope-agents">
              <div class="section-header">
                <h2>Atendimentos concluídos</h2>
                <p class="section-description">Detalhamento integral por protocolo, atendente e contato comprovado. Dados anonimizados permanecem indisponíveis.</p>
              </div>
              <table><thead><tr><th>Protocolo</th><th>Fechamento</th><th>Atendente</th><th>Contato</th><th>Telefone</th><th>Setor</th></tr></thead><tbody>${completedServiceRows}</tbody></table>
            </section>

            <section class="section section-break print-scope print-scope-satisfaction">
              <div class="section-header">
                <h2>Satisfação</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.satisfaction)}</p>
              </div>
              <table><thead><tr><th>Nota</th><th>Classificação</th><th>Respostas</th><th>Percentual</th></tr></thead><tbody>${satisfactionDistributionRows}</tbody></table>
              <h3 class="label" style="margin-top: 14px;">Por atendente</h3>
              <table><thead><tr><th>Atendente</th><th>Enviadas</th><th>Respostas</th><th>Taxa</th><th>Média</th>${satisfactionScorePrintHeaders}</tr></thead><tbody>${satisfactionByAgentRows}</tbody></table>
              <h3 class="label" style="margin-top: 14px;">Por setor</h3>
              <table><thead><tr><th>Setor</th><th>Enviadas</th><th>Respostas</th><th>Taxa</th><th>Média</th>${satisfactionScorePrintHeaders}</tr></thead><tbody>${satisfactionByDepartmentRows}</tbody></table>
              <h3 class="label" style="margin-top: 14px;">Respostas</h3>
              <table><thead><tr><th>Data</th><th>Protocolo</th><th>Setor</th><th>Atendente</th><th>Nota</th><th>Comentário</th></tr></thead><tbody>${satisfactionRows}</tbody></table>
            </section>

            ${includeMeasurement ? `<section class="section print-scope print-scope-measurement">
              <div class="section-header">
                <h2>Medição</h2>
                <p class="section-description">Resultados da competência ${escapeHtml(formatCompetenceMonth(outputMeasurementCompetence))}.</p>
              </div>
              <table><thead><tr><th>Indicador</th><th>Valor</th><th>Autoridade</th></tr></thead><tbody>${measurementRows}</tbody></table>
              <h3 class="label" style="margin-top:14px;">Sessões receptivas</h3>
              <table><thead><tr><th>Início</th><th>Fim</th><th>Canal</th><th>Contato</th></tr></thead><tbody>${receptiveMeasurementRows}</tbody></table>
              <h3 class="label" style="margin-top:14px;">Campanhas e mensagens ativas</h3>
              <table><thead><tr><th>Campanha</th><th>Template</th><th>Categoria</th><th>Processadas</th><th>Entregues</th><th>Unidades contratuais</th></tr></thead><tbody>${activeMeasurementRows}</tbody></table>
            </section>` : scope === "consolidated" ? `<section class="section">
              <div class="section-header"><h2>Medição</h2></div>
              <div class="note">Medição não incluída: o período operacional não corresponde exatamente a uma competência mensal completa. Exporte a aba Medição pela competência desejada.</div>
            </section>` : ""}

            <section class="section print-scope print-scope-sessions">
              <div class="section-header">
                <h2>Acessos/Sessões</h2>
                <p class="section-description">${escapeHtml(REPORT_TEMPORAL_BASIS.sessions)}</p>
              </div>
              <div class="panel panel-muted">
                <div class="label">Filtros de sessões</div>
                <table class="filters"><tbody>${sessionFilterRows}</tbody></table>
              </div>
              <div class="metrics">${sessionCards}</div>
              <div class="note">A distribuição e o detalhe abaixo abrangem todas as páginas do filtro de sessões.</div>
              <div class="note">Registros de sessão representam autenticação e atividade observada na plataforma e não constituem controle de jornada.</div>
              ${includeSessionDetails ? `
                <div class="section">
                  <div class="section-header">
                    <h2>Detalhe de sessões filtradas</h2>
                    <p class="section-description">Todas as páginas do recorte de sessões foram carregadas para esta impressão.</p>
                  </div>
                  <table><thead><tr><th>Usuário</th><th>Perfil</th><th>Entrada</th><th>Encerramento</th><th>Motivo</th><th>Duração observada</th><th>Situação</th></tr></thead><tbody>${sessionDetailRows}</tbody></table>
                </div>` : ""}
            </section>

            <footer class="footer">
              Converta - relatório gerencial do tenant. Gerado para ${escapeHtml(tenantName)} em ${escapeHtml(htmlGeneratedAt)}. Valores contratuais somente são exibidos quando autorizados na origem.
            </footer>
          </main>
        </body>
      </html>`;
    popup.document.open();
    popup.document.write(html);
    popup.document.close();
    popup.focus();
  };

  const handleExportConversations = async () => {
    if (!session) return;
    const { from, to } = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
    if (!from || !to || Date.parse(from) > Date.parse(to)) {
      setError("Informe um período válido para exportar conversas.");
      return;
    }
    const departmentFilter = isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null;
    const conversationParams = {
      range: "custom" as const,
      from,
      to,
      dedupe,
      channel: channel || null,
      userId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: departmentFilter,
    };
    const completedParams = {
      from,
      to,
      assignedUserId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
      departmentId: departmentFilter,
      details: true,
    };
    const expectedCompleted = { from, to, departmentId: departmentFilter, userId: userId || null };
    const expectedConversation = {
      from,
      to,
      channel: channel || null,
      departmentId: departmentFilter,
      userId: userId || null,
      participant: participantFilter || null,
      initialChoiceId: initialChoiceId || null,
    };
    const readSnapshot = async () => {
      const [conversation, completed] = await Promise.all([
        fetchAppConversationReport(session, conversationParams),
        fetchAppCompletedServiceReport(session, completedParams),
      ]);
      if (!conversationMatchesRequest(conversation, expectedConversation)) {
        throw new Error("conversation_snapshot_mismatch");
      }
      if (!completedServiceMatchesRequest(completed, expectedCompleted)) {
        throw new Error("completed_service_snapshot_mismatch");
      }
      return { conversation, completed };
    };
    setExporting(true);
    setError(null);
    setSuccess(null);
    try {
      const before = await readSnapshot();
      if ((before.conversation.conversations?.length ?? 0) > REPORT_PRINT_SAFE_ROW_LIMIT) {
        throw new Error("conversation_export_limit_exceeded");
      }
      const protocolCsv = await exportAppConversationReportCsv(session, conversationParams);
      const after = await readSnapshot();
      if (
        stableConversationSnapshot(before.conversation) !== stableConversationSnapshot(after.conversation) ||
        JSON.stringify(before.completed) !== JSON.stringify(after.completed)
      ) {
        throw new Error("conversation_export_snapshot_changed");
      }
      const beforeReference = before.conversation.dataAsOf ?? before.conversation.generatedAt ?? null;
      const afterReference = after.conversation.dataAsOf ?? after.conversation.generatedAt ?? null;
      const exportedContext = outputContext(
        "Conversas",
        before.conversation.totalCycles ?? before.conversation.conversations?.length ?? 0,
        {
          period: `${formatDateTime(before.conversation.periodFrom)} a ${formatDateTime(before.conversation.periodTo)}`,
          dataReference: beforeReference === afterReference
            ? formatDateTime(beforeReference)
            : `Readbacks consistentes de ${formatDateTime(beforeReference)} a ${formatDateTime(afterReference)}`,
          totalLabel: "ciclos/protocolos",
          subtotals: [
            { label: "conversas", value: before.conversation.totalConversations },
            { label: "atendimentos concluídos — autoridade independente", value: before.completed.totalCompleted },
          ],
          limitations: [
            ...(before.conversation.notes ?? []),
            ...before.completed.notes,
            ...reportCoverageNotes(before.conversation),
            "Fotografia comprovada por readback antes e depois do CSV HTTP; não constitui atomicidade transacional entre requisições independentes.",
          ],
        }
      );
      const operational = getSlaOperational(before.conversation);
      const managementRows: ReportOutputCell[][] = [
        ["Estado na consulta", "Aguardando primeira resposta agora", operational.waitingFirstResponse, ""],
        ["Estado na consulta", "Em atendimento agora", operational.inProgress, ""],
        ["Estado na consulta", "Aguardando cliente agora", operational.waitingUser, ""],
        ["Estado na consulta", "Fechadas agora", operational.closed, ""],
        ...(before.conversation.byChannel ?? []).map((item) => ["Canal", item.channelName, item.conversations, ""]),
        ...before.conversation.byDepartment.map((item) => ["Setor", item.departmentName ?? "Sem setor / legado", item.conversations, formatSeconds(item.avgResponseTimeSec)]),
        ["Setor", "Subtotal agrupado por setor", reportDepartmentCount(before.conversation), "Conversas com agrupamento no recorte"],
        ...before.completed.byDepartment.map((item) => ["Concluídos por setor", item.name, item.completedCount, "Autoridade independente de atendimentos concluídos"]),
      ];
      const managementCsv = serializeCsvRows([
        ["SEÇÃO", "IDENTIFICAÇÃO", "QUANTIDADE", "TEMPO / AUTORIDADE"],
        ...managementRows,
      ]);
      const csv = prependCsvContext(`${managementCsv}\r\n\r\n${protocolCsv.replace(/^\uFEFF/, "")}`, exportedContext);
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "conversas-completo.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      setSuccess("CSV integral de conversas exportado com sucesso.");
    } catch (err) {
      const typed = err as AppApiError;
      if (typed.status === 401) {
        handleUnauthorized();
        return;
      }
      setError(getAppErrorUxMessage({ ...typed, fallback: "Não foi possível exportar uma fotografia consistente das conversas." }));
    } finally {
      setExporting(false);
    }
  };

  const handleActiveCsvExport = () => {
    if (activeTab === "sessions") return handleExportSessions();
    if (activeTab === "satisfaction") return handleExportSatisfaction();
    if (activeTab === "measurement") {
      const receptiveContractual = contractualMetricPresentation("receptive",
        receptiveSessionReport?.summary.sessionCount,
        receptiveSessionReport?.contractualAuthority.contractualEquivalence,
        receptiveSessionReport?.contractualAuthority.detailAvailability);
      const utilityContractual = contractualMetricPresentation("utility",
        activeMessageReport?.summary.billableDelivered,
        activeMessageReport?.contractualAuthority.contractualEquivalence);
      const rows: ReportOutputCell[][] = [
        ["Indicador consolidado", "Conversas operacionais", report?.totalConversations ?? "Indisponível", "Autoridade operacional do período", "", "", ""],
        ["Indicador consolidado", receptiveContractual.label, receptiveContractual.value, contractualMetricFullDetail(receptiveContractual), "", "", ""],
        ["Indicador consolidado", utilityContractual.label, utilityContractual.value, utilityContractual.detail, "", "", ""],
        ...(receptiveSessionReport?.rows ?? []).map((item) => ["Sessão receptiva", formatDateTime(item.sessionStartedAt), formatDateTime(item.sessionEndsAt), item.channelName, "", "", item.maskedContact ?? "Anonimizado"]),
        ["Total contratual — sessões receptivas", "", "", "", "", "", receptiveContractual.value],
        ["Total de registros detalhados — sessões receptivas", "", "", "", "", "", receptiveSessionReport?.rows.length ?? 0],
        ...(activeMessageReport?.rows ?? []).map((item) => ["Mensagem ativa", item.campaignName, item.template,
          item.category ?? "Não classificada", item.processed,
          item.delivered + item.read,
          activeMessageReport?.contractualAuthority.contractualEquivalence === "proven"
            ? item.billableDelivered : "Indisponível"]),
        ["Total — campanhas e mensagens ativas", `${activeMessageReport?.summary.campaigns ?? 0} campanhas`, "", "",
          activeMessageReport?.summary.processed ?? 0,
          (activeMessageReport?.summary.delivered ?? 0) + (activeMessageReport?.summary.read ?? 0),
          activeMessageReport?.contractualAuthority.contractualEquivalence === "proven"
            ? activeMessageReport.summary.billableDelivered : "Indisponível"],
      ];
      return exportReportRows("medicao-completa.csv", ["Autoridade", "Referência 1", "Referência 2", "Classificação / equivalência", "Processadas", "Entregues", "Unidades / contato"], rows,
        outputContext("Medição — sessões receptivas e mensagens ativas", rows.length, { period: `Competência ${competenceMonth}`, dataReference: [receptiveSessionReport?.generatedAt, activeMessageReport?.generatedAt].filter(Boolean).map(formatDateTime).join(" / ") || "Indisponível", independent: true, totalLabel: "linhas gerenciais", subtotals: [{ label: "indicadores consolidados", value: 3 }, { label: "sessões receptivas", value: receptiveSessionReport?.rows.length ?? 0 }, { label: "campanhas/mensagens ativas", value: activeMessageReport?.rows.length ?? 0 }] }));
    }
    if (!report) return;
    if (activeTab === "conversations") return handleExportConversations();
    if (activeTab === "overview") return exportReportRows("visao-geral.csv", ["Seção", "Indicador / dia", "Valor"], [
      ["Resumo", "Conversas", report.totalConversations], ["Resumo", "Ciclos", report.totalCycles ?? 0],
      ["Resumo", "Atendimentos concluídos no período", completedServiceReport?.totalCompleted ?? 0],
      ["Estado na consulta", "Aguardando agora", slaOperational.waitingFirstResponse],
      ["Estado na consulta", "Em atendimento agora", slaOperational.inProgress],
      ["Estado na consulta", "Fechadas agora", slaOperational.closed],
      ["Resumo", "Tempo médio de primeira resposta", formatSeconds(report.avgFirstResponseTimeSec)],
      ["Resumo", "Tempo médio de resolução", formatSeconds(report.avgResolutionTimeSec)], ["Resumo", "Pontos fora do SLA", reportSlaBreaches(report)],
      ...(completedServiceReport?.daily ?? []).map((item) => ["Concluídos por dia", item.date, item.completedCount]),
    ], outputContext("Visão geral", 9 + (completedServiceReport?.daily.length ?? 0), { totalLabel: "linhas gerenciais", subtotals: [{ label: "indicadores", value: 9 }, { label: "dias com conclusão", value: completedServiceReport?.daily.length ?? 0 }] }));
    if (activeTab === "automation") {
      const rows: ReportOutputCell[][] = [
        ["Resumo", "Automação comprovada", report.participationEvidence?.automationProven ?? 0, "", "", "", "", ""],
        ["Resumo", "Humano comprovado", report.participationEvidence?.humanProven ?? 0, "", "", "", "", ""],
        ["Resumo", "Automação e humano comprovados", report.participationEvidence?.bothProven ?? 0, "", "", "", "", ""],
        ["Resumo", "Evidência insuficiente", report.participationEvidence?.neitherProven ?? 0, "", "", "", "", ""],
        ...(report.conversations ?? []).map((item) => ["Ciclo", item.protocol, item.contactPhone ?? "Indisponível", automationProfileLabel(item), initialChoiceEvidenceLabel(item), item.departmentChoice?.optionLabel ?? "Indisponível", participationLabel(item), formatDateTime(item.startedAt)]),
      ];
      return exportReportRows("automacao-completa.csv", ["Seção", "Identificação", "Quantidade / contato", "Perfil de automação", "Escolha operacional / autoridade", "Escolha de departamento", "Participação comprovada", "Início"], rows, outputContext("Automação", rows.length, { totalLabel: "linhas gerenciais", subtotals: [{ label: "ciclos", value: report.conversations?.length ?? 0 }] }));
    }
    if (activeTab === "sla") return exportReportRows("sla.csv", ["Referência temporal", "Indicador", "Valor"], [
      ["Estado na consulta", "Aguardando primeira resposta agora", slaOperational.waitingFirstResponse],
      ["Estado na consulta", "Em atendimento agora", slaOperational.inProgress],
      ["Estado na consulta", "Aguardando cliente agora", slaOperational.waitingUser],
      ["Estado na consulta", "Fechados agora", slaOperational.closed],
      ["Conversas iniciadas no período", "Primeira resposta média", formatSeconds(report.avgFirstResponseTimeSec)],
      ["Conversas iniciadas no período", "Resolução média", formatSeconds(report.avgResolutionTimeSec)],
      ["Conversas iniciadas no período", "Pontos fora do SLA", reportSlaBreaches(report)],
    ], outputContext("SLA de atendimento", 7, { totalLabel: "indicadores" }));
    if (activeTab === "agents") {
      const assignedDetails = (report.conversations ?? []).filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId)));
      const assignedTotal = assignedConversationTotalPresentation(report, userId);
      const rows: ReportOutputCell[][] = [
        ...(report.agentMessageActivity ?? []).map((item) => ["Atividade humana", item.userName ?? userNameById.get(item.userId) ?? "Atendente sem nome", "", "", "", item.outboundMessages, "", ""]),
        ...(report.assignedConversationsByAgent ?? report.byAgent).map((item) => ["Conversas atribuídas", userNameById.get(item.userId) ?? "Atendente sem nome", "", "", "", item.conversations, formatSeconds(item.avgResponseTimeSec), ""]),
        ...(completedServiceReport?.byAgent ?? []).map((item) => ["Atendimentos concluídos", item.name, "", "", "", item.completedCount, "", ""]),
        ...(completedServiceReport?.byDepartmentAgent ?? []).map((item) => ["Concluídos por setor/atendente", item.agentName, item.departmentName, "", "", item.completedCount, "", ""]),
        ...assignedDetails.map((item) => [
          "Conversa atribuída — detalhe", item.protocol, item.departmentName ?? "Sem setor / legado", item.contactPhone ?? "Indisponível",
          reportAssigneeNames(item, userNameById), item.channelName, formatDateTime(item.startedAt), "Atribuída",
        ]),
        ...(completedServiceReport?.details ?? []).map((item) => [
          "Atendimento concluído — detalhe", item.protocol, item.departmentName, `${item.contactName ?? "Indisponível"} / ${item.contactPhone ?? "Indisponível"}`,
          item.agentName, "", formatDateTime(item.closedAt), "Concluído",
        ]),
      ];
      return exportReportRows(
        "atendentes.csv",
        ["Seção", "Atendente / protocolo", "Setor", "Contato comprovado", "Responsável / atendentes", "Quantidade / canal", "Período / tempo", "Classificação"],
        rows,
        outputContext("Atendentes", rows.length, { totalLabel: "linhas gerenciais", subtotals: [
          { label: assignedTotal.label.toLocaleLowerCase("pt-BR"), value: assignedTotal.value },
          { label: "ciclos/protocolos atribuídos detalhados", value: assignedDetails.length },
          { label: "atendimentos concluídos", value: completedServiceReport?.totalCompleted ?? 0 },
        ], limitations: [...reportCoverageNotes(report), ...(assignedTotal.detail ? [assignedTotal.detail] : [])] })
      );
    }
  };

  if (!session) {
    return (
      <main className="min-h-screen bg-re7-navy px-4 py-8 text-white md:px-8">
        <div className="mx-auto max-w-7xl rounded-xl border border-white/10 bg-white/5 p-4">
          <p className="text-sm text-white/70">Carregando...</p>
        </div>
      </main>
    );
  }

  const canFilterDepartment = isAdminRole(session.user.role) || isSupervisorRole(session.user.role);
  const slaOperational = getSlaOperational(report);
  const periodLabel = activeTab === "measurement"
    ? `Competência ${formatCompetenceMonth(competenceMonth)}`
    : periodMode === "custom"
      ? `${formatDateTime(dateTimeLocalToIso(customFrom))} a ${formatDateTime(dateTimeLocalToIso(customTo))}`
      : RANGE_LABELS[range];
  const channelLabel = REPORT_CHANNELS.find((item) => item.value === channel)?.label ?? "Todos";
  const departmentLabel = departmentId ? departments.find((item) => item.id === departmentId)?.name ?? "Setor selecionado" : "Todos";
  const userLabel = participantFilter === "automation" ? "Automação" : userId ? userNameById.get(userId) ?? "Atendente selecionado" : "Todos";
  const initialChoiceLabel = initialChoiceId
    ? report?.initialChoiceDistribution?.find((item) => item.optionIdentity === initialChoiceId)?.optionLabel ?? "Escolha selecionada"
    : "Todas";
  const hasGlobalFilters = channel || userId || participantFilter || initialChoiceId || departmentId || dedupe ||
    (activeTab === "measurement" ? competenceMonth !== currentCompetenceMonth() : periodMode === "custom");
  const assignedConversations = report?.assignedConversationsByAgent ?? report?.byAgent ?? [];
  const assignedTotal = assignedConversationTotalPresentation(report, userId);
  const currentAuthorityBounds = getReportPeriodIsoBounds({ periodMode, range, customFrom, customTo });
  const currentAuthorityDepartment = isAdminRole(session.user.role) || isSupervisorRole(session.user.role) ? departmentId || null : null;
  const currentCompletedServiceKey = reportAuthorityKey({
    from: periodMode === "custom" ? currentAuthorityBounds.from : `range:${range}`,
    to: periodMode === "custom" ? currentAuthorityBounds.to : null,
    departmentId: currentAuthorityDepartment,
    userId: userId || null,
    participant: participantFilter || null,
    initialChoiceId: initialChoiceId || null,
  });
  const currentSatisfactionKey = reportAuthorityKey({
    from: periodMode === "custom" ? currentAuthorityBounds.from : `range:${range}`,
    to: periodMode === "custom" ? currentAuthorityBounds.to : null,
    channel: channel || null,
    departmentId: currentAuthorityDepartment,
    userId: userId || null,
    participant: participantFilter || null,
    initialChoiceId: initialChoiceId || null,
  });
  const activeScopeLoading = loading ||
    (activeTab === "satisfaction" && satisfactionLoading) ||
    ((activeTab === "agents" || activeTab === "overview" || activeTab === "conversations") && completedServiceLoading) ||
    (activeTab === "sessions" && sessionsLoading) ||
    (activeTab === "measurement" && measurementLoading);
  const activeScopeValid = Boolean(report) &&
    (activeTab !== "satisfaction" || Boolean(satisfactionReport) && satisfactionSnapshotKey === currentSatisfactionKey) &&
    (activeTab !== "sessions" || Boolean(sessionReport)) &&
    (activeTab !== "measurement" || Boolean(receptiveSessionReport && activeMessageReport &&
      operationalPeriodMatchesMonthlyBounds(report?.periodFrom, report?.periodTo, measurementAuthorityBounds))) &&
    (!(["agents", "overview", "conversations"] as ReportsTab[]).includes(activeTab) || Boolean(completedServiceReport) && completedServiceSnapshotKey === currentCompletedServiceKey);
  const contextualOutputsValid = !activeScopeLoading && activeScopeValid;
  const conversationAuthorityFiltersNotApplicable = Boolean(participantFilter || initialChoiceId) &&
    (activeTab === "sessions" || activeTab === "measurement");
  const completedServiceHistoryNote = completedServiceHistoryMessage(completedServiceReport);
  const outputContext = (reportName: string, total: number, options?: { dataReference?: string; period?: string; limitations?: string[]; independent?: boolean; totalLabel?: string; subtotals?: Array<{ label: string; value: ReportOutputCell }> }): ReportOutputContext => ({
    organization: tenant?.name || "Organização autenticada",
    report: reportName,
    period: options?.period ?? periodLabel,
    filters: options?.independent
      ? [`Filtros de conversa não aplicáveis: ${participantFilter || initialChoiceId ? "participação e/ou escolha inicial" : "nenhum"}`]
      : [
          `Canal: ${channelLabel}`,
          `Setor: ${departmentLabel}`,
          `Atendente/participação: ${userLabel}`,
          `Escolha inicial: ${initialChoiceLabel}`,
          `Duplicados: ${dedupe ? "desconsiderados" : "incluídos"}`,
        ],
    dataReference: options?.dataReference ?? (report?.dataAsOf ? formatDateTime(report.dataAsOf) : "Indisponível"),
    generatedAt: formatDateTime(new Date().toISOString()),
    temporalBasis: activeTab !== "exports" ? REPORT_TEMPORAL_BASIS[activeTab]
      : reportName === "Acessos/Sessões" ? REPORT_TEMPORAL_BASIS.sessions
        : /concluídos/i.test(reportName) ? "Ciclos encerrados no período, por hora, setor e responsável do fechamento."
          : REPORT_TEMPORAL_BASIS.conversations,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    total,
    totalLabel: options?.totalLabel ?? "linhas",
    subtotals: options?.subtotals,
    limitations: options?.limitations ?? (["overview", "automation", "sla", "agents"].includes(activeTab) ? reportCoverageNotes(report) : undefined),
  });
  const activeOutputContext = outputContext(
    REPORT_TABS.find((item) => item.id === activeTab)?.label ?? "Relatório",
    activeTab === "sessions" ? sessionReport?.total ?? 0
      : activeTab === "satisfaction" ? satisfactionReport?.total ?? 0
        : activeTab === "measurement" ? (receptiveSessionReport?.rows.length ?? 0) + (activeMessageReport?.rows.length ?? 0)
          : activeTab === "agents" ? (report?.conversations?.length ?? 0) + (completedServiceReport?.totalCompleted ?? 0)
            : report?.conversations?.length ?? 0,
    activeTab === "sessions"
      ? { period: `${formatDateTime(sessionReport?.periodFrom)} a ${formatDateTime(sessionReport?.periodTo)}`, dataReference: `${formatDateTime(sessionReport?.periodFrom)} a ${formatDateTime(sessionReport?.periodTo)}`, independent: true, totalLabel: "sessões", limitations: [SESSION_AUDIT_DISCLAIMER_COPY] }
      : activeTab === "satisfaction"
        ? { period: `${formatDateTime(satisfactionReport?.filters.from)} a ${formatDateTime(satisfactionReport?.filters.to)}`, dataReference: `${formatDateTime(satisfactionReport?.filters.from)} a ${formatDateTime(satisfactionReport?.filters.to)}`, totalLabel: "respostas" }
        : activeTab === "measurement"
          ? { period: `Competência ${competenceMonth}`, dataReference: [receptiveSessionReport?.generatedAt, activeMessageReport?.generatedAt].filter(Boolean).map(formatDateTime).join(" / ") || "Indisponível", independent: true, totalLabel: "linhas de evidência", subtotals: [{ label: "sessões receptivas", value: receptiveSessionReport?.rows.length ?? 0 }, { label: "campanhas/mensagens ativas", value: activeMessageReport?.rows.length ?? 0 }] }
          : activeTab === "automation"
            ? { totalLabel: "ciclos" }
            : activeTab === "agents"
              ? { totalLabel: "registros gerenciais" }
              : activeTab === "conversations"
                ? { totalLabel: "ciclos", subtotals: [{ label: "conversas", value: report?.totalConversations ?? 0 }] }
                : activeTab === "sla"
                  ? { totalLabel: "indicadores" }
                  : { totalLabel: "conversas" }
  );
  const invokeWithOutputContext = <T,>(context: ReportOutputContext, callback: () => T) => {
    currentEventOutputContext = context;
    try { return callback(); } finally { currentEventOutputContext = undefined; }
  };
  const handleActiveCsvExportWithContext = () => invokeWithOutputContext(activeOutputContext, handleActiveCsvExport);

  return (
    <AppShell
      session={session}
      title="Relatórios"
      subtitle="Acompanhe tempos de resposta e volume de atendimento do seu time."
    >
      <FeedbackToast message={success} {...toastHandlers} />
      <FeedbackToast message={error} variant="error" {...toastHandlers} />

      <div className="reports-theme grid gap-4">
        {retentionDays !== null && retentionDays < 30 ? (
          <section className="report-notice-panel rounded-lg border border-amber-300/30 bg-amber-500/10 p-3 text-sm text-amber-50">
            A retenção LGPD está configurada para {retentionDays} dia
            {retentionDays === 1 ? "" : "s"}. Relatórios e histórico operacional podem ficar reduzidos quando a retenção for executada.
          </section>
        ) : null}

      <section className="report-filter-panel rounded-xl border border-white/10 bg-white/5 p-3 sm:p-4">
        <div className="flex flex-col gap-3 border-b border-white/10 pb-3 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <p className="text-xs font-medium uppercase tracking-wide text-white/45">Contexto global</p>
            <h2 className="mt-1 text-lg font-semibold text-white">{periodLabel}</h2>
            <div className="mt-2 flex flex-wrap gap-2">
              <ReportBadge tone="info">Canal: {channelLabel}</ReportBadge>
              <ReportBadge tone="neutral">Setor: {departmentLabel}</ReportBadge>
              <ReportBadge tone="neutral">Atendente: {userLabel}</ReportBadge>
              <ReportBadge tone="neutral">Escolha inicial: {initialChoiceLabel}</ReportBadge>
              {dedupe ? <ReportBadge tone="warn">Duplicados desconsiderados</ReportBadge> : null}
            </div>
          </div>
          {hasGlobalFilters ? (
            <button
              type="button"
              onClick={() => {
                if (activeTab === "measurement") handleCompetenceChange(currentCompetenceMonth());
                setPeriodMode("preset");
                setRange("7d");
                setChannel("");
                setUserId("");
                setParticipantFilter("");
                setInitialChoiceId("");
                setDepartmentId("");
                setDedupe(false);
              }}
              className="w-fit rounded-md border border-white/15 px-3 py-2 text-sm text-white/75 hover:bg-white/10 hover:text-white"
            >
              Limpar filtros
            </button>
          ) : null}
        </div>

        <div className="mt-4 grid min-w-0 gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {activeTab === "measurement" ? (
            <label className="grid gap-1 text-sm">
              <span className="text-white/70">Competência</span>
              <input
                type="month"
                value={competenceMonth}
                onChange={(event) => handleCompetenceChange(event.target.value)}
                className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
              />
            </label>
          ) : <>
          <label className="grid gap-1 text-sm">
            <span className="text-white/70">Tipo de período</span>
            <select
              className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
              value={periodMode}
              onChange={(event) => setPeriodMode(event.target.value as "preset" | "custom")}
            >
              <option value="preset">Período rápido</option>
              <option value="custom">Período exato</option>
            </select>
          </label>
          {periodMode === "preset" ? (
            <label className="grid gap-1 text-sm">
              <span className="text-white/70">Período rápido</span>
              <select
                className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                value={range}
                onChange={(event) => setRange(event.target.value as ConversationReportRange)}
              >
                {REPORT_RANGES.map((item) => (
                  <option key={item} value={item}>
                    {RANGE_LABELS[item]}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Início exato</span>
                <input
                  type="datetime-local"
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={customFrom}
                  onChange={(event) => setCustomFrom(event.target.value)}
                />
              </label>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Fim exato</span>
                <input
                  type="datetime-local"
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={customTo}
                  onChange={(event) => setCustomTo(event.target.value)}
                />
              </label>
            </>
          )}
          </>}
          <label className="grid gap-1 text-sm">
            <span className="text-white/70">Canal</span>
            <select
              className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
              value={channel}
              onChange={(event) => setChannel(event.target.value)}
            >
              {REPORT_CHANNELS.map((item) => (
                <option key={item.value || "all"} value={item.value}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          <label className="grid gap-1 text-sm">
            <span className="text-white/70">Atendente</span>
            <select
              className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
              value={participantFilter === "automation" ? "__automation__" : userId}
              onChange={(event) => {
                if (event.target.value === "__automation__") {
                  setParticipantFilter("automation");
                  setUserId("");
                } else {
                  setParticipantFilter("");
                  setUserId(event.target.value);
                }
              }}
            >
              <option value="">Todos</option>
              <option value="__automation__">Automação</option>
              {visibleReportUsers.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name} ({getUserRoleUxLabel(item.role)})
                </option>
              ))}
            </select>
          </label>
          {report?.initialChoiceFilterApplicable ? <label className="grid gap-1 text-sm">
            <span className="text-white/70">Escolha inicial</span>
            <select
              className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
              value={initialChoiceId}
              onChange={(event) => setInitialChoiceId(event.target.value)}
            >
              <option value="">Todas</option>
              {(report?.initialChoiceDistribution ?? []).map((item) => (
                <option key={item.optionIdentity} value={item.optionIdentity}>{item.optionLabel} ({item.cycles})</option>
              ))}
            </select>
          </label> : null}
          <label className="grid gap-1 text-sm">
            <span className="text-white/70">Setor</span>
            <select
              className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky disabled:cursor-not-allowed disabled:opacity-60"
              value={departmentId}
              onChange={(event) => setDepartmentId(event.target.value)}
              disabled={!canFilterDepartment}
            >
              <option value="">Todos</option>
              {departments.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                  {!item.isActive ? " (inativo)" : ""}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-end">
            <label className="flex min-h-10 w-full items-center gap-2 rounded-md border border-white/15 bg-white/5 px-3 py-2 text-sm text-white/80">
              <input
                type="checkbox"
                className="h-4 w-4 rounded border-white/30 bg-re7-navy"
                checked={dedupe}
                onChange={(event) => setDedupe(event.target.checked)}
              />
              Desconsiderar duplicados
            </label>
          </div>
        </div>
      </section>

      <nav
        aria-label="Seções de relatórios"
        role="tablist"
        className="report-tabs flex gap-2 overflow-x-auto rounded-xl border border-white/10 bg-white/5 p-2"
      >
        {REPORT_TABS.map((tab) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`reports-panel-${tab.id}`}
              id={`reports-tab-${tab.id}`}
              onClick={() => handleTabChange(tab.id)}
              className={`min-w-[11rem] rounded-lg border px-3 py-2 text-left transition focus:outline-none focus:ring-2 focus:ring-re7-sky/70 ${
                selected
                  ? "border-re7-sky/40 bg-re7-sky/15 text-white"
                  : "border-transparent text-white/65 hover:border-white/10 hover:bg-white/5 hover:text-white"
              }`}
            >
              <span className="block text-sm font-semibold">{tab.label}</span>
              <span className="mt-0.5 block text-xs text-white/50">{tab.description}</span>
            </button>
          );
        })}
      </nav>

      {loading ? (
        <section className="report-section rounded-xl border border-white/10 bg-white/5 p-4 text-sm text-white/65">
          Carregando relatórios sem limpar o contexto da página...
        </section>
      ) : null}

      <div
        role="tabpanel"
        id={`reports-panel-${activeTab}`}
        aria-labelledby={`reports-tab-${activeTab}`}
        className="grid gap-4"
      >
        <section className="report-info-panel rounded-lg border border-sky-300/20 bg-sky-500/10 p-3 text-xs text-sky-50">
          {REPORT_TEMPORAL_BASIS[activeTab]}
          {(activeTab === "overview" || activeTab === "conversations" || activeTab === "sla") && (
            <span className="mt-1 block">Referência do relatório {formatDateTime(report?.dataAsOf)} ({Intl.DateTimeFormat().resolvedOptions().timeZone}).</span>
          )}
          {conversationAuthorityFiltersNotApplicable ? <span className="mt-1 block text-amber-100">Os filtros Atendente = Automação e Escolha inicial não se aplicam a esta autoridade independente e não alteram os dados desta aba.</span> : null}
        </section>
        {["overview", "conversations", "automation", "sla", "agents"].includes(activeTab) &&
          reportCoverageNotes(report).map((note) => <p key={note} className="text-xs text-white/70">{note}</p>)}
        {activeTab !== "exports" ? (
          <section className="report-section flex flex-col gap-3 rounded-lg border border-white/10 bg-white/5 p-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="text-sm font-semibold text-white">Saídas deste recorte</p>
              <p className="mt-1 text-xs text-white/55">CSV e impressão usam os filtros desta aba e abrangem todos os registros, não apenas a página visível.</p>
            </div>
            <div className="flex flex-wrap gap-2" data-report-output-actions="active-tab">
              <button type="button" onClick={handleActiveCsvExportWithContext} disabled={!contextualOutputsValid || exporting || exportingSessions || exportingSatisfaction || Boolean(exportingCompletedServices)} className="rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-xs font-semibold hover:bg-re7-sky/20 disabled:opacity-50">Exportar CSV</button>
              <button type="button" onClick={() => void handleGeneratePdf(activeTab)} disabled={!contextualOutputsValid} className="rounded-md border border-emerald-300/30 bg-emerald-500/15 px-3 py-2 text-xs font-semibold hover:bg-emerald-500/25 disabled:opacity-50">Imprimir / Salvar PDF</button>
            </div>
          </section>
        ) : null}
        {activeTab === "overview" ? (
          <>
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Conversas" value={report?.totalConversations ?? "-"} tone="info" detail="Criadas no período e filtros atuais." />
              <KpiCard label="Em atendimento agora" value={slaOperational.inProgress} tone="info" detail="Conversas atualmente atribuídas conforme os filtros." />
              <KpiCard label="Aguardando agora" value={slaOperational.waitingFirstResponse} tone="warn" detail="Conversas atualmente sem primeira resposta." />
              <KpiCard label="Fechadas agora" value={slaOperational.closed} tone="neutral" detail="Conversas encerradas no estado atual." />
              <KpiCard
                label="Atendimentos concluídos"
                value={completedServiceReport?.totalCompleted ?? "-"}
                tone="ok"
                detail="Ciclos/protocolos encerrados no período."
              />
              <KpiCard label="Primeira resposta média" value={formatSeconds(report?.avgFirstResponseTimeSec ?? null)} tone="ok" />
              <KpiCard label="Resolução média" value={formatSeconds(report?.avgResolutionTimeSec ?? null)} tone="ok" />
              <KpiCard
                label="Pontos fora do SLA"
                value={reportSlaBreaches(report)}
                tone={(report?.slaBreaches ?? 0) > 0 ? "risk" : "ok"}
                detail="Usa a fórmula atual do relatório."
              />
              <KpiCard label="Atribuições humanas registradas" value={report?.humanAssignmentCount ?? report?.humanTransferCount ?? "-"} tone="neutral" detail="Transferências comprovadas são apresentadas separadamente quando há evento específico." />
            </section>
            <section className="report-info-panel rounded-lg border border-sky-300/20 bg-sky-500/10 p-3 text-sm text-sky-50">
              Os números com “agora” descrevem o estado na consulta. Os demais seguem suas datas de referência no período selecionado.
            </section>
            <ReportSection
              title="Atendimentos concluídos por dia"
              description="Cada atendimento concluído corresponde a um ciclo/protocolo encerrado, contabilizado no momento do fechamento."
            >
              {completedServiceLoading ? <p className="px-4 pt-3 text-sm text-white/70">Carregando atendimentos concluídos...</p> : null}
              {completedServiceReport?.daily.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[420px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Dia</th>
                        <th className="px-3 py-2 text-right">Atendimentos concluídos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {completedServiceReport.daily.map((item) => (
                        <tr key={item.date} className="border-t border-white/10">
                          <td className="px-3 py-2">{item.date.split("-").reverse().join("/")}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{item.completedCount}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[{ value: "Total" }, { value: completedServiceReport.totalCompleted, align: "right" }]} />
                  </table>
                </div>
              ) : (
                <EmptyState>{completedServiceHistoryNote ?? "Não há atendimentos concluídos no período selecionado."}</EmptyState>
              )}
              {completedServiceHistoryNote ? (
                <p className="border-t border-white/10 px-4 py-3 text-xs text-white/55">{completedServiceHistoryNote}</p>
              ) : null}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "conversations" ? (
          <>
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Conversas iniciadas no período" value={report?.totalConversations ?? "-"} tone="info" />
              <KpiCard label="Ciclos com automação comprovada" value={report?.automatedConversations ?? "-"} tone="neutral" />
              <KpiCard label="Canais" value={report?.byChannel?.length ?? 0} tone="neutral" />
              <KpiCard label="Setores" value={report?.byDepartment.length ?? 0} tone="neutral" />
            </section>
            <div className="grid gap-4 xl:grid-cols-2">
              <ReportSection title="Por canal" description="Distribuição de conversas por canal no período.">
                {report?.byChannel?.length ? (
                  <table className="w-full text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Canal</th>
                        <th className="px-3 py-2 text-right">Conversas</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.byChannel.map((item) => (
                        <tr key={item.channel} className="border-t border-white/10">
                          <td className="px-3 py-2">{item.channelName}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{item.conversations}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[{ value: "Total" }, { value: report.totalConversations, align: "right" }]} />
                  </table>
                ) : (
                  <EmptyState>Não há dados por canal no período selecionado.</EmptyState>
                )}
              </ReportSection>
              <ReportSection title="Por setor" description="Distribuição operacional por setor.">
                {report?.byDepartment.length ? (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[560px] text-sm">
                      <thead className="bg-white/10 text-left">
                        <tr>
                          <th className="px-3 py-2">Setor</th>
                          <th className="px-3 py-2 text-right">Conversas</th>
                          <th className="px-3 py-2 text-right">Tempo médio</th>
                        </tr>
                      </thead>
                      <tbody>
                        {report.byDepartment.map((item) => (
                          <tr key={item.departmentId ?? "__none__"} className="border-t border-white/10">
                            <td className="px-3 py-2">{item.departmentName ?? "Sem setor / legado"}</td>
                            <td className="px-3 py-2 text-right tabular-nums">{item.conversations}</td>
                            <td className="px-3 py-2 text-right">{formatSeconds(item.avgResponseTimeSec)}</td>
                          </tr>
                        ))}
                      </tbody>
                      <ReportTableFooter cells={[{ value: "Subtotal agrupado por setor" }, { value: reportDepartmentCount(report), align: "right" }, { value: "—", align: "right" }]} />
                    </table>
                  </div>
                ) : (
                  <EmptyState>Não há dados por setor no período selecionado.</EmptyState>
                )}
              </ReportSection>
              <ReportSection
                title="Atendimentos concluídos por setor"
                description="Usa o setor registrado no fechamento do ciclo/protocolo."
              >
                <CompletedServiceBucketTable
                  titleColumn="Setor"
                  rows={completedServiceReport?.byDepartment ?? []}
                  emptyMessage={completedServiceHistoryNote ?? "Não há atendimentos concluídos por setor no período selecionado."}
                />
              </ReportSection>
            </div>
            <ReportSection title="Protocolos" description="Detalhamento integral do recorte atual, sem truncamento silencioso.">
              <p className="px-4 pt-3 text-xs text-white/55">Total filtrado: {report?.totalCycles ?? report?.conversations?.length ?? 0} ciclos. Exibidos: {report?.conversations?.length ?? 0}.</p>
              {report?.conversations?.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Protocolo</th>
                        <th className="px-3 py-2">Contato comprovado</th>
                        <th className="px-3 py-2">Canal</th>
                        <th className="px-3 py-2">Setor</th>
                        <th className="px-3 py-2">Escolha inicial operacional</th>
                        <th className="px-3 py-2">Escolha de departamento</th>
                        <th className="px-3 py-2">Situação</th>
                        <th className="px-3 py-2">Início</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.conversations.map((item) => (
                        <tr key={`${item.conversationId}:${item.cycleId ?? item.startedAt}`} className="border-t border-white/10">
                          <td className="px-3 py-2 font-mono text-xs">{item.protocol}</td>
                          <td className="px-3 py-2">{item.contactPhone ?? "Indisponível"}</td>
                          <td className="px-3 py-2">{item.channelName}</td>
                          <td className="px-3 py-2">{item.departmentName ?? "Indisponível"}
                            {item.departmentName && item.departmentAuthority === "conversation" &&
                              <span className="block text-xs text-white/55">Cadastro da conversa</span>}</td>
                          <td className="px-3 py-2">{initialChoiceEvidenceLabel(item)}</td>
                          <td className="px-3 py-2">{item.departmentChoice?.optionLabel ?? "Indisponível"}</td>
                          <td className="px-3 py-2">
                            <span className={`inline-flex rounded-full border px-2 py-1 text-xs ${getReportStatusTone(item.status)}`}>
                              {item.status ? getConversationStatusUxLabel(item.status as Parameters<typeof getConversationStatusUxLabel>[0]) : "Indisponível"}
                            </span>
                            <span className="ml-1 text-xs text-white/55">{reportStatusReference(item.statusReference)}</span>
                          </td>
                          <td className="px-3 py-2">{formatDateTime(item.startedAt)}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[{ value: "Total de ciclos/protocolos", colSpan: 7 }, { value: report.totalCycles ?? report.conversations.length, align: "right" }]} />
                  </table>
                </div>
              ) : (
                <EmptyState>Nenhum protocolo no período selecionado.</EmptyState>
              )}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "automation" ? (
          <>
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Automação comprovada" value={report?.participationEvidence?.automationProven ?? report?.automatedConversations ?? 0} tone="info" detail="Não implica exclusividade." />
              <KpiCard label="Humano comprovado" value={report?.participationEvidence?.humanProven ?? 0} tone="neutral" detail="Não implica exclusividade." />
              <KpiCard label="Automação e humano comprovados" value={report?.participationEvidence?.bothProven ?? 0} tone="warn" />
              <KpiCard label="Evidência insuficiente" value={report?.participationEvidence?.neitherProven ?? 0} tone="neutral" />
            </section>
            <ReportSection title="Ciclos e participação" description="Participação comprovada por ciclo; ausência de evento não é tratada como exclusividade.">
              <p className="px-4 pt-3 text-xs text-white/55">Total filtrado: {report?.totalCycles ?? 0} ciclos. Exibidos: {report?.conversations?.length ?? 0}.</p>
              {report?.conversations?.length ? <div className="overflow-x-auto"><table className="w-full min-w-[1080px] text-sm"><thead className="bg-white/10 text-left"><tr><th className="px-3 py-2">Protocolo</th><th className="px-3 py-2">Contato comprovado</th><th className="px-3 py-2">Perfil</th><th className="px-3 py-2">Escolha operacional</th><th className="px-3 py-2">Escolha de departamento</th><th className="px-3 py-2">Participação</th><th className="px-3 py-2">Início</th></tr></thead><tbody>{report.conversations.map((item) => <tr key={`automation:${item.conversationId}:${item.cycleId ?? item.startedAt}`} className="border-t border-white/10"><td className="px-3 py-2 font-mono text-xs">{item.protocol}</td><td className="px-3 py-2">{item.contactPhone ?? "Indisponível"}</td><td className="px-3 py-2">{automationProfileLabel(item)}</td><td className="px-3 py-2">{initialChoiceEvidenceLabel(item)}</td><td className="px-3 py-2">{item.departmentChoice?.optionLabel ?? "Indisponível"}</td><td className="px-3 py-2">{participationLabel(item)}</td><td className="px-3 py-2">{formatDateTime(item.startedAt)}</td></tr>)}</tbody><ReportTableFooter cells={[{ value: "Total de ciclos/protocolos", colSpan: 6 }, { value: report.totalCycles ?? report.conversations.length, align: "right" }]} /></table></div> : <EmptyState>Nenhum ciclo no recorte.</EmptyState>}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "sla" ? (
          <>
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Aguardando primeira resposta agora" value={slaOperational.waitingFirstResponse} tone="warn" />
              <KpiCard label="Em atendimento agora" value={slaOperational.inProgress} tone="info" />
              <KpiCard label="Aguardando cliente agora" value={slaOperational.waitingUser} tone="neutral" />
              <KpiCard label="Fechados agora" value={slaOperational.closed} tone="neutral" />
              <KpiCard label="Média primeira resposta" value={formatSeconds(slaOperational.avgFirstResponseTimeSec)} tone="ok" />
              <KpiCard label="Média resolução" value={formatSeconds(slaOperational.avgResolutionTimeSec)} tone="ok" />
              <KpiCard
                label="Pontos fora do SLA"
                value={reportSlaBreaches(report)}
                tone={(report?.slaBreaches ?? 0) > 0 ? "risk" : "ok"}
                detail="Mantém a fórmula existente."
              />
            </section>
            <section className="report-section rounded-lg border border-white/10 bg-white/5 p-3 text-sm text-white/65">
              SLA por responsável não é inferido nesta tela. Sem registro confiável do responsável no evento de SLA, essa leitura permanece fora do escopo.
            </section>
          </>
        ) : null}

        {activeTab === "agents" ? (
          <>
            <ReportSection
              title="Atividade dos atendentes"
              description="Mensagens humanas enviadas no período em conversas elegíveis, com autoria persistida no envio."
            >
              {report?.agentMessageActivity?.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[520px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Atendente</th>
                        <th className="px-3 py-2 text-right">Mensagens enviadas</th>
                      </tr>
                    </thead>
                    <tbody>
                      {report.agentMessageActivity.map((item) => (
                        <tr key={item.userId} className="border-t border-white/10">
                          <td className="px-3 py-2">{formatUserDisplayName(item.userName, userNameById.get(item.userId) ?? "-")}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{item.outboundMessages}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[
                      { value: "Total" },
                      { value: report.agentMessageActivity.reduce((total, item) => total + item.outboundMessages, 0), align: "right" },
                    ]} />
                  </table>
                </div>
              ) : (
                <EmptyState>Nenhuma mensagem com autoria registrada neste período.</EmptyState>
              )}
            </ReportSection>
            <section className="report-info-panel rounded-lg border border-sky-300/20 bg-sky-500/10 p-3 text-sm text-sky-50">
              {AGENT_ACTIVITY_HISTORY_NOTE}
            </section>
            <ReportSection
              title="Conversas atribuídas por atendente"
              description="Conversas únicas por atendente com atribuição comprovada no ciclo. Uma conversa pode constar para mais de um atendente."
            >
              {assignedConversations.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Atendente</th>
                        <th className="px-3 py-2 text-right">Conversas atribuídas</th>
                        <th className="px-3 py-2 text-right">Tempo médio de resposta</th>
                      </tr>
                    </thead>
                    <tbody>
                      {assignedConversations.map((item) => (
                        <tr key={item.userId} className="border-t border-white/10">
                          <td className="px-3 py-2">{userNameById.get(item.userId) ?? "-"}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{item.conversations}</td>
                          <td className="px-3 py-2 text-right">{formatSeconds(item.avgResponseTimeSec)}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[
                      { value: assignedTotal.label },
                      { value: assignedTotal.value, align: "right" },
                      { value: "—", align: "right" },
                    ]} />
                  </table>
                  {assignedTotal.detail ? <p className="px-3 py-2 text-xs text-amber-100/80">{assignedTotal.detail}</p> : null}
                </div>
              ) : (
                <EmptyState>Nenhuma atribuição registrada no período.</EmptyState>
              )}
            </ReportSection>
            <ReportSection
              title="Atendimentos concluídos por atendente"
              description="Cada atendimento concluído corresponde a um ciclo/protocolo encerrado, contabilizado no momento do fechamento."
            >
              <CompletedServiceBucketTable
                titleColumn="Atendente"
                rows={completedServiceReport?.byAgent ?? []}
                emptyMessage={completedServiceHistoryNote ?? "Nenhum atendimento concluído por atendente no período selecionado."}
              />
            </ReportSection>
            <ReportSection
              title="Conversas atribuídas — detalhamento"
              description="Protocolos e contatos vinculados aos atendentes no recorte atual; contatos sem identidade telefônica comprovada permanecem indisponíveis."
            >
              {report?.conversations?.some((item) => item.assignedUserIds.length > 0) ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[960px] text-sm">
                    <thead className="bg-white/10 text-left"><tr><th className="px-3 py-2">Protocolo</th><th className="px-3 py-2">Contato</th><th className="px-3 py-2">Atendente(s)</th><th className="px-3 py-2">Canal</th><th className="px-3 py-2">Início</th></tr></thead>
                    <tbody>{report.conversations
                      .filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId)))
                      .map((item) => (
                        <tr key={`assigned:${item.conversationId}:${item.cycleId ?? item.startedAt}`} className="border-t border-white/10">
                          <td className="px-3 py-2 font-mono text-xs">{item.protocol}</td>
                          <td className="px-3 py-2">{item.contactPhone ?? "Indisponível"}</td>
                          <td className="px-3 py-2">{reportAssigneeNames(item, userNameById)}</td>
                          <td className="px-3 py-2">{item.channelName}</td>
                          <td className="px-3 py-2">{formatDateTime(item.startedAt)}</td>
                        </tr>
                      ))}</tbody>
                    <ReportTableFooter cells={[{ value: "Total de ciclos/protocolos detalhados", colSpan: 4 }, { value: report.conversations.filter((item) => item.assignedUserIds.length > 0 && (!userId || item.assignedUserIds.includes(userId))).length, align: "right" }]} />
                  </table>
                </div>
              ) : <EmptyState>Nenhuma conversa atribuída detalhada no período selecionado.</EmptyState>}
            </ReportSection>
            <ReportSection
              title="Atendimentos concluídos por setor e atendente"
              description="Usa setor e atendente registrados no snapshot de fechamento; mudanças posteriores da conversa não alteram esta leitura."
            >
              {completedServiceReport?.byDepartmentAgent.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Setor</th>
                        <th className="px-3 py-2">Atendente</th>
                        <th className="px-3 py-2 text-right">Atendimentos concluídos</th>
                      </tr>
                    </thead>
                    <tbody>
                      {completedServiceReport.byDepartmentAgent.map((item) => (
                        <tr
                          key={`${item.departmentId ?? "__none_department__"}:${item.assignedUserId ?? "__none_agent__"}`}
                          className="border-t border-white/10"
                        >
                          <td className="px-3 py-2">{item.departmentName}</td>
                          <td className="px-3 py-2">{item.agentName}</td>
                          <td className="px-3 py-2 text-right tabular-nums">{item.completedCount}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[{ value: "Total", colSpan: 2 }, { value: completedServiceReport.totalCompleted, align: "right" }]} />
                  </table>
                </div>
              ) : (
                <EmptyState>{completedServiceHistoryNote ?? "Nenhum atendimento concluído por setor e atendente no período selecionado."}</EmptyState>
              )}
            </ReportSection>
            <ReportSection
              title="Detalhamento dos atendimentos concluídos"
              description="Ciclos encerrados no período, com setor e responsável no fechamento. Identidades ausentes ou anonimizadas permanecem indisponíveis."
            >
              {completedServiceReport?.details.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[980px] text-sm">
                    <thead className="bg-white/10 text-left"><tr><th className="px-3 py-2">Protocolo</th><th className="px-3 py-2">Fechamento</th><th className="px-3 py-2">Atendente</th><th className="px-3 py-2">Contato</th><th className="px-3 py-2">Telefone</th><th className="px-3 py-2">Setor</th><th className="px-3 py-2">Fila</th></tr></thead>
                    <tbody>{completedServiceReport.details.map((item) => (
                      <tr key={item.id} className="border-t border-white/10"><td className="px-3 py-2 font-mono text-xs">{item.protocol}</td><td className="px-3 py-2">{formatDateTime(item.closedAt)}</td><td className="px-3 py-2">{item.agentName}</td><td className="px-3 py-2">{item.contactName ?? "Indisponível"}</td><td className="px-3 py-2">{item.contactPhone ?? "Indisponível"}</td><td className="px-3 py-2">{item.departmentName}</td><td className="px-3 py-2">{item.queueName}</td></tr>
                    ))}</tbody>
                    <ReportTableFooter cells={[{ value: "Total de registros", colSpan: 6 }, { value: completedServiceReport.totalCompleted, align: "right" }]} />
                  </table>
                </div>
              ) : <EmptyState>{completedServiceHistoryNote ?? "Nenhum atendimento concluído detalhado no período selecionado."}</EmptyState>}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "satisfaction" ? (
          <>
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Média CSAT" value={formatScore(satisfactionReport?.summary.averageScore ?? null)} tone="ok" />
              <KpiCard label="Pesquisas enviadas" value={satisfactionReport?.summary.sent ?? "-"} tone="info" />
              <KpiCard label="Respostas das pesquisas do recorte" value={satisfactionReport?.summary.responded ?? "-"} tone="neutral" />
              <KpiCard label="Taxa de resposta" value={formatPercent(satisfactionReport?.summary.responseRate ?? null)} tone="neutral" />
            </section>
            <div className="report-section rounded-lg border border-white/10 bg-white/5 p-4">
              <div>
                <h2 className="text-sm font-semibold text-white">Satisfação</h2>
                <p className="mt-1 text-xs leading-relaxed text-white/55">
                  Usa o período, setor, atendente e canal selecionados nos filtros acima.
                </p>
              </div>
            </div>
            <ReportSection title="Distribuição" description="Percentuais calculados sobre as respostas recebidas.">
              {satisfactionLoading ? <p className="px-4 pt-3 text-sm text-white/70">Carregando satisfação...</p> : null}
              {(satisfactionReport?.summary.responded ?? 0) > 0 ? (
                <div className="grid gap-2 p-4">
                  {SATISFACTION_SCORE_LABELS.map((item) => {
                    const count = satisfactionReport?.summary.distribution[String(item.score)] ?? 0;
                    const percentage = satisfactionReport?.summary.responded ? count / satisfactionReport.summary.responded : 0;
                    return (
                      <div
                        key={item.score}
                        className="grid gap-2 rounded-lg border border-white/10 bg-re7-navy/40 p-3 text-sm md:grid-cols-[minmax(0,1fr)_9rem_7rem]"
                      >
                        <div className="flex items-center gap-2">
                          <ReportBadge tone={item.tone}>{item.score}</ReportBadge>
                          <span>{item.label}</span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-white/10 md:self-center">
                          <div className="h-full rounded-full bg-re7-sky" style={{ width: `${Math.min(100, Math.max(0, percentage * 100))}%` }} />
                        </div>
                        <div className="text-left text-white/70 md:text-right">
                          <span className="font-semibold text-white">{count}</span> · {formatPercent(percentage)}
                        </div>
                      </div>
                    );
                  })}
                  <div className="flex items-center justify-between border-t-2 border-white/20 bg-white/10 px-3 py-2 text-sm font-semibold">
                    <span>Total de respostas</span>
                    <span className="tabular-nums">{satisfactionReport?.summary.responded ?? 0}</span>
                  </div>
                </div>
              ) : (
                <EmptyState>Nenhuma resposta de satisfação no período selecionado.</EmptyState>
              )}
            </ReportSection>
            <ReportSection
              title="Satisfação por atendente"
              description="Usa o atendente registrado na pesquisa enviada; transferências posteriores não alteram a atribuição histórica."
            >
              <SatisfactionAggregateTable
                titleColumn="Atendente"
                rows={satisfactionReport?.summary.byAgent ?? []}
                totals={satisfactionReport?.summary ?? { sent: 0, responded: 0, responseRate: 0, averageScore: null, distribution: {} }}
                emptyMessage="Nenhuma resposta atribuída a atendentes neste período."
                fallbackName="Atendente sem nome"
              />
            </ReportSection>
            <ReportSection
              title="Satisfação por setor"
              description="Usa o setor registrado na pesquisa enviada; mudanças posteriores da conversa não alteram a atribuição histórica."
            >
              <SatisfactionAggregateTable
                titleColumn="Setor"
                rows={satisfactionReport?.summary.byDepartment ?? []}
                totals={satisfactionReport?.summary ?? { sent: 0, responded: 0, responseRate: 0, averageScore: null, distribution: {} }}
                emptyMessage="Nenhuma resposta atribuída a setores neste período."
                fallbackName="Setor sem nome"
              />
            </ReportSection>
            <ReportSection title="Respostas" description="Tabela analítica das avaliações recebidas.">
              <div className="overflow-x-auto">
                {satisfactionReport?.rows.length ? (
                  <table className="w-full min-w-[920px] text-sm">
                    <thead className="bg-white/10 text-left">
                      <tr>
                        <th className="px-3 py-2">Data</th>
                        <th className="px-3 py-2">Protocolo</th>
                        <th className="px-3 py-2">Setor</th>
                        <th className="px-3 py-2">Atendente</th>
                        <th className="px-3 py-2">Nota</th>
                        <th className="px-3 py-2">Comentário</th>
                      </tr>
                    </thead>
                    <tbody>
                      {satisfactionReport.rows.map((item) => (
                        <tr key={item.surveyId} className="border-t border-white/10">
                          <td className="px-3 py-2">{formatDateTime(item.answeredAt ?? item.sentAt)}</td>
                          <td className="px-3 py-2">{item.protocol ?? "-"}</td>
                          <td className="px-3 py-2">{item.departmentName ?? "Sem setor"}</td>
                          <td className="px-3 py-2">{item.assignedUserName ?? "Sem atendente"}</td>
                          <td className="px-3 py-2">
                            <span className="inline-flex rounded-full border border-white/15 bg-white/5 px-2 py-1 text-xs text-white/80">
                              {item.score} - {item.scoreLabel}
                            </span>
                          </td>
                          <td className="max-w-[24rem] px-3 py-2 text-white/70">{item.comment || "-"}</td>
                        </tr>
                      ))}
                    </tbody>
                    <ReportTableFooter cells={[{ value: "Total de registros", colSpan: 5 }, { value: satisfactionReport.total, align: "right" }]} />
                  </table>
                ) : (
                  <EmptyState>Nenhuma resposta de satisfação no período selecionado.</EmptyState>
                )}
              </div>
              {satisfactionReport ? (
                <div className="flex flex-col gap-2 border-t border-white/10 px-4 py-3 text-xs text-white/55 sm:flex-row sm:items-center sm:justify-between">
                  <span>
                    Total: {satisfactionReport.total} respostas. Página {satisfactionReport.page} de {satisfactionReport.totalPages}.
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className="rounded-md border border-white/15 px-3 py-1.5 text-white disabled:cursor-not-allowed disabled:opacity-50"
                      disabled={satisfactionPage <= 1}
                      onClick={() => setSatisfactionPage((current) => Math.max(1, current - 1))}
                    >
                      Anterior
                    </button>
                    <button
                      type="button"
                      className="rounded-md border border-white/15 px-3 py-1.5 text-white disabled:cursor-not-allowed disabled:opacity-50"
                      disabled={satisfactionPage >= satisfactionReport.totalPages}
                      onClick={() => setSatisfactionPage((current) => Math.min(satisfactionReport.totalPages, current + 1))}
                    >
                      Próxima
                    </button>
                  </div>
                </div>
              ) : null}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "sessions" ? (
          <ReportSection
            title="Acessos/Sessões"
            description={SESSION_AUDIT_DISCLAIMER_COPY}
          >
            <div className="border-b border-white/10 px-4 py-3">
              <div className="rounded-lg border border-sky-300/25 bg-sky-500/10 p-3 text-sm text-sky-50">
                <p className="font-semibold">Auditoria histórica por início da sessão</p>
                <p className="mt-1 text-sky-50/80">{SESSION_STARTED_AT_FILTER_COPY}</p>
              </div>
            </div>
            <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-5">
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Sessões iniciadas a partir de</span>
                <input
                  type="datetime-local"
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={sessionFrom}
                  onChange={(event) => setSessionFrom(event.target.value)}
                  disabled={sessionOpenNowMode}
                />
              </label>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Sessões iniciadas até</span>
                <input
                  type="datetime-local"
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={sessionTo}
                  onChange={(event) => setSessionTo(event.target.value)}
                  disabled={sessionOpenNowMode}
                />
              </label>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Usuário</span>
                <select
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={sessionUserId}
                  onChange={(event) => setSessionUserId(event.target.value)}
                >
                  <option value="">Todos</option>
                  {visibleReportUsers.map((item) => (
                    <option key={item.id} value={item.id}>
                  {item.name} ({getUserRoleUxLabel(item.role)})
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Perfil</span>
                <select
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={sessionRole}
                  onChange={(event) => setSessionRole(event.target.value)}
                >
                  {SESSION_ROLE_FILTERS.map((item) => (
                    <option key={item.value || "all"} value={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="grid gap-1 text-sm">
                <span className="text-white/70">Situação</span>
                <select
                  className="w-full min-w-0 rounded-md border border-white/20 bg-re7-navy/80 px-3 py-2 text-white outline-none focus:border-re7-sky"
                  value={sessionStatus}
                  onChange={(event) => setSessionStatus(event.target.value as "" | AppSessionAuditStatus)}
                  disabled={sessionOpenNowMode}
                >
                  {SESSION_STATUS_FILTERS.map((item) => (
                    <option key={item.value || "all"} value={item.value}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="flex flex-col gap-3 px-4 pb-3 text-xs text-white/55 md:flex-row md:items-center md:justify-between">
              <div>
                <p>
                  {sessionOpenNowMode
                    ? "Modo operacional: mostra somente sessões abertas no intervalo técnico de validade atual. Não é indicador de presença online."
                    : "Período filtrado por sessões iniciadas no intervalo. Sessões vencidas aparecem como expiradas sem inferir saída por última atividade observada."}
                </p>
                {sessionReport ? (
                  <p className="mt-1">
                    Sessões no resultado: {sessionReport.total}. Abertas carregadas nesta página: {sessionOpenCountInResult}.
                  </p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => setSessionOpenNowMode((current) => !current)}
                className={`rounded-md border px-3 py-2 text-sm font-semibold ${
                  sessionOpenNowMode
                    ? "border-emerald-300/40 bg-emerald-500/20 text-emerald-50 hover:bg-emerald-500/30"
                    : "border-white/15 text-white/80 hover:bg-white/10"
                }`}
              >
                {sessionOpenNowMode ? "Voltar ao filtro histórico" : "Ver sessões abertas agora"}
              </button>
            </div>
            {sessionsLoading ? <p className="px-4 pb-3 text-sm text-white/70">Carregando acessos/sessões...</p> : null}
            <div className="overflow-x-auto border-t border-white/10">
              {sessionReport?.items.length ? (
                <table className="w-full min-w-[980px] text-sm">
                  <thead className="bg-white/10 text-left">
                    <tr>
                      <th className="px-3 py-2">Usuário</th>
                      <th className="px-3 py-2">Perfil</th>
                      <th className="px-3 py-2">Entrada</th>
                      <th className="px-3 py-2">Encerramento</th>
                      <th className="px-3 py-2">Motivo</th>
                      <th className="px-3 py-2">Duração observada</th>
                      <th className="px-3 py-2">Ultima atividade observada</th>
                      <th className="px-3 py-2">Situação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sessionReport.items.map((item) => (
                      <tr key={item.id} className="border-t border-white/10">
                        <td className="px-3 py-2">{formatUserDisplayName(item.userName, item.userName)}</td>
                        <td className="px-3 py-2 text-white/70">{getUserRoleUxLabel(item.role)}</td>
                        <td className="px-3 py-2">{formatDateTime(item.loginAt)}</td>
                        <td className="px-3 py-2">{item.endedAt ? formatDateTime(item.endedAt) : "-"}</td>
                        <td className="px-3 py-2 text-white/70">{getSessionEndReasonUxLabel(item.endReason, item.endReasonLabel)}</td>
                        <td className="px-3 py-2">{formatObservedDuration(item.durationObservedSec)}</td>
                        <td className="px-3 py-2">{formatDateTime(item.lastSeenAt)}</td>
                        <td className="px-3 py-2">
                          <span
                            className={`inline-flex rounded-full border px-2 py-1 text-xs ${getSessionStatusTone(item.status)}`}
                            title={item.status === "OPEN" ? "Sessão atualmente aberta pelos registros observados; não representa presença online ou jornada." : undefined}
                          >
                            {getSessionAuditStatusUxLabel(item.status)}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                  <ReportTableFooter cells={[{ value: "Total de registros", colSpan: 7 }, { value: sessionReport.total, align: "right" }]} />
                </table>
              ) : (
                <EmptyState>Nenhuma sessão encontrada no período selecionado.</EmptyState>
              )}
            </div>
            {sessionReport ? (
              <div className="flex flex-col gap-2 border-t border-white/10 px-4 py-3 text-xs text-white/55 sm:flex-row sm:items-center sm:justify-between">
                <span>
                  Total: {sessionReport.total} sessões observadas. Página {sessionReport.page} de {sessionReport.totalPages}.
                </span>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className="rounded-md border border-white/15 px-3 py-1.5 text-white disabled:cursor-not-allowed disabled:opacity-50"
                    disabled={sessionPage <= 1}
                    onClick={() => setSessionPage((current) => Math.max(1, current - 1))}
                  >
                    Anterior
                  </button>
                  <button
                    type="button"
                    className="rounded-md border border-white/15 px-3 py-1.5 text-white disabled:cursor-not-allowed disabled:opacity-50"
                    disabled={sessionPage >= sessionReport.totalPages}
                    onClick={() => setSessionPage((current) => Math.min(sessionReport.totalPages, current + 1))}
                  >
                    Próxima
                  </button>
                </div>
              </div>
            ) : null}
          </ReportSection>
        ) : null}

        {activeTab === "measurement" ? (
          <>
            {measurementLoading ? <p className="text-sm text-white/65">Carregando autoridades de medição...</p> : null}
            <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
              <KpiCard label="Conversas operacionais" value={report?.totalConversations ?? "-"} tone="info" />
              <KpiCard label={receptiveContractualPresentation.label} value={receptiveContractualPresentation.value} tone="neutral" detail={receptiveContractualPresentation.detail} />
              <KpiCard label={utilityContractualPresentation.label} value={utilityContractualPresentation.value} tone="neutral" detail={utilityContractualPresentation.detail} />
            </section>
            {receptiveContractualPresentation.historicalDetail ? (
              <section className="report-info-panel rounded-lg border border-sky-300/20 bg-sky-500/10 p-3 text-sm text-sky-50">
                {receptiveContractualPresentation.historicalDetail}
              </section>
            ) : null}
            <ReportSection title="Sessões receptivas">
              {receptiveSessionReport?.rows.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[720px] text-sm">
                    <thead className="bg-white/10 text-left"><tr><th className="px-3 py-2">Início</th><th className="px-3 py-2">Fim</th><th className="px-3 py-2">Canal</th><th className="px-3 py-2">Contato</th></tr></thead>
                    <tbody>{receptiveSessionReport.rows.map((item, index) => (
                      <tr key={`${item.sessionStartedAt}:${item.maskedContact ?? index}`} className="border-t border-white/10"><td className="px-3 py-2">{formatDateTime(item.sessionStartedAt)}</td><td className="px-3 py-2">{formatDateTime(item.sessionEndsAt)}</td><td className="px-3 py-2">{item.channelName}</td><td className="px-3 py-2">{item.maskedContact ?? "Anonimizado"}</td></tr>
                    ))}</tbody>
                    <ReportTableFooter cells={[{ value: "Total de registros detalhados", colSpan: 3 }, { value: receptiveSessionReport.rows.length, align: "right" }]} />
                  </table>
                </div>
              ) : <EmptyState>{receptiveContractualPresentation.historicalDetail ?? "Nenhuma sessão receptiva disponível para a competência."}</EmptyState>}
            </ReportSection>
            <ReportSection title="Campanhas e mensagens ativas">
              {activeMessageReport?.rows.length ? (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[900px] text-sm">
                    <thead className="bg-white/10 text-left"><tr><th className="px-3 py-2">Campanha</th><th className="px-3 py-2">Template</th><th className="px-3 py-2">Categoria</th><th className="px-3 py-2 text-right">Processadas</th><th className="px-3 py-2 text-right">Entregues</th><th className="px-3 py-2 text-right">Unidades contratuais</th></tr></thead>
                    <tbody>{activeMessageReport.rows.map((item) => (
                      <tr key={`${item.campaignName}:${item.template}`} className="border-t border-white/10"><td className="px-3 py-2">{item.campaignName}</td><td className="px-3 py-2">{item.template}</td><td className="px-3 py-2">{item.category ?? "Não classificada"}</td><td className="px-3 py-2 text-right">{item.processed}</td><td className="px-3 py-2 text-right">{item.delivered + item.read}</td><td className="px-3 py-2 text-right">{activeMessageReport.contractualAuthority.contractualEquivalence === "proven" ? item.billableDelivered : "Indisponível"}</td></tr>
                    ))}</tbody>
                    <ReportTableFooter cells={[
                      { value: `Total — ${activeMessageReport.summary.campaigns} campanhas`, colSpan: 3 },
                      { value: activeMessageReport.summary.processed, align: "right" },
                      { value: activeMessageReport.summary.delivered + activeMessageReport.summary.read, align: "right" },
                      { value: activeMessageReport.contractualAuthority.contractualEquivalence === "proven" ? activeMessageReport.summary.billableDelivered : "Indisponível", align: "right" },
                    ]} />
                  </table>
                </div>
              ) : <EmptyState>Nenhuma mensagem ativa disponível para a competência.</EmptyState>}
            </ReportSection>
          </>
        ) : null}

        {activeTab === "exports" ? (
          <div className="grid gap-4 lg:grid-cols-3">
            <section className="report-export-card rounded-xl border border-white/10 bg-white/5 p-4">
              <h2 className="text-sm font-semibold">CSV de conversas</h2>
              <p className="mt-1 text-xs leading-relaxed text-white/55">
                Exporta o recorte operacional de conversas com os filtros globais atuais.
              </p>
              <button
                type="button"
                onClick={() => invokeWithOutputContext(outputContext("Protocolos", report?.conversations?.length ?? 0, { totalLabel: "ciclos", subtotals: [{ label: "conversas", value: report?.totalConversations ?? 0 }] }), handleExport)}
                disabled={loading || !report || exporting}
                className="mt-4 w-full rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-sm text-white hover:bg-re7-sky/20 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {exporting ? "Exportando..." : "Exportar CSV de conversas"}
              </button>
            </section>
            <section className="report-export-card rounded-xl border border-white/10 bg-white/5 p-4">
              <h2 className="text-sm font-semibold">CSV de acessos/sessões</h2>
              <p className="mt-1 text-xs leading-relaxed text-white/55">
                Exporta auditoria de autenticação conforme filtros locais da aba Acessos/Sessões.
              </p>
              <button
                type="button"
                onClick={() => invokeWithOutputContext(outputContext("Acessos/Sessões", sessionReport?.total ?? 0, { totalLabel: "sessões", period: `${formatDateTime(sessionReport?.periodFrom)} a ${formatDateTime(sessionReport?.periodTo)}`, dataReference: `${formatDateTime(sessionReport?.periodFrom)} a ${formatDateTime(sessionReport?.periodTo)}`, independent: true, limitations: [SESSION_AUDIT_DISCLAIMER_COPY] }), handleExportSessions)}
                disabled={sessionsLoading || !sessionReport || exportingSessions}
                className="mt-4 w-full rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-sm text-white hover:bg-re7-sky/20 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {exportingSessions ? "Exportando..." : "Exportar CSV de sessões"}
              </button>
            </section>
            <section className="report-export-card rounded-xl border border-white/10 bg-white/5 p-4">
              <h2 className="text-sm font-semibold">CSV de atendimentos concluídos</h2>
              <p className="mt-1 text-xs leading-relaxed text-white/55">
                Exporta ciclos/protocolos encerrados por atendente ou por setor e atendente.
              </p>
              <div className="mt-4 grid gap-2">
                <button
                  type="button"
                  onClick={() => invokeWithOutputContext(outputContext("Atendimentos concluídos por atendente", completedServiceReport?.byAgent.length ?? 0, { totalLabel: "atendentes", subtotals: [{ label: "atendimentos concluídos", value: completedServiceReport?.totalCompleted ?? 0 }] }), () => void handleExportCompletedServices("by-agent"))}
                  disabled={completedServiceLoading || !completedServiceReport || Boolean(exportingCompletedServices)}
                  className="w-full rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-sm text-white hover:bg-re7-sky/20 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {exportingCompletedServices === "by-agent" ? "Exportando..." : "Exportar por atendente"}
                </button>
                <button
                  type="button"
                  onClick={() => invokeWithOutputContext(outputContext("Atendimentos concluídos por setor e atendente", completedServiceReport?.byDepartmentAgent.length ?? 0, { totalLabel: "combinações setor/atendente", subtotals: [{ label: "atendimentos concluídos", value: completedServiceReport?.totalCompleted ?? 0 }] }), () => void handleExportCompletedServices("department-agent"))}
                  disabled={completedServiceLoading || !completedServiceReport || Boolean(exportingCompletedServices)}
                  className="w-full rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-sm text-white hover:bg-re7-sky/20 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {exportingCompletedServices === "department-agent" ? "Exportando..." : "Exportar setor e atendente"}
                </button>
                <button
                  type="button"
                  onClick={() => invokeWithOutputContext(outputContext("Detalhamento dos atendimentos concluídos", completedServiceReport?.details.length ?? 0, { totalLabel: "atendimentos concluídos" }), () => void handleExportCompletedServices("detail"))}
                  disabled={completedServiceLoading || !completedServiceReport || Boolean(exportingCompletedServices)}
                  className="w-full rounded-md border border-re7-sky/30 bg-re7-sky/10 px-3 py-2 text-sm text-white hover:bg-re7-sky/20 disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {exportingCompletedServices === "detail" ? "Exportando..." : "Exportar detalhado por atendimento"}
                </button>
              </div>
            </section>
            <section className="report-export-card rounded-xl border border-white/10 bg-white/5 p-4">
              <h2 className="text-sm font-semibold">Impressão/PDF</h2>
              <p className="mt-1 text-xs leading-relaxed text-white/55">
                Abre um relatório gerencial com resumo, conversas, SLA de atendimento, atendentes e acessos/sessões para imprimir ou salvar em PDF.
              </p>
              <button
                type="button"
                onClick={() => void handleGeneratePdf("consolidated")}
                disabled={!report || loading || satisfactionLoading || sessionsLoading || completedServiceLoading || measurementLoading}
                className="mt-4 w-full rounded-md border border-emerald-300/30 bg-emerald-500/15 px-3 py-2 text-sm font-semibold text-white hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-60"
              >
                Imprimir / Salvar PDF
              </button>
            </section>
          </div>
        ) : null}
      </div>
      </div>
    </AppShell>
  );
}
