// Real Next reports page + Chrome/CDP. API data is synthetic and loopback-only.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';

const WebSocket = createRequire(import.meta.url)('next/dist/compiled/ws');
const local = process.argv[2] || 'http://127.0.0.1:3078';
assert(['127.0.0.1', 'localhost'].includes(new URL(local).hostname), 'loopback frontend required');
const chromeBinary = process.env.CHROME_BIN || '/usr/bin/google-chrome';
const evidenceDir = path.resolve(process.env.REPORTING_BROWSER_EVIDENCE_DIR || 'local-evidence/reporting-incremental-browser');
const downloadDir = path.join(evidenceDir, 'downloads');
fs.mkdirSync(downloadDir, { recursive: true });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const user = { id: 'fixture-admin', clientId: 'fixture-tenant', name: 'Gestora Fixture', email: 'reports@example.invalid', role: 'ADMIN', departmentIds: ['department-a'] };
const token = Buffer.from('{}').toString('base64url') + '.' + Buffer.from(JSON.stringify({ sub: user.id, sid: 'reporting-browser', clientId: user.clientId, exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url') + '.synthetic';
const session = { baseUrl: '/agent-api', token, user, profile: 'business', features: { reports: true, satisfaction: true } };
const generatedAt = '2026-12-05T11:00:00.000Z';
const fixtureConversations = Array.from({ length: 137 }, (_, index) => {
  const automationProfiles = index === 0
    ? ['VISUAL_FLOW']
    : index === 1
      ? ['AI_ORCHESTRATOR']
      : index === 2
        ? ['AI_ORCHESTRATOR', 'VISUAL_FLOW']
        : index === 3 || index === 4
          ? []
          : index % 2 === 0 ? ['AI_ORCHESTRATOR'] : ['VISUAL_FLOW'];
  const visualApplicable = automationProfiles.includes('VISUAL_FLOW');
  const initialChoiceEvidence = visualApplicable ? 'proven' : automationProfiles.includes('AI_ORCHESTRATOR') ? 'not_applicable' : 'unavailable';
  return {
    conversationId: `conversation-${index + 1}`,
    cycleId: `cycle-${index + 1}`,
    protocol: `CVT-FIXTURE${String(index + 1).padStart(4, '0')}`,
    contactPhone: index === 0 ? '5511999999999' : null,
    channel: 'whatsapp', channelName: 'WhatsApp', departmentId: 'department-a', departmentName: 'Atendimento',
    departmentAuthority: index === 0 ? 'conversation' : 'closure',
    assignedUserIds: index === 1 ? ['historical-admin', 'unavailable'] : [],
    assignedUsers: index === 1 ? [{ id: 'historical-admin', name: 'Administrador histórico' }, { id: 'unavailable', name: null }] : [],
    automationParticipation: index === 1 ? 'mixed' : 'insufficient',
    automationProfiles,
    automationProven: index <= 2,
    humanProven: index === 1 || index === 2 || index === 4,
    humanAssignmentCount: index === 1 ? 1 : 0, humanTransferCount: 0,
    status: index === 1 ? 'IN_PROGRESS' : 'CLOSED',
    startedAt: `2026-12-${String(1 + (index % 5)).padStart(2, '0')}T10:00:00.000Z`, closedAt: index === 1 ? null : '2026-12-05T10:05:00.000Z',
    initialChoiceEvidence,
    automationChoice: visualApplicable ? { optionIdentity: `choice-${index}`, optionLabel: index === 0 ? 'Solicitar atendimento' : index === 2 ? '=2+2' : `Opção operacional ${index + 1}`, selectedAt: generatedAt } : null,
    departmentChoice: index === 0 ? { optionLabel: 'Atendimento institucional', selectedAt: generatedAt, departmentId: 'department-a', queueId: null } : null,
  };
});
const conversationReport = {
  ok: true, range: '7d', periodFrom: '2026-11-28T00:00:00.000Z', periodTo: '2026-12-05T11:00:00.000Z',
  dedupe: false, channel: null, userId: null, departmentId: null, queueId: null, participant: null, initialChoiceId: null,
  generatedAt, dataAsOf: generatedAt, totalConversations: 137, totalCycles: 137, automatedConversations: 137,
  avgFirstResponseTimeSec: 45, avgResolutionTimeSec: 240, slaBreaches: 0,
  timingMetricConversationCount: 136,
  departmentCoverage: { scope: 'authorized_cycles', counted: 2, omitted: 135 },
  legacyClosureCoverage: { retained: 1, omittedWithoutAuthority: 2 },
  slaOperational: { currentStateAvailable: true, waitingFirstResponse: 0, inProgress: 1, waitingUser: 0, closed: 1, avgFirstResponseTimeSec: 45, avgResolutionTimeSec: 240 },
  automationClassification: { automationOnly: 0, mixed: 1, humanOnly: 0, insufficient: 136 },
  participationEvidence: { automationProven: 2, humanProven: 2, bothProven: 1, automationWithoutHumanEvidence: 1, humanWithoutAutomationEvidence: 1, neitherProven: 134 },
  initialChoiceFilterApplicable: true,
  initialChoiceDistribution: fixtureConversations.filter(item => item.initialChoiceEvidence === 'proven').map((item, index) => ({ optionIdentity: item.automationChoice.optionIdentity, optionLabel: item.automationChoice.optionLabel, optionIdentityAuthority: index === 0 ? 'explicit_stable_id' : 'legacy_definition', cycles: 1 })),
  humanAssignmentCount: 1, humanTransferCount: 0,
  agentMessageActivity: [{ userId: user.id, userName: user.name, outboundMessages: 3 }],
  assignedConversationsByAgent: [{ userId: user.id, conversations: 1, avgResponseTimeSec: 45 }],
  byAgent: [{ userId: user.id, conversations: 1, avgResponseTimeSec: 45 }],
  byDepartment: [{ departmentId: 'department-a', departmentName: 'Atendimento', conversations: 2, avgResponseTimeSec: 45 }],
  byChannel: [{ channel: 'whatsapp', channelName: 'WhatsApp', conversations: 2 }],
  conversations: fixtureConversations, notes: [],
};
const completedReport = { ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo, departmentId: null, assignedUserId: null, timezone: 'America/Fortaleza', availableSince: conversationReport.periodFrom, totalCompleted: 2, daily: [{ date: '2026-12-03', completedCount: 1 }, { date: '2026-12-04', completedCount: 1 }], byAgent: [{ id: user.id, name: user.name, completedCount: 2 }], byDepartment: [{ id: 'department-a', name: 'Atendimento', completedCount: 2 }], byDepartmentAgent: [{ departmentId: 'department-a', departmentName: 'Atendimento', assignedUserId: user.id, agentName: user.name, completedCount: 2 }], details: [{ id: 'completed-1', protocol: 'CVT-COMPLETED1', closedAt: '2026-12-04T10:00:00.000Z', agentName: user.name, departmentName: 'Atendimento', queueName: 'Principal', closeReason: null, closeSource: null, contactName: 'Contato protegido', contactPhone: null, contactUnavailableReason: 'anonymized' }], notes: [] };
const satisfactionRow = { surveyId: 'survey-1', sentAt: '2026-12-04T10:00:00.000Z', answeredAt: '2026-12-04T10:05:00.000Z', protocol: 'CVT-SAT1', departmentName: 'Atendimento', assignedUserName: user.name, score: 5, scoreLabel: 'Muito Satisfeito', comment: 'Atendimento objetivo' };
const satisfactionReport = {
  ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo,
  filters: { from: conversationReport.periodFrom, to: conversationReport.periodTo, departmentId: null, assignedUserId: null, channel: null },
  page: 1, limit: 25, total: 1, totalPages: 1, rows: [satisfactionRow],
  notes: [],
  summary: {
    sent: 3, responded: 3, pending: 0, expired: 0, responseRate: 1, averageScore: 3, distribution: { '5': 1, '4': 0, '3': 1, '2': 0, '1': 1 },
    byAgent: [
      { id: user.id, name: user.name, sent: 2, responded: 2, responseRate: 1, averageScore: 3, distribution: { '5': 1, '1': 1 } },
      { id: 'fixture-agent-2', name: 'Agente Dois', sent: 2, responded: 2, responseRate: 1, averageScore: 4, distribution: { '5': 1, '3': 1 } },
    ],
    byDepartment: [
      { id: 'department-a', name: 'Atendimento', sent: 2, responded: 2, responseRate: 1, averageScore: 3, distribution: { '5': 1, '1': 1 } },
      { id: 'department-b', name: 'Comercial', sent: 2, responded: 2, responseRate: 1, averageScore: 4, distribution: { '5': 1, '3': 1 } },
    ],
  },
};
const sessionItems = Array.from({ length: 137 }, (_, index) => ({ id: `session-${index + 1}`, userId: user.id, userName: user.name, role: 'ADMIN', loginAt: generatedAt, endedAt: null, endReason: null, endReasonLabel: 'Em aberto', status: 'OPEN', statusLabel: 'Aberta', durationObservedSec: 60 + index, lastSeenAt: generatedAt }));
const sessionReport = { ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo, userId: null, role: null, status: null, page: 1, limit: 25, total: 137, totalPages: 6, items: sessionItems.slice(0, 25), notes: [] };
const contractualSnapshot = 'a'.repeat(64);
const contractualAuthority = { quantityEvidence: 'contractual_read_model', contractualEquivalence: 'proven', competenceState: 'closed', availability: 'available', detailAvailability: 'available', snapshotSha256: contractualSnapshot, sessionRule: 'historical_fixed_anchor', receptionTimestamp: 'inbound_message_created_at' };
const receptiveReport = { ok: true, reportType: 'receptive_sessions_monthly', tenantKey: user.clientId, tenantName: 'Tenant Fixture', month: '2026-12', generatedAt, contractualAuthority, summary: { sessionCount: 2, evidenceCount: 2, channel: 'whatsapp', channelName: 'WhatsApp', windowHours: 24 }, rows: [{ sessionStartedAt: '2026-12-01T10:00:00.000Z', sessionEndsAt: '2026-12-02T10:00:00.000Z', channel: 'whatsapp', channelName: 'WhatsApp', maskedContact: '***0101' }, { sessionStartedAt: '2026-12-03T10:00:00.000Z', sessionEndsAt: '2026-12-04T10:00:00.000Z', channel: 'whatsapp', channelName: 'WhatsApp', maskedContact: '***0202' }], notes: [] };
const activeReport = { ok: true, reportType: 'active_message_billing', month: '2026-12', from: '2026-12-01T00:00:00.000Z', to: '2027-01-01T00:00:00.000Z', generatedAt, contractualAuthority, summary: { campaigns: 1, processed: 10, sent: 9, delivered: 7, read: 1, failed: 1, rejected: 0, blocked: 0, optOut: 0, billableDelivered: 8 }, rows: [{ campaignName: 'Campanha Fixture', template: 'utility_fixture', category: 'UTILITY', firstActivityAt: generatedAt, processed: 10, sent: 9, delivered: 7, read: 1, failed: 1, rejected: 0, blocked: 0, optOut: 0, billableDelivered: 8 }], notes: [] };
let mutateSessionReadback = false;
let sessionReadCount = 0;
let oversizedOutput = false;
let slowConversationRead = false;
let slowCompletedRead = false;
let completedSnapshotMismatch = false;
let slowMeasurementRead = false;
let mutateSatisfactionReadback = false;
let satisfactionReadCount = 0;
let mutateConversationReadback = false;
let conversationExactReadCount = 0;
let evolvedConversationSnapshot = false;
let evolvedSatisfactionSnapshot = false;
let visualAuthorityAvailable = true;
let measurementEquivalence = 'proven';
let measurementDetailAvailability = 'available';
let measurementReceptiveSessionCount = receptiveReport.summary.sessionCount;
let measurementReceptiveRows = receptiveReport.rows;
let measurementQuantityEvidence = 'contractual_read_model';
let syntheticRelativeNowMs = Date.parse('2026-12-05T11:00:00.000Z');
const resolveSyntheticConversationPeriod = searchParams => {
  const from = searchParams.get('from');
  const to = searchParams.get('to');
  if (from || to) return { range: 'custom', from, to };
  syntheticRelativeNowMs += 1000;
  const now = new Date(syntheticRelativeNowMs);
  const range = searchParams.get('range') || '7d';
  if (range === 'month') {
    const currentMonthStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1));
    const previousMonthStart = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1));
    return { range, from: previousMonthStart.toISOString(), to: new Date(currentMonthStart.getTime() - 1).toISOString() };
  }
  const days = range === '1d' ? 1 : range === '30d' ? 30 : 7;
  return { range, from: new Date(now.getTime() - days * 86_400_000).toISOString(), to: now.toISOString() };
};
const report = { scope: 'REAL_BROWSER_CHROME_CDP_SYNTHETIC_LOOPBACK_API', cases: [], requests: [], exceptions: [] };
const profile = fs.mkdtempSync('/tmp/re7-reporting-browser-');
const chromeLog = fs.openSync(path.join(evidenceDir, 'chrome.log'), 'w');
const chrome = spawn(chromeBinary, ['--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--disable-background-networking', '--disable-component-update', '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=9261', `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', chromeLog, chromeLog] });
let ws; let serial = 0; const pending = new Map(); let send;
async function until(fn, label, timeout = 45000) { const deadline = Date.now() + timeout; while (Date.now() < deadline) { try { if (await fn()) return; } catch (error) { if (!/context|document|Cannot read|Uncaught/.test(error.message)) throw error; } await sleep(60); } throw new Error(`timeout:${label}`); }
const pass = name => report.cases.push({ name, result: 'PASS', coverage: 'REAL_BROWSER_CHROME_CDP' });
try {
  let target;
  await until(async () => { try { target = (await fetch('http://127.0.0.1:9261/json').then(r => r.json())).find(item => item.type === 'page'); return Boolean(target); } catch { return false; } }, 'chrome');
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  send = (method, params = {}) => new Promise((resolve, reject) => { const id = ++serial; pending.set(id, { resolve, reject }); ws.send(JSON.stringify({ id, method, params })); });
  const intercept = async (method, params) => { try { return await send(method, params); } catch (error) { if (error.message === 'Invalid InterceptionId.') return undefined; throw error; } };
  const fulfill = (requestId, body, contentType = 'application/json') => intercept('Fetch.fulfillRequest', { requestId, responseCode: 200, responseHeaders: [{ name: 'Content-Type', value: contentType }], body: Buffer.from(contentType.includes('json') ? JSON.stringify(body) : String(body)).toString('base64') });
  ws.onmessage = async ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const waiter = pending.get(message.id);
      if (waiter) {
        pending.delete(message.id);
        if (message.error) waiter.reject(new Error(message.error.message));
        else waiter.resolve(message.result);
      }
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') report.exceptions.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
    if (message.method !== 'Fetch.requestPaused') return;
    const { requestId, request } = message.params; const url = new URL(request.url); const pathname = url.pathname;
    try {
      if (url.origin === local && !pathname.startsWith('/agent-api')) return await intercept('Fetch.continueRequest', { requestId });
      if (url.origin !== local) return await intercept('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' });
      const route = pathname.slice('/agent-api'.length); report.requests.push(`${request.method} ${route}${url.search}`);
      if (route === '/auth/me') return await fulfill(requestId, { ok: true, ...session });
      if (route === '/app/tenant') return await fulfill(requestId, { ok: true, tenant: { id: user.clientId, name: 'Tenant Fixture', profile: 'business', features: session.features } });
      if (route === '/app/users') return await fulfill(requestId, { ok: true, items: [user] });
      if (route === '/app/departments') return await fulfill(requestId, { ok: true, items: [{ id: 'department-a', name: 'Atendimento', isActive: true }] });
      if (route === '/app/privacy/retention') return await fulfill(requestId, { ok: true, retentionDays: 365 });
      if (route === '/app/reports/conversations') {
        if (slowConversationRead) await sleep(500);
        const period = resolveSyntheticConversationPeriod(url.searchParams);
        const exact = period.range === 'custom';
        if (exact) conversationExactReadCount += 1;
        const selectedUserId = url.searchParams.get('userId');
        const assignedTruncatedRows = [
          { ...fixtureConversations[1], assignedUserIds: [user.id] },
          { ...fixtureConversations[2], conversationId: fixtureConversations[1].conversationId, assignedUserIds: [user.id] },
        ];
        const evolvedRows = selectedUserId === user.id
          ? assignedTruncatedRows
          : evolvedConversationSnapshot
          ? [...fixtureConversations, { ...fixtureConversations[0], conversationId: 'conversation-138', cycleId: 'cycle-138', protocol: 'CVT-FRESH0138' }]
          : fixtureConversations;
        const changed = mutateConversationReadback && exact && conversationExactReadCount >= 2;
        const current = {
          ...conversationReport,
          range: period.range,
          periodFrom: period.from,
          periodTo: period.to,
          channel: url.searchParams.get('channel'),
          userId: url.searchParams.get('userId'),
          departmentId: url.searchParams.get('departmentId'),
          participant: url.searchParams.get('participant'),
          initialChoiceId: url.searchParams.get('initialChoiceId'),
          slaOperational: { ...conversationReport.slaOperational, currentStateAvailable: !url.searchParams.get('participant') },
          initialChoiceFilterApplicable: visualAuthorityAvailable,
          dataAsOf: new Date(syntheticRelativeNowMs += 1000).toISOString(),
          totalConversations: selectedUserId === user.id ? 2 : evolvedRows.length,
          totalCycles: selectedUserId === user.id ? 3 : evolvedRows.length,
          assignedConversationsByAgent: selectedUserId === user.id
            ? [{ userId: user.id, conversations: 2, avgResponseTimeSec: 45 }]
            : conversationReport.assignedConversationsByAgent,
          conversations: evolvedRows,
        };
        return await fulfill(requestId, oversizedOutput ? {
          ...current,
          totalConversations: 5001,
          totalCycles: 5001,
          conversations: Array.from({ length: 5001 }, (_, index) => ({ ...fixtureConversations[index % fixtureConversations.length], conversationId: `oversized-${index}`, cycleId: `oversized-cycle-${index}`, protocol: `CVT-OVERSIZED${index + 1}` })),
        } : changed ? { ...current, totalCycles: current.totalCycles + 1 } : current);
      }
      if (route === '/app/reports/completed-services') {
        if (slowCompletedRead) await sleep(500);
        const current = {
          ...completedReport,
          periodFrom: url.searchParams.get('from') || completedReport.periodFrom,
          periodTo: url.searchParams.get('to') || completedReport.periodTo,
          departmentId: url.searchParams.get('departmentId'),
          assignedUserId: url.searchParams.get('assignedUserId'),
        };
        return await fulfill(requestId, completedSnapshotMismatch ? { ...current, periodFrom: '2026-10-01T00:00:00.000Z' } : current);
      }
      if (route === '/app/reports/satisfaction') {
        satisfactionReadCount += 1;
        const changed = mutateSatisfactionReadback && satisfactionReadCount >= 2;
        const evolvedRows = evolvedSatisfactionSnapshot
          ? [satisfactionRow, { ...satisfactionRow, surveyId: 'survey-2', protocol: 'CVT-SAT2', comment: 'Fotografia nova coerente' }]
          : [satisfactionRow];
        const current = {
          ...satisfactionReport,
          filters: {
            from: url.searchParams.get('from'),
            to: url.searchParams.get('to'),
            departmentId: url.searchParams.get('departmentId'),
            assignedUserId: url.searchParams.get('assignedUserId'),
            channel: url.searchParams.get('channel'),
          },
          total: evolvedRows.length,
          rows: evolvedRows,
          summary: evolvedSatisfactionSnapshot
            ? { ...satisfactionReport.summary, sent: 2, responded: 2, pending: 0, expired: 0, distribution: { '5': 2 } }
            : satisfactionReport.summary,
        };
        return await fulfill(requestId, changed
          ? { ...current, summary: { ...current.summary, responded: 2 }, rows: [{ ...satisfactionRow, comment: 'Fotografia posterior incompatível' }] }
          : current);
      }
      if (route === '/app/reports/sessions') {
        sessionReadCount += 1;
        const page = Number(url.searchParams.get('page') || '1');
        const limit = Number(url.searchParams.get('limit') || '25');
        const items = sessionItems.slice((page - 1) * limit, page * limit);
        const changed = mutateSessionReadback && sessionReadCount >= 2;
        return await fulfill(requestId, { ...sessionReport, page, limit, totalPages: Math.max(1, Math.ceil(sessionItems.length / limit)), items: changed && page === 1 ? items.map((item, index) => index === 0 ? { ...item, status: 'CLOSED', statusLabel: 'Encerrada' } : item) : items });
      }
      if (route === '/app/usage/receptive-sessions/report') { const month = url.searchParams.get('month') || receptiveReport.month; if (slowMeasurementRead) await sleep(month === '2026-11' ? 500 : 80); return await fulfill(requestId, { ...receptiveReport, month, summary: { ...receptiveReport.summary, sessionCount: measurementReceptiveSessionCount, evidenceCount: measurementReceptiveRows.length }, rows: measurementReceptiveRows, contractualAuthority: { ...contractualAuthority, quantityEvidence: measurementQuantityEvidence, contractualEquivalence: measurementEquivalence, availability: measurementEquivalence === 'proven' ? 'available' : measurementEquivalence === 'insufficient' ? 'evidence_insufficient' : 'not_proven', detailAvailability: measurementDetailAvailability } }); }
      if (route === '/app/usage/active-messages/report') { const month = url.searchParams.get('month') || activeReport.month; if (slowMeasurementRead) await sleep(month === '2026-11' ? 500 : 80); const [year, monthNumber] = month.split('-').map(Number); const authorityHour = measurementQuantityEvidence === 'technical_ledger' ? 0 : 3; const from = new Date(Date.UTC(year, monthNumber - 1, 1, authorityHour)).toISOString(); const to = new Date(Date.UTC(year, monthNumber, 1, authorityHour)).toISOString(); return await fulfill(requestId, { ...activeReport, month, from, to, contractualAuthority: { ...contractualAuthority, quantityEvidence: measurementQuantityEvidence, contractualEquivalence: measurementEquivalence, availability: measurementEquivalence === 'proven' ? 'available' : measurementEquivalence === 'insufficient' ? 'evidence_insufficient' : 'not_proven' } }); }
      if (route === '/app/usage/receptive-sessions/report.csv') return await fulfill(requestId, 'inicio,fim,canal,contato\n2026-12-01,2026-12-02,WhatsApp,***0101\n2026-12-03,2026-12-04,WhatsApp,***0202', 'text/csv');
      if (route === '/app/usage/active-messages/report.csv') return await fulfill(requestId, 'campanha,template,processadas,entregues,valor\nCampanha Fixture,utility_fixture,10,8,Nao configurado', 'text/csv');
      if (route === '/app/reports/conversations/export') return await fulfill(requestId, [
        'conversationId,cycleId,protocol,contactPhone,channel,departmentId,departmentName,queueId,assignedUserId,status,automated,automationParticipation,humanAssignmentCount,humanTransferCount,timingAuthority,firstResponseTimeSec,resolutionTimeSec,createdAt,closedAt,automationFirstChoice,automationFirstChoiceIdentity,automationFirstChoiceIdentityAuthority,automationChoiceAt,initialChoiceEvidence,departmentChoice',
        'conversation-1,cycle-1,CVT-FIXTURE0001,5511999999999,WhatsApp,department-a,Atendimento,,,CLOSED,true,mixed,1,1,single_cycle_conversation_metric,45,240,2026-12-01T10:00:00.000Z,2026-12-05T10:05:00.000Z,Solicitar atendimento,choice-operational,explicit_stable_id,2026-12-05T11:00:00.000Z,proven,Atendimento institucional',
      ].join('\n'), 'text/csv');
      if (route === '/app/reports/satisfaction/export') return await fulfill(requestId, evolvedSatisfactionSnapshot
        ? 'protocolo,nota,comentario\nCVT-SAT1,5,"Comentário, com ""aspas""\ne quebra de linha"\nCVT-SAT2,5,Fotografia nova coerente'
        : 'protocolo,nota,comentario\nCVT-SAT1,5,"Comentário, com ""aspas""\ne quebra de linha"', 'text/csv');
      if (route === '/app/reports/sessions/export') return await fulfill(requestId, `sessao,usuario,situacao\n${sessionItems.map(item => `${item.id},${item.userName},${item.status}`).join('\n')}`, 'text/csv');
      return await fulfill(requestId, { ok: true, items: [] });
    } catch (error) { report.exceptions.push(`intercept:${pathname}:${error.message}`); await intercept('Fetch.failRequest', { requestId, errorReason: 'Failed' }); }
  };
  await send('Runtime.enable'); await send('Page.enable'); await send('Network.setBypassServiceWorker', { bypass: true }); await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: downloadDir });
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `sessionStorage.setItem('wa_app_session_session_v1',${JSON.stringify(JSON.stringify(session))});` });
  const evaluate = async expression => { const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }); if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text); return result.result.value; };
  const openPrintAndRead = async (expression, label, artifactName = null) => {
    const before = new Set((await fetch('http://127.0.0.1:9261/json').then(r => r.json())).map(item => item.id));
    await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true, userGesture: true });
    let printTarget;
    await until(async () => {
      const targets = await fetch('http://127.0.0.1:9261/json').then(r => r.json());
      printTarget = targets.find(item => item.type === 'page' && !before.has(item.id));
      return Boolean(printTarget);
    }, label);
    const printWs = new WebSocket(printTarget.webSocketDebuggerUrl);
    await new Promise((resolve, reject) => { printWs.onopen = resolve; printWs.onerror = reject; });
    let printSerial = 0; const printPending = new Map();
    printWs.onmessage = ({ data }) => {
      const message = JSON.parse(data); const waiter = printPending.get(message.id);
      if (!waiter) return;
      printPending.delete(message.id);
      if (message.error) waiter.reject(new Error(message.error.message)); else waiter.resolve(message.result);
    };
    const printSend = (method, params = {}) => new Promise((resolve, reject) => { const id = ++printSerial; printPending.set(id, { resolve, reject }); printWs.send(JSON.stringify({ id, method, params })); });
    await printSend('Page.enable'); await printSend('Runtime.enable');
    await until(async () => (await printSend('Runtime.evaluate', { expression: 'document.readyState', returnByValue: true })).result.value === 'complete', `${label} ready`);
    await until(async () => !(await printSend('Runtime.evaluate', { expression: 'document.body.innerText.includes("Preparando relatório completo")', returnByValue: true })).result.value, `${label} content`);
    const textResult = await printSend('Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true });
    const layoutResult = await printSend('Page.getLayoutMetrics');
    if (artifactName) {
      const pdf = await printSend('Page.printToPDF', { printBackground: true, preferCSSPageSize: true });
      fs.writeFileSync(path.join(evidenceDir, artifactName), Buffer.from(pdf.data, 'base64'));
    }
    await printSend('Page.close'); printWs.close();
    return { text: textResult.result.value, height: layoutResult.cssContentSize.height };
  };
  const assertSingleActiveOutputPair = async label => {
    const controls = await evaluate(`(()=>{const actions=document.querySelector('[data-report-output-actions="active-tab"]');const all=[...document.querySelectorAll('button')];return {actions:Boolean(actions),csv:all.filter(x=>x.textContent.trim()==='Exportar CSV').length,print:all.filter(x=>x.textContent.trim()==='Imprimir / Salvar PDF').length,activeButtons:actions?[...actions.querySelectorAll('button')].map(x=>x.textContent.trim()):[]}})()`);
    assert.deepEqual(controls, { actions: true, csv: 1, print: 1, activeButtons: ['Exportar CSV', 'Imprimir / Salvar PDF'] }, label);
  };
  await send('Page.navigate', { url: `${local}/app/reports` });
  await until(() => evaluate(`document.body?.innerText.includes('Atendimentos concluídos por dia')`), 'reports page');
  assert.equal(await evaluate(`document.body.innerText.includes('Referência do relatório')`), true); pass('snapshot timestamp and non-live semantics render');
  assert.equal(await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));return [...label.querySelectorAll('option')].some(x=>x.textContent==='Automação')})()`), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Escolha inicial: Todas')`), true); pass('automation attendee and initial choice filters render');
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Automação'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Ciclos e participação')`), 'automation tab');
  assert.equal(await evaluate(`document.body.innerText.includes('Escolhas iniciais comprovadas')`), false);
  await until(() => evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Ciclos e participação'));return section?.querySelectorAll('tbody tr').length===137})()`), 'automation rows');
  assert.equal(await evaluate(`['Automação e humano comprovados','Automação comprovada; exclusividade indeterminada','Humano comprovado; exclusividade indeterminada','Evidência insuficiente'].every(x=>document.body.innerText.includes(x))`), true); pass('four conservative participation states render from explicit authorities');
  assert.equal(await evaluate(`['IA conversacional','Fluxo visual','IA conversacional e fluxo visual','Perfil indisponível','Não aplicável','Indisponível'].every(x=>document.body.innerText.includes(x))`), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Autoridade de perfil insuficiente')`), false);
  assert.equal(await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Ciclos e participação'));return section.querySelectorAll('tbody tr').length})()`), 137);
  pass('AI-only, visual, combined and historical cycles render distinct profile and initial-choice authorities without supercounting');
  await assertSingleActiveOutputPair('automation exposes one CSV/print pair');
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'automacao-completa.csv')), 'automation complete csv');
  const automationCsv = fs.readFileSync(path.join(downloadDir, 'automacao-completa.csv'), 'utf8');
  assert.match(automationCsv, /Perfil de automação/); assert.match(automationCsv, /IA conversacional/); assert.match(automationCsv, /Fluxo visual/); assert.match(automationCsv, /IA conversacional e fluxo visual/); assert.match(automationCsv, /Perfil indisponível/); assert.match(automationCsv, /Não aplicável/); assert.match(automationCsv, /Indisponível/); assert.match(automationCsv, /Escolha de departamento/); assert.match(automationCsv, /Atendimento institucional/); assert.match(automationCsv, /Total — linhas gerenciais/); assert.match(automationCsv, /"'=2\+2"/); assert.doesNotMatch(automationCsv, /Campanha Fixture/); assert.doesNotMatch(automationCsv, /Escolha inicial,histórica/i); assert.doesNotMatch(automationCsv, /Autoridade de perfil insuficiente/);
  const automationPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'automation print');
  assert.match(automationPrint.text, /Perfil/i); assert.match(automationPrint.text, /IA conversacional/i); assert.match(automationPrint.text, /Fluxo visual/i); assert.match(automationPrint.text, /IA conversacional e fluxo visual/i); assert.match(automationPrint.text, /Perfil indisponível/i); assert.match(automationPrint.text, /Não aplicável/i); assert.match(automationPrint.text, /Indisponível/i); assert.match(automationPrint.text, /Participação comprovada/i); assert.doesNotMatch(automationPrint.text, /Escolhas iniciais comprovadas/i); assert.doesNotMatch(automationPrint.text, /Autoridade de perfil insuficiente/i); assert(automationPrint.height > 1122, 'automation print must span physical pages');
  pass('automation single CSV and print preserve choices, participation, formula protection and complete pagination-independent content');

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Visão geral')).click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Atendimentos concluídos por dia')`), 'overview tab');
  await assertSingleActiveOutputPair('overview exposes one CSV/print pair');
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'visao-geral.csv')), 'overview csv');
  const overviewCsv = fs.readFileSync(path.join(downloadDir, 'visao-geral.csv'), 'utf8');
  assert.match(overviewCsv, /Concluídos por dia/); assert.match(overviewCsv, /2026-12-03/); assert.match(overviewCsv, /Subtotal — dias com conclusão/); assert.doesNotMatch(overviewCsv, /Campanha Fixture/);
  const overviewPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'overview print');
  assert.match(overviewPrint.text, /Atendimentos concluídos por dia/i); assert.match(overviewPrint.text, /03\/12\/2026/); assert.doesNotMatch(overviewPrint.text, /Campanhas e mensagens ativas/i);
  pass('overview complete CSV and print include the daily completion series without unrelated sections');

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Conversas')).click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Protocolos')`), 'conversations tab');
  await assertSingleActiveOutputPair('conversations exposes one CSV/print pair');
  const conversationOperationRequestStart = report.requests.length;
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'conversas-completo.csv')), 'conversations csv');
  const conversationsCsv = fs.readFileSync(path.join(downloadDir, 'conversas-completo.csv'), 'utf8');
  assert.match(conversationsCsv, /Total — ciclos/); assert.match(conversationsCsv, /Subtotal — conversas/); assert.match(conversationsCsv, /Estado na consulta/); assert.match(conversationsCsv, /Canal/); assert.match(conversationsCsv, /Concluídos por setor/);
  assert.match(conversationsCsv, /Cobertura por setor: 2 de 137 conversas/);
  assert.match(conversationsCsv, /Subtotal agrupado por setor","2"/);
  assert.match(conversationsCsv, /Ciclos legados preservados na seleção de escopo da conversa: 1/);
  assert.equal(await evaluate(`document.body.innerText.includes('Cobertura por setor: 2 de 137 conversas') && document.body.innerText.includes('Cadastro da conversa')`), true);
  assert.match(conversationsCsv, /automationFirstChoiceIdentityAuthority/); assert.match(conversationsCsv, /initialChoiceEvidence/); assert.match(conversationsCsv, /automationParticipation/);
  assert.match(conversationsCsv, /Solicitar atendimento/); assert.match(conversationsCsv, /Atendimento institucional/); assert.match(conversationsCsv, /explicit_stable_id/); assert.match(conversationsCsv, /5511999999999/); assert.match(conversationsCsv, /CVT-FIXTURE0001/); assert.doesNotMatch(conversationsCsv, /Campanha Fixture/);
  const conversationOperationRequests = report.requests.slice(conversationOperationRequestStart).filter(item => item.startsWith('GET /app/reports/conversations'));
  assert.equal(conversationOperationRequests.length, 3);
  const frozenPeriods = conversationOperationRequests.map(item => {
    const requestUrl = new URL(item.slice(4), 'http://fixture.invalid');
    return { from: requestUrl.searchParams.get('from'), to: requestUrl.searchParams.get('to'), range: requestUrl.searchParams.get('range') };
  });
  assert(frozenPeriods.every(item => item.from && item.to && item.range === 'custom'), JSON.stringify(frozenPeriods));
  assert.equal(new Set(frozenPeriods.map(item => `${item.from}|${item.to}`)).size, 1);
  assert.match(conversationsCsv, /Readbacks consistentes/);
  const conversationsPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'conversations print');
  assert.match(conversationsPrint.text, /CVT-FIXTURE0001/); assert.match(conversationsPrint.text, /Atendimento institucional/); assert.match(conversationsPrint.text, /Atendimentos concluídos por setor/i); assert.match(conversationsPrint.text, /Autoridade independente de atendimentos concluídos/i); assert.doesNotMatch(conversationsPrint.text, /Campanhas e mensagens ativas/i);
  pass('conversation relative export freezes one exact period while the backend clock evolves and preserves the original CSV authority');

  fs.rmSync(path.join(downloadDir, 'conversas-completo.csv'), { force: true });
  mutateConversationReadback = true;
  conversationExactReadCount = 0;
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => conversationExactReadCount >= 2, 'conversation changed-content readback');
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelector('button')?.disabled===false`), 'conversation changed-content terminal');
  assert.equal(fs.existsSync(path.join(downloadDir, 'conversas-completo.csv')), false);
  mutateConversationReadback = false;
  pass('conversation export rejects a real content change inside the frozen period');

  evolvedConversationSnapshot = true;
  conversationExactReadCount = 0;
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'conversas-completo.csv')), 'conversation evolved coherent csv');
  const evolvedConversationsCsv = fs.readFileSync(path.join(downloadDir, 'conversas-completo.csv'), 'utf8');
  assert.match(evolvedConversationsCsv, /"Total — ciclos\/protocolos","138"/);
  assert.match(evolvedConversationsCsv, /"Subtotal — conversas","138"/);
  evolvedConversationSnapshot = false;
  pass('conversation CSV derives totals and temporal reference from coherent export snapshots instead of the stale screen');

  slowCompletedRead = true;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'__automation__');select.dispatchEvent(new Event('change',{bubbles:true}));return select.value})()`);
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===2`), 'conversations completed authority loading guard');
  slowCompletedRead = false;
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===0`), 'conversations completed authority reload');
  completedSnapshotMismatch = true;
  const completedRequestsBeforeMismatch = report.requests.filter(item => item.startsWith('GET /app/reports/completed-services?')).length;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'');select.dispatchEvent(new Event('change',{bubbles:true}));return select.value})()`);
  await until(() => report.requests.filter(item => item.startsWith('GET /app/reports/completed-services?')).length > completedRequestsBeforeMismatch, 'conversations completed authority mismatch request');
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===2`), 'conversations completed authority mismatch');
  assert.equal(await evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length`), 2);
  completedSnapshotMismatch = false;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'fixture-admin');select.dispatchEvent(new Event('change',{bubbles:true}));return select.value})()`);
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===0`), 'conversations completed authority recovered');
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'');select.dispatchEvent(new Event('change',{bubbles:true}));return select.value})()`);
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===0`), 'conversations filters restored');
  pass('conversations output fails closed while completed-service authority is loading or mismatched');

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('SLA de atendimento')).click();return true})()`);
  await until(() => evaluate(`document.querySelector('[role="tab"][aria-selected="true"]')?.innerText.includes('SLA de atendimento') && document.body?.innerText.includes('SLA por responsável')`), 'sla tab');
  await assertSingleActiveOutputPair('SLA exposes one CSV/print pair');
  const observedCards = await evaluate(`[...document.querySelectorAll('.report-kpi-card')].slice(0,4).map(x=>x.querySelectorAll('p')[1].textContent.trim())`);
  assert.deepEqual(observedCards, ['0', '1', '0', '1']);
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'__automation__');select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`[...document.querySelectorAll('.report-kpi-card')].slice(0,4).every(x=>x.querySelectorAll('p')[1].textContent.trim()==='Não aplicável')`), 'SLA current metrics not applicable under automation');
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'sla.csv')), 'sla csv');
  const slaCsv = fs.readFileSync(path.join(downloadDir, 'sla.csv'), 'utf8'); assert.match(slaCsv, /Total — indicadores/); assert.match(slaCsv, /Pontos fora do SLA/); assert.match(slaCsv, /Não aplicável/); assert.match(slaCsv, /Critério temporal/); assert.doesNotMatch(slaCsv, /CVT-FIXTURE0001/);
  const slaPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'sla print');
  assert.match(slaPrint.text, /Pontos fora do SLA/i); assert.match(slaPrint.text, /Não aplicável/); assert.match(slaPrint.text, /Cobertura de tempos e SLA: 136 de 137 conversas/); assert.doesNotMatch(slaPrint.text, /CVT-FIXTURE0001/);
  pass('SLA separates observed zero and an inapplicable current state on screen, CSV and print');
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set.call(select,'');select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Atendentes')).click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Conversas atribuídas — detalhamento')`), 'agents tab');
  await assertSingleActiveOutputPair('agents exposes one CSV/print pair');
  assert.ok(await evaluate(`document.body.innerText.includes('Administrador histórico, Nome indisponível neste relatório')`));
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'atendentes.csv')), 'agents csv');
  const agentsCsv = fs.readFileSync(path.join(downloadDir, 'atendentes.csv'), 'utf8');
  assert.match(agentsCsv, /Administrador histórico, Nome indisponível neste relatório/);
  assert.doesNotMatch(agentsCsv, /Usuário removido/);
  assert.match(agentsCsv, /Concluídos por setor\/atendente/); assert.match(agentsCsv, /Atendimento concluído — detalhe/); assert.match(agentsCsv, /Responsável \/ atendentes/); assert.match(agentsCsv, /Contato comprovado/); assert.match(agentsCsv, /CVT-COMPLETED1/); assert.doesNotMatch(agentsCsv, /Campanha Fixture/);
  const agentsPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'agents print');
  assert.match(agentsPrint.text, /Administrador histórico, Nome indisponível neste relatório/);
  assert.doesNotMatch(agentsPrint.text, /Usuário removido/);
  assert.match(agentsPrint.text, /Conversas atribuídas — detalhamento/i); assert.match(agentsPrint.text, /Atendimentos concluídos por setor e atendente/i); assert.match(agentsPrint.text, /CVT-COMPLETED1/); assert.doesNotMatch(agentsPrint.text, /Sessões receptivas/i);
  pass('agents complete CSV and print include distributions and individual detail without unrelated authorities');
  fs.rmSync(path.join(downloadDir, 'atendentes.csv'), { force: true });
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');select.value='fixture-admin';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Conversas únicas atribuídas — autoridade integral') && document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===0`), 'assigned truncated authority');
  const assignedScreen = await evaluate(`(()=>{const sections=[...document.querySelectorAll('section')];const aggregate=sections.find(x=>x.querySelector('h2')?.textContent==='Conversas atribuídas por atendente');const detail=sections.find(x=>x.querySelector('h2')?.textContent==='Conversas atribuídas — detalhamento');return {footer:aggregate?.querySelector('tfoot')?.innerText,detailRows:detail?.querySelectorAll('tbody tr').length}})()`);
  assert.match(assignedScreen.footer, /autoridade integral/i); assert.match(assignedScreen.footer, /2/); assert.equal(assignedScreen.detailRows, 2);
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'atendentes.csv')), 'assigned truncated csv');
  const assignedCsv = fs.readFileSync(path.join(downloadDir, 'atendentes.csv'), 'utf8');
  assert.match(assignedCsv, /Subtotal — conversas únicas atribuídas — autoridade integral","2"/i); assert.match(assignedCsv, /Subtotal — ciclos\/protocolos atribuídos detalhados","2"/i);
  const assignedPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'assigned truncated print');
  assert.match(assignedPrint.text, /Conversas únicas atribuídas — autoridade integral\s+2/i); assert.match(assignedPrint.text, /Total de ciclos\/protocolos detalhados\s+2/i);
  pass('assigned totals use the integral selected-agent authority when multiple-cycle detail is truncated');
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');select.value='';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===0`), 'assigned filters restored');

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Medição')).click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Campanha Fixture')`), 'measurement tab');
  assert.equal(await evaluate(`document.querySelectorAll('input[type="month"]').length`), 1);
  assert.equal(await evaluate(`document.body.innerText.includes('Mês de competência') || document.body.innerText.includes('Nenhuma política de billing foi alterada') || document.body.innerText.includes('Mantém separadas conversas operacionais')`), false);
  assert.equal(await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Sessões receptivas')&&x.querySelector('table'));return section?.querySelectorAll('tbody tr').length})()`), 2);
  assert.equal(await evaluate(`document.querySelectorAll('tfoot').length > 0`), true);
  await until(() => evaluate(`/SESSÕES RECEPTIVAS FATURÁVEIS/i.test(document.body.innerText) && /MENSAGENS UTILITY FATURÁVEIS/i.test(document.body.innerText)`), 'proven contractual totals');
  await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }).then(({ data }) => fs.writeFileSync(path.join(evidenceDir, 'measurement-detail-and-totals.png'), Buffer.from(data, 'base64')));
  await assertSingleActiveOutputPair('measurement exposes one CSV/print pair');
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'medicao-completa.csv')), 'measurement complete csv');
  const measurementCsv = fs.readFileSync(path.join(downloadDir, 'medicao-completa.csv'), 'utf8');
  assert.match(measurementCsv, /Indicador consolidado/); assert.match(measurementCsv, /Autoridade contratual comprovada/); assert.match(measurementCsv, /Campanha Fixture/); assert.match(measurementCsv, /Subtotal — sessões receptivas/); assert.match(measurementCsv, /Total contratual — sessões receptivas/); assert.match(measurementCsv, /Total de registros detalhados — sessões receptivas/); assert.match(measurementCsv, /Total — campanhas e mensagens ativas/);
  assert.doesNotMatch(measurementCsv, /not_configured|913\.57|456\.785|Indisponível por sessão|unitPrice|currency|priceAuthority/);
  assert.match(measurementCsv, /\*\*\*0101/);
  const measurementPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'measurement print');
  assert.match(measurementPrint.text, /Sessões receptivas/i); assert.match(measurementPrint.text, /\*\*\*0101/); assert.match(measurementPrint.text, /Campanha Fixture/); assert.match(measurementPrint.text, /Total de registros/i); assert.doesNotMatch(measurementPrint.text, /913\.57|456\.785|not_configured/);
  measurementDetailAvailability = 'historical_detail_unavailable';
  measurementReceptiveSessionCount = 15;
  measurementReceptiveRows = [];
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-09');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Detalhamento individual histórico indisponível') && document.body.innerText.includes('15')`), 'historical measurement presentation');
  await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }).then(({ data }) => fs.writeFileSync(path.join(evidenceDir, 'measurement-2026-09-historical-detail.png'), Buffer.from(data, 'base64')));
  fs.rmSync(path.join(downloadDir, 'medicao-completa.csv'), { force: true });
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'medicao-completa.csv')), 'historical measurement csv');
  const historicalMeasurementCsv = fs.readFileSync(path.join(downloadDir, 'medicao-completa.csv'), 'utf8');
  assert.match(historicalMeasurementCsv, /Total contratual — sessões receptivas[^\n]*15/); assert.match(historicalMeasurementCsv, /Total de registros detalhados — sessões receptivas[^\n]*0/); assert.match(historicalMeasurementCsv, /Detalhamento individual histórico indisponível/); assert.doesNotMatch(historicalMeasurementCsv, /913\.57|456\.785|not_configured|META_CLOUD|WHATSAPP_WEB/);
  const historicalMeasurementPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'historical measurement print', 'measurement-2026-09-historical-detail.pdf');
  assert.match(historicalMeasurementPrint.text, /15/); assert.match(historicalMeasurementPrint.text, /Detalhamento individual histórico indisponível/); assert.doesNotMatch(historicalMeasurementPrint.text, /Nenhuma evidência receptiva para a competência|913\.57|456\.785|META_CLOUD|WHATSAPP_WEB/);
  measurementReceptiveSessionCount = 208;
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-10');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Detalhamento individual histórico indisponível') && document.body.innerText.includes('208')`), 'second historical measurement presentation');
  await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }).then(({ data }) => fs.writeFileSync(path.join(evidenceDir, 'measurement-2026-10-historical-detail.png'), Buffer.from(data, 'base64')));
  pass('historical receptive closure preserves the proven total and explains unavailable individual detail across screen, CSV and print');
  slowMeasurementRead = true;
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-11');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await sleep(120);
  const measurementGuardState = await evaluate(`(()=>{const actions=document.querySelector('[data-report-output-actions="active-tab"]');const internal=[...document.querySelectorAll('.report-section')].filter(section=>!section.contains(actions)).flatMap(section=>[...section.querySelectorAll('button')].filter(button=>['Exportar CSV','Imprimir / Salvar PDF'].includes(button.textContent.trim())));return {buttons:[...actions.querySelectorAll('button')].map(button=>({text:button.textContent.trim(),disabled:button.disabled})),internal:internal.length}})()`);
  assert.equal(measurementGuardState.internal, 0); assert.equal(measurementGuardState.buttons.length, 2); assert(measurementGuardState.buttons.every(button => button.disabled), JSON.stringify(measurementGuardState));
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-10');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`!document.body.innerText.includes('Carregando autoridades de medição') && /Competência outubro de 2026/i.test(document.body.innerText)`), 'latest competence wins');
  await sleep(550);
  assert.equal(await evaluate(`document.querySelector('input[type="month"]')?.value`), '2026-10');
  assert.equal(await evaluate(`new URL(location.href).searchParams.get('competence')`), '2026-10');
  assert.equal(await evaluate(`/Competência novembro de 2026/i.test(document.body.innerText)`), false);
  slowMeasurementRead = false;
  pass('rapid competence changes ignore out-of-order responses and retain one visible URL-bound authority');
  measurementEquivalence = 'insufficient';
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-09');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`/EVIDÊNCIA INSUFICIENTE/i.test(document.body.innerText) && /Indisponível/i.test(document.body.innerText)`), 'measurement insufficient');
  assert.equal(await evaluate(`/SESSÕES RECEPTIVAS FATURÁVEIS|MENSAGENS UTILITY FATURÁVEIS/i.test(document.body.innerText)`), false);
  assert.equal(await evaluate(`document.body.innerText.includes('Detalhamento individual histórico indisponível')`), false);
  measurementEquivalence = 'not_proven';
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-10');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`/Resultado contratual indisponível/i.test(document.body.innerText) && /Indisponível/i.test(document.body.innerText)`), 'measurement not proven');
  assert.equal(await evaluate(`document.body.innerText.includes('Detalhamento individual histórico indisponível')`), false);
  assert.equal(await evaluate(`/SESSÕES RECEPTIVAS FATURÁVEIS|MENSAGENS UTILITY FATURÁVEIS/i.test(document.body.innerText)`), false);
  measurementQuantityEvidence = 'technical_ledger'; measurementReceptiveSessionCount = 99;
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-08');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => report.requests.some(item => decodeURIComponent(item).includes('from=2026-08-01T00:00:00.000Z') && decodeURIComponent(item).includes('to=2026-08-31T23:59:59.999Z')), 'legacy UTC measurement operational projection');
  assert.equal(await evaluate(`document.body.innerText.includes('99')`), false);
  assert.equal(await evaluate(`/Resultado contratual indisponível/i.test(document.body.innerText) && /Indisponível/i.test(document.body.innerText)`), true);
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-11');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => report.requests.some(item => decodeURIComponent(item).includes('from=2026-11-01T00:00:00.000Z') && decodeURIComponent(item).includes('to=2026-11-30T23:59:59.999Z')), 'legacy monthly authority prepared for consolidated output');
  measurementEquivalence = 'proven'; measurementDetailAvailability = 'historical_detail_unavailable'; measurementReceptiveSessionCount = 15;
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-10');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`/Competência outubro de 2026/i.test(document.body.innerText) && /SESSÕES RECEPTIVAS FATURÁVEIS/i.test(document.body.innerText)`), 'proven authority reload boundary');
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-11');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`/Competência novembro de 2026/i.test(document.body.innerText) && /SESSÕES RECEPTIVAS FATURÁVEIS/i.test(document.body.innerText)`), 'proven legacy monthly authority displayed');
  await evaluate(`(()=>{const input=document.querySelector('input[type="month"]');const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(input,'2026-10');input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`/Competência outubro de 2026/i.test(document.body.innerText)`), 'last visited measurement competence is October');
  pass('legacy UTC authority remains tenant-neutral and unproven technical quantities are not presented as billable');
  pass('measurement single complete output preserves both authorities and stays disabled during reload');

  await evaluate(`(()=>{[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Satisfação')).click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Atendimento objetivo')`), 'satisfaction tab');
  const satisfactionScreenParity = await evaluate(`(()=>{const sections=[...document.querySelectorAll('section')];const read=title=>{const section=sections.find(x=>x.querySelector('h2')?.textContent===title);const table=section?.querySelector('table');return {headers:[...table.querySelectorAll('thead th')].map(x=>x.textContent.trim()),rows:[...table.querySelectorAll('tbody tr')].map(row=>[...row.children].map(x=>x.textContent.trim())),footer:[...table.querySelectorAll('tfoot td')].map(x=>x.textContent.trim())}};return {agent:read('Satisfação por atendente'),department:read('Satisfação por setor')}})()`);
  const scoreHeaders = ['5 Muito Satisfeito','4 Satisfeito','3 Neutro','2 Insatisfeito','1 Muito Insatisfeito'];
  assert.deepEqual(satisfactionScreenParity.agent.headers.slice(-5), scoreHeaders);
  assert.deepEqual(satisfactionScreenParity.department.headers.slice(-5), scoreHeaders);
  assert.deepEqual(satisfactionScreenParity.agent.rows[0].slice(-5), ['1','0','0','0','1']);
  assert.deepEqual(satisfactionScreenParity.agent.rows[1].slice(-5), ['1','0','1','0','0']);
  assert.deepEqual(satisfactionScreenParity.agent.footer.slice(-5), ['1','0','1','0','1']);
  await assertSingleActiveOutputPair('satisfaction exposes one CSV/print pair');
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"] button')?.disabled === false`), 'satisfaction CSV authority ready');
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'satisfaction-report.csv')), 'satisfaction csv');
  const satisfactionCsv = fs.readFileSync(path.join(downloadDir, 'satisfaction-report.csv'), 'utf8'); assert.match(satisfactionCsv, /Total — respostas/); assert.match(satisfactionCsv, /5 Muito Satisfeito/); assert.match(satisfactionCsv, /"Por atendente","Gestora Fixture","2","2","100%","3,0","1","0","0","0","1"/); assert.match(satisfactionCsv, /"Total — por atendente","Autoridade do recorte","3","3","100%","3,0","1","0","1","0","1"/); assert.match(satisfactionCsv, /"Por setor","Comercial","2","2","100%","4,0","1","0","1","0","0"/); assert.match(satisfactionCsv, /CVT-SAT1/); assert.match(satisfactionCsv, /Comentário, com ""aspas""/); assert.match(satisfactionCsv, /e quebra de linha/); assert.doesNotMatch(satisfactionCsv, /Campanha Fixture/);
  const satisfactionPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'satisfaction print');
  assert.match(satisfactionPrint.text, /Por atendente/i); assert.match(satisfactionPrint.text, /5 Muito Satisfeito/i); assert.match(satisfactionPrint.text, /Gestora Fixture\s+2\s+2\s+100%\s+3,0\s+1\s+0\s+0\s+0\s+1/i); assert.match(satisfactionPrint.text, /Comercial\s+2\s+2\s+100%\s+4,0\s+1\s+0\s+1\s+0\s+0/i); assert.match(satisfactionPrint.text, /CVT-SAT1/); assert.match(satisfactionPrint.text, /Atendimento objetivo/); assert.doesNotMatch(satisfactionPrint.text, /Sessões receptivas/i);
  pass('satisfaction screen, CSV and print carry identical score distributions and authority totals');
  fs.rmSync(path.join(downloadDir, 'satisfaction-report.csv'), { force: true });
  evolvedSatisfactionSnapshot = true;
  satisfactionReadCount = 0;
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'satisfaction-report.csv')), 'satisfaction evolved coherent csv');
  const evolvedSatisfactionCsv = fs.readFileSync(path.join(downloadDir, 'satisfaction-report.csv'), 'utf8');
  assert.match(evolvedSatisfactionCsv, /"Total — respostas","2"/);
  assert.match(evolvedSatisfactionCsv, /CVT-SAT2/);
  evolvedSatisfactionSnapshot = false;
  fs.rmSync(path.join(downloadDir, 'satisfaction-report.csv'), { force: true });
  pass('satisfaction CSV derives totals and subtotals from coherent export snapshots instead of the stale screen');
  mutateSatisfactionReadback = true;
  satisfactionReadCount = 0;
  const satisfactionRequestsBeforeMismatch = report.requests.filter(item => item.startsWith('GET /app/reports/satisfaction?')).length;
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => report.requests.filter(item => item.startsWith('GET /app/reports/satisfaction?')).length >= satisfactionRequestsBeforeMismatch + 2, 'satisfaction incompatible snapshot readback');
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelector('button')?.disabled===false`), 'satisfaction incompatible snapshot terminal');
  assert.equal(fs.existsSync(path.join(downloadDir, 'satisfaction-report.csv')), false);
  mutateSatisfactionReadback = false;
  pass('satisfaction integral CSV rejects incompatible summary and response snapshots without partial publication');

  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Acessos'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Sessões no resultado')`), 'sessions tab');
  await assertSingleActiveOutputPair('sessions exposes one CSV/print pair');
  const sessionRequestsBefore = report.requests.filter(item => item.startsWith('GET /app/reports/sessions?')).length;
  const sessionsPrint = await openPrintAndRead(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'sessions multipage print');
  assert.match(sessionsPrint.text, /Total filtrado\s+137/i); assert(report.requests.slice(sessionRequestsBefore).some(item => item.includes('page=2'))); assert(report.requests.slice(sessionRequestsBefore).some(item => item.includes('page=2') && item.includes('limit=100')));
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Saídas deste recorte'));[...section.querySelectorAll('button')].find(x=>x.textContent.trim()==='Exportar CSV').click();return true})()`);
  await until(() => fs.existsSync(path.join(downloadDir, 'session-audit.csv')), 'sessions csv');
  const sessionsCsv = fs.readFileSync(path.join(downloadDir, 'session-audit.csv'), 'utf8'); assert.match(sessionsCsv, /Total — sessões/); assert.match(sessionsCsv, /session-137/); assert.doesNotMatch(sessionsCsv, /Campanha Fixture/);
  pass('existing paginated sessions consumer retrieves and readbacks more than 100 records across HTTP pages');
  mutateSessionReadback = true;
  sessionReadCount = 0;
  await send('Runtime.evaluate', { expression: `(()=>{const button=[...document.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir / Salvar PDF'));button.click();return true})()`, returnByValue: true, awaitPromise: true, userGesture: true });
  await until(() => evaluate(`document.body.innerText.includes('Não foi possível carregar o detalhamento completo para impressão')`), 'content readback changed');
  pass('same IDs and totals with changed content are rejected by full readback');
  mutateSessionReadback = false;
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Automação'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Ciclos e participação')`), 'automation tab restored');
  await evaluate(`(()=>{const original=window.open;window.open=()=>null;const actions=document.querySelector('[data-report-output-actions="active-tab"]');const button=[...actions.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir / Salvar PDF'));button.click();window.open=original;return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Não foi possível abrir a janela do PDF')`), 'blocked popup feedback');
  pass('blocked popup produces explicit feedback without partial document');
  slowConversationRead = true;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));const select=label.querySelector('select');select.value='__automation__';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')?.querySelectorAll('button:disabled').length===2`), 'context outputs disabled while filters reload');
  pass('contextual CSV and print stay disabled while new filters are loading');
  await until(() => report.requests.some(item => item.includes('participant=automation')), 'automation query'); pass('automation filter reaches API contract');
  slowConversationRead = false;
  const requestsBeforeVisualAuthorityLoss = report.requests.length;
  visualAuthorityAvailable = false;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Escolha inicial');const select=label.querySelector('select');select.value='choice-0';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`![...document.querySelectorAll('label')].some(x=>x.querySelector('span')?.textContent.trim()==='Escolha inicial')`), 'initial choice control hidden without visual authority');
  await until(() => report.requests.slice(requestsBeforeVisualAuthorityLoss).filter(item => item.startsWith('GET /app/reports/conversations?')).length >= 2, 'residual initial choice filter cleared');
  const authorityLossRequests = report.requests.slice(requestsBeforeVisualAuthorityLoss).filter(item => item.startsWith('GET /app/reports/conversations?'));
  assert(authorityLossRequests.some(item => item.includes('initialChoiceId=choice-0')), JSON.stringify(authorityLossRequests));
  assert.equal(authorityLossRequests.at(-1).includes('initialChoiceId='), false, JSON.stringify(authorityLossRequests));
  pass('initial choice filter is authority-bound and clears its hidden residual when visual-flow authority disappears');
  visualAuthorityAvailable = true;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.querySelector('span')?.textContent.trim()==='Atendente');const select=label.querySelector('select');select.value='';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`[...document.querySelectorAll('label')].some(x=>x.querySelector('span')?.textContent.trim()==='Escolha inicial')`), 'initial choice control restored with visual authority');
  await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }).then(({ data }) => fs.writeFileSync(path.join(evidenceDir, 'reporting-automation.png'), Buffer.from(data, 'base64')));
  oversizedOutput = true;
  const requestCountBeforeOversized = report.requests.filter(item => item.startsWith('GET /app/reports/conversations?')).length;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));const select=label.querySelector('select');select.value='fixture-admin';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => report.requests.filter(item => item.startsWith('GET /app/reports/conversations?')).length > requestCountBeforeOversized, 'oversized report reload');
  await until(() => evaluate(`document.body.innerText.includes('CVT-OVERSIZED5001')`), 'oversized report rendered');
  const oversizedCsvPath = path.join(downloadDir, 'automacao-completa.csv');
  fs.rmSync(oversizedCsvPath, { force: true });
  await evaluate(`(()=>{const actions=document.querySelector('[data-report-output-actions="active-tab"]');const button=[...actions.querySelectorAll('button')].find(x=>x.textContent.includes('Exportar CSV'));button.click();return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('excede o limite seguro')`), 'safe output limit');
  assert.equal(fs.existsSync(oversizedCsvPath), false);
  pass('more than 5000 rows are rejected without a partial output');
  oversizedOutput = false;
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Exportações'));tab.click();return true})()`);
  await until(() => evaluate(`document.querySelector('[role="tab"][aria-selected="true"]')?.innerText.includes('Exportações')`), 'exports tab');
  assert.equal(await evaluate(`document.querySelector('[data-report-output-actions="active-tab"]')===null`), true);
  assert.equal(await evaluate(`['CSV de conversas','CSV de acessos/sessões','CSV de atendimentos concluídos','Impressão/PDF'].every(text=>document.body.innerText.includes(text))`), true);
  const consolidatedHistoricalPrint = await openPrintAndRead(`(()=>{const card=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Impressão/PDF'));[...card.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'consolidated historical print');
  assert.match(consolidatedHistoricalPrint.text, /Medição não incluída/); assert.match(consolidatedHistoricalPrint.text, /Exporte a aba Medição pela competência desejada/); assert.doesNotMatch(consolidatedHistoricalPrint.text, /Campanha Fixture|META_CLOUD|WHATSAPP_WEB|913\.57|456\.785/);
  pass('partial-period consolidated print keeps operational reports and directs measurement to its monthly competence');
  await evaluate(`(()=>{const select=[...document.querySelectorAll('select')].find(x=>[...x.options].some(option=>option.value==='month'));select.value='month';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Mês fechado anterior') && [...document.querySelectorAll('section')].find(x=>x.innerText.includes('Impressão/PDF'))?.querySelector('button')?.disabled===false`), 'closed month operational filter');
  const consolidatedMonthlyPrint = await openPrintAndRead(`(()=>{const card=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Impressão/PDF'));[...card.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'consolidated complete month print');
  assert.match(consolidatedMonthlyPrint.text, /Resultados da competência novembro de 2026/i); assert.match(consolidatedMonthlyPrint.text, /Campanha Fixture/); assert.doesNotMatch(consolidatedMonthlyPrint.text, /Medição não incluída/);
  pass('exact November consolidated output derives its authority from the operational interval after visiting October');
  await evaluate(`(()=>{const type=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Tipo de período'))?.querySelector('select');type.value='custom';type.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Início exato')`), 'custom multimonth filters');
  await evaluate(`(()=>{const inputs=[...document.querySelectorAll('input[type="datetime-local"]')];const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;setter.call(inputs[0],'2026-10-01T00:00');inputs[0].dispatchEvent(new Event('input',{bubbles:true}));inputs[0].dispatchEvent(new Event('change',{bubbles:true}));setter.call(inputs[1],'2026-12-01T00:00');inputs[1].dispatchEvent(new Event('input',{bubbles:true}));inputs[1].dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Impressão/PDF'))?.querySelector('button')?.disabled===false`), 'multimonth consolidated ready');
  const consolidatedMultimonthPrint = await openPrintAndRead(`(()=>{const card=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Impressão/PDF'));[...card.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir')).click();return true})()`, 'consolidated multimonth print');
  assert.match(consolidatedMultimonthPrint.text, /Medição não incluída/); assert.doesNotMatch(consolidatedMultimonthPrint.text, /Campanha Fixture/);
  pass('multimonth consolidated output keeps measurement outside the operational consolidation');
  pass('consolidated exports remain available without an additional active-tab pair');
  assert.deepEqual(report.exceptions, []);
  report.result = 'PASS'; report.generatedAt = new Date().toISOString();
  fs.writeFileSync(path.join(evidenceDir, 'report.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ result: report.result, cases: report.cases.length, evidenceDir }));
} finally { try { ws?.close(); } catch {} chrome.kill('SIGTERM'); fs.closeSync(chromeLog); }
