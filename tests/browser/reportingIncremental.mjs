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
const fixtureConversations = Array.from({ length: 137 }, (_, index) => ({
  conversationId: `conversation-${index + 1}`,
  cycleId: `cycle-${index + 1}`,
  protocol: `CVT-FIXTURE${String(index + 1).padStart(4, '0')}`,
  contactPhone: null,
  channel: 'whatsapp', channelName: 'WhatsApp', departmentId: 'department-a', departmentName: 'Atendimento',
  assignedUserIds: index === 1 ? [user.id] : [],
  automationParticipation: index === 1 ? 'mixed' : 'insufficient',
  automationProven: index === 0 || index === 1,
  humanProven: index === 1 || index === 2,
  humanAssignmentCount: index === 1 ? 1 : 0, humanTransferCount: 0,
  status: index === 1 ? 'IN_PROGRESS' : 'CLOSED',
  startedAt: `2026-12-${String(1 + (index % 5)).padStart(2, '0')}T10:00:00.000Z`, closedAt: index === 1 ? null : '2026-12-05T10:05:00.000Z',
  automationChoice: { optionIdentity: `choice-${index}`, optionLabel: index === 0 ? 'Solicitar atendimento' : index === 1 ? '=2+2' : `Opção operacional ${index + 1}`, selectedAt: generatedAt },
  departmentChoice: index === 0 ? { optionLabel: 'Atendimento institucional', selectedAt: generatedAt, departmentId: 'department-a', queueId: null } : null,
}));
const conversationReport = {
  ok: true, range: '7d', periodFrom: '2026-11-28T00:00:00.000Z', periodTo: '2026-12-05T11:00:00.000Z',
  dedupe: false, channel: null, userId: null, departmentId: null, queueId: null, participant: null, initialChoiceId: null,
  generatedAt, dataAsOf: generatedAt, totalConversations: 137, totalCycles: 137, automatedConversations: 137,
  avgFirstResponseTimeSec: 45, avgResolutionTimeSec: 240, slaBreaches: 0,
  slaOperational: { waitingFirstResponse: 0, inProgress: 1, waitingUser: 0, closed: 1, avgFirstResponseTimeSec: 45, avgResolutionTimeSec: 240 },
  automationClassification: { automationOnly: 0, mixed: 1, humanOnly: 0, insufficient: 136 },
  participationEvidence: { automationProven: 2, humanProven: 2, bothProven: 1, automationWithoutHumanEvidence: 1, humanWithoutAutomationEvidence: 1, neitherProven: 134 },
  initialChoiceDistribution: Array.from({ length: 137 }, (_, index) => ({ optionIdentity: `choice-${index}`, optionLabel: index === 0 ? 'Solicitar atendimento' : index === 1 ? '=2+2' : `Opção operacional ${index + 1}`, optionIdentityAuthority: index === 0 ? 'explicit_stable_id' : 'legacy_definition', cycles: 1 })),
  humanAssignmentCount: 1, humanTransferCount: 0,
  agentMessageActivity: [{ userId: user.id, userName: user.name, outboundMessages: 3 }],
  assignedConversationsByAgent: [{ userId: user.id, conversations: 1, avgResponseTimeSec: 45 }],
  byAgent: [{ userId: user.id, conversations: 1, avgResponseTimeSec: 45 }],
  byDepartment: [{ departmentId: 'department-a', departmentName: 'Atendimento', conversations: 2, avgResponseTimeSec: 45 }],
  byChannel: [{ channel: 'whatsapp', channelName: 'WhatsApp', conversations: 2 }],
  conversations: fixtureConversations, notes: [],
};
const completedReport = { ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo, totalCompleted: 1, daily: [{ date: '2026-12-04', completedCount: 1 }], byAgent: [], byDepartment: [], byDepartmentAgent: [], details: [], history: { prospectiveFrom: null, complete: true } };
const satisfactionReport = { ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo, page: 1, limit: 25, total: 0, totalPages: 1, rows: [], summary: { sent: 0, responded: 0, responseRate: 0, averageScore: null, distribution: {}, byAgent: [], byDepartment: [] } };
const sessionItem = { id: 'session-1', userId: user.id, userName: user.name, role: 'ADMIN', loginAt: generatedAt, endedAt: null, endReason: null, endReasonLabel: 'Em aberto', status: 'OPEN', statusLabel: 'Aberta', durationObservedSec: 60, lastSeenAt: generatedAt };
const sessionReport = { ok: true, periodFrom: conversationReport.periodFrom, periodTo: conversationReport.periodTo, userId: null, role: null, status: null, page: 1, limit: 25, total: 1, totalPages: 1, items: [sessionItem], notes: [] };
let mutateSessionReadback = false;
let sessionReadCount = 0;
let oversizedOutput = false;
let slowConversationRead = false;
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
      if (route === '/app/reports/conversations') { if (slowConversationRead) await sleep(500); return await fulfill(requestId, oversizedOutput ? {
        ...conversationReport,
        initialChoiceDistribution: Array.from({ length: 5001 }, (_, index) => ({ optionIdentity: `oversized-${index}`, optionLabel: `Opção ${index + 1}`, optionIdentityAuthority: 'explicit_stable_id', cycles: 1 })),
      } : conversationReport); }
      if (route === '/app/reports/completed-services') return await fulfill(requestId, completedReport);
      if (route === '/app/reports/satisfaction') return await fulfill(requestId, satisfactionReport);
      if (route === '/app/reports/sessions') {
        sessionReadCount += 1;
        const changed = mutateSessionReadback && sessionReadCount >= 2;
        return await fulfill(requestId, changed ? { ...sessionReport, items: [{ ...sessionItem, status: 'CLOSED', statusLabel: 'Encerrada' }] } : sessionReport);
      }
      if (route.includes('/reports/receptive') || route.includes('/reports/active')) return await fulfill(requestId, { ok: true, rows: [], total: null, summary: { sessionCount: 0, billableDelivered: 0, total: null }, contractualAuthority: { contractualEquivalence: 'not_proven', priceAuthority: 'not_configured' } });
      if (route === '/app/reports/conversations/export') return await fulfill(requestId, 'protocol,automationParticipation\nCVT-FIXTURE0001,automation_only\nCVT-FIXTURE0002,mixed', 'text/csv');
      return await fulfill(requestId, { ok: true, items: [] });
    } catch (error) { report.exceptions.push(`intercept:${pathname}:${error.message}`); await intercept('Fetch.failRequest', { requestId, errorReason: 'Failed' }); }
  };
  await send('Runtime.enable'); await send('Page.enable'); await send('Network.setBypassServiceWorker', { bypass: true }); await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: downloadDir });
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `sessionStorage.setItem('wa_app_session_session_v1',${JSON.stringify(JSON.stringify(session))});` });
  const evaluate = async expression => { const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }); if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text); return result.result.value; };
  await send('Page.navigate', { url: `${local}/app/reports` });
  await until(() => evaluate(`document.body?.innerText.includes('Atendimentos concluídos por dia')`), 'reports page');
  assert.equal(await evaluate(`document.body.innerText.includes('Fotografia capturada em')`), true); pass('snapshot timestamp and non-live semantics render');
  assert.equal(await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));return [...label.querySelectorAll('option')].some(x=>x.textContent==='Automação')})()`), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Escolha inicial: Todas')`), true); pass('automation attendee and initial choice filters render');
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Automação'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Escolhas iniciais comprovadas')`), 'automation tab');
  assert.equal(await evaluate(`['Automação e humano comprovados','Automação comprovada; exclusividade indeterminada','Humano comprovado; exclusividade indeterminada','Evidência insuficiente'].every(x=>document.body.innerText.includes(x))`), true); pass('four conservative participation states render from explicit authorities');
  const clickedCsv = await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Escolhas iniciais comprovadas'));const button=[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Exportar CSV'));button.click();return true})()`);
  assert(clickedCsv); await until(() => fs.existsSync(path.join(downloadDir, 'escolhas-iniciais.csv')), 'section csv');
  const sectionCsv = fs.readFileSync(path.join(downloadDir, 'escolhas-iniciais.csv'), 'utf8');
  assert.match(sectionCsv, /Solicitar atendimento/);
  assert.equal(sectionCsv.trim().split(/\r?\n/).length, 147);
  assert.match(sectionCsv, /Organização/);
  assert.match(sectionCsv, /Filtros aplicados/);
  assert.match(sectionCsv, /"'=2\+2"/); pass('individual second-level CSV contains more than 100 rows and protects spreadsheet formulas');
  const targetsBefore = (await fetch('http://127.0.0.1:9261/json').then(r => r.json())).length;
  await send('Runtime.evaluate', { expression: `(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Ciclos e participação'));const button=[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir / Salvar PDF'));button.click();return true})()`, returnByValue: true, awaitPromise: true, userGesture: true });
  let popupTarget;
  await until(async () => {
    const targets = await fetch('http://127.0.0.1:9261/json').then(r => r.json());
    popupTarget = targets.find(item => item.type === 'page' && item.id !== target.id);
    return targets.length > targetsBefore && Boolean(popupTarget);
  }, 'print popup');
  const popupWs = new WebSocket(popupTarget.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { popupWs.onopen = resolve; popupWs.onerror = reject; });
  let popupSerial = 0; const popupPending = new Map();
  popupWs.onmessage = ({ data }) => {
    const message = JSON.parse(data); const waiter = popupPending.get(message.id);
    if (!waiter) return;
    popupPending.delete(message.id);
    if (message.error) waiter.reject(new Error(message.error.message));
    else waiter.resolve(message.result);
  };
  const popupSend = (method, params = {}) => new Promise((resolve, reject) => { const id = ++popupSerial; popupPending.set(id, { resolve, reject }); popupWs.send(JSON.stringify({ id, method, params })); });
  await popupSend('Page.enable'); await popupSend('Runtime.enable');
  const popupText = await popupSend('Runtime.evaluate', { expression: 'document.body.innerText', returnByValue: true });
  assert.match(popupText.result.value, /Protocolo/);
  assert.match(popupText.result.value, /Participação comprovada/);
  assert.doesNotMatch(popupText.result.value, /Escolhas iniciais comprovadas/);
  const layout = await popupSend('Page.getLayoutMetrics');
  assert(layout.cssContentSize.height > 1122, 'print document must span more than one A4-height viewport');
  const printed = await popupSend('Page.printToPDF', { printBackground: true, preferCSSPageSize: true });
  const printedPdf = Buffer.from(printed.data, 'base64');
  assert(printedPdf.length > 5000);
  fs.writeFileSync(path.join(evidenceDir, 'ciclos-participacao.pdf'), printedPdf);
  await popupSend('Page.close');
  popupWs.close();
  pass('individual participation print contains only its six-field projection and spans physical pages');
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Acessos'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Sessões no resultado')`), 'sessions tab');
  mutateSessionReadback = true;
  sessionReadCount = 0;
  await send('Runtime.evaluate', { expression: `(()=>{const button=[...document.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir / Salvar PDF'));button.click();return true})()`, returnByValue: true, awaitPromise: true, userGesture: true });
  await until(() => evaluate(`document.body.innerText.includes('Não foi possível carregar o detalhamento completo para impressão')`), 'content readback changed');
  pass('same IDs and totals with changed content are rejected by full readback');
  mutateSessionReadback = false;
  await evaluate(`(()=>{const tab=[...document.querySelectorAll('[role="tab"]')].find(x=>x.innerText.includes('Automação'));tab.click();return true})()`);
  await until(() => evaluate(`document.body?.innerText.includes('Escolhas iniciais comprovadas')`), 'automation tab restored');
  await evaluate(`(()=>{const original=window.open;window.open=()=>null;const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Escolhas iniciais comprovadas'));const button=[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Imprimir / Salvar PDF'));button.click();window.open=original;return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('Não foi possível abrir a janela de impressão')`), 'blocked popup feedback');
  pass('blocked popup produces explicit feedback without partial document');
  slowConversationRead = true;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));const select=label.querySelector('select');select.value='__automation__';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => evaluate(`[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Ciclos e participação'))?.querySelectorAll('button:disabled').length===2`), 'context outputs disabled while filters reload');
  pass('contextual CSV and print stay disabled while new filters are loading');
  await until(() => report.requests.some(item => item.includes('participant=automation')), 'automation query'); pass('automation filter reaches API contract');
  slowConversationRead = false;
  await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }).then(({ data }) => fs.writeFileSync(path.join(evidenceDir, 'reporting-automation.png'), Buffer.from(data, 'base64')));
  oversizedOutput = true;
  const requestCountBeforeOversized = report.requests.filter(item => item.startsWith('GET /app/reports/conversations?')).length;
  await evaluate(`(()=>{const label=[...document.querySelectorAll('label')].find(x=>x.innerText.includes('Atendente'));const select=label.querySelector('select');select.value='';select.dispatchEvent(new Event('change',{bubbles:true}));return true})()`);
  await until(() => report.requests.filter(item => item.startsWith('GET /app/reports/conversations?')).length > requestCountBeforeOversized, 'oversized report reload');
  await until(() => evaluate(`document.body.innerText.includes('Opção 5001')`), 'oversized report rendered');
  const oversizedCsvPath = path.join(downloadDir, 'escolhas-iniciais.csv');
  fs.rmSync(oversizedCsvPath, { force: true });
  await evaluate(`(()=>{const section=[...document.querySelectorAll('section')].find(x=>x.innerText.includes('Escolhas iniciais comprovadas'));const button=[...section.querySelectorAll('button')].find(x=>x.textContent.includes('Exportar CSV'));button.click();return true})()`);
  await until(() => evaluate(`document.body.innerText.includes('excede o limite seguro')`), 'safe output limit');
  assert.equal(fs.existsSync(oversizedCsvPath), false);
  pass('more than 5000 rows are rejected without a partial output');
  assert.deepEqual(report.exceptions, []);
  report.result = 'PASS'; report.generatedAt = new Date().toISOString();
  fs.writeFileSync(path.join(evidenceDir, 'report.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify({ result: report.result, cases: report.cases.length, evidenceDir }));
} finally { try { ws?.close(); } catch {} chrome.kill('SIGTERM'); fs.closeSync(chromeLog); }
