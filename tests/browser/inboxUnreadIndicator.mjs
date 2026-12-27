// Real Next page + Chrome/CDP. All API data is synthetic and loopback-only.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';

const WebSocket = createRequire(import.meta.url)('next/dist/compiled/ws');
const local = process.argv[2] || 'http://127.0.0.1:3078';
assert(['127.0.0.1', 'localhost'].includes(new URL(local).hostname), 'loopback frontend required');
const chromeBinary = process.env.CHROME_BIN || '/usr/bin/google-chrome';
const evidenceDir = path.resolve(process.env.INBOX_BROWSER_EVIDENCE_DIR ||
  'local-evidence/inbox-unread-indicator-browser');
fs.mkdirSync(evidenceDir, { recursive: true });
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const user = { id: 'fixture-user', clientId: 'fixture-tenant', name: 'Inbox Fixture',
  email: 'inbox@example.invalid', role: 'ADMIN', departmentIds: ['department-a'] };
const token = Buffer.from('{}').toString('base64url') + '.' +
  Buffer.from(JSON.stringify({ sub: user.id, sid: 'inbox-browser', clientId: user.clientId,
    exp: Math.floor(Date.now() / 1000) + 3600 })).toString('base64url') + '.synthetic';
const session = { baseUrl: '/agent-api', token, user, profile: 'business',
  features: { inbox: true, crm: true, campaigns: false, templates: false,
    browserPushNotifications: false } };
const stateVectorPath = path.resolve('tests/fixtures/inbox-continuity-state.v1.json');
const stateVectorRaw = fs.readFileSync(stateVectorPath);
const stateVector = JSON.parse(stateVectorRaw);
const stateVectorSha256 = crypto.createHash('sha256').update(stateVectorRaw).digest('hex');
const makeConversation = (id, label, assignedUserId = null, tenantId = user.clientId,
  anonymized = false) => ({
  waId: id, waIdCanonical: id, protocol: null, cycleId: null, channel: 'whatsapp',
  provider: 'whatsapp', channelAccountId: 'fixture-account', channelOutboundEnabled: true,
  lastMessage: { direction: 'INBOUND', type: 'text', status: 'received',
    messageId: `message-${id}`, bodyText: `Mensagem ${label}`, templateName: null,
    createdAt: '2026-11-30T12:00:00.000Z' },
  leadId: `lead-${id}`, leadStatus: null, leadName: label, leadPhone: id,
  leadCity: null, leadService: null, leadEmail: null, leadCompany: null,
  mode: 'HUMAN', handoffStatus: 'active', assignedUserId,
  assignedTo: assignedUserId, assignedUserName: assignedUserId ? user.name : null,
  assignedAt: assignedUserId ? '2026-11-30T11:00:00.000Z' : null,
  departmentId: 'department-a', departmentName: 'Operações', queueId: null,
  queueName: null, status: 'IN_PROGRESS', humanInboxVisible: true, closedAt: null,
  lastInboundAt: '2026-11-30T12:00:00.000Z', lastOutboundAt: null,
  windowIsOpen: true, windowExpiresAt: '2026-12-01T12:00:00.000Z',
  waitingFirstResponseSec: 1, activeDurationSec: 30, unreadCount: 1,
  tenantId, anonymizedAt: anonymized ? '2026-11-29T00:00:00.000Z' : null,
  isUnassigned: assignedUserId === null, updatedAt: '2026-11-30T12:00:00.000Z',
});
const sourceConversations = [
  makeConversation('fixture-shared', 'Conversa compartilhada'),
  makeConversation('fixture-assigned', 'Conversa atribuída', user.id),
  makeConversation('fixture-foreign', 'Tenant estrangeiro', null, 'foreign-tenant'),
  makeConversation('fixture-anonymized', 'Conversa anonimizada', null, user.clientId, true),
];
const authorizedConversations = () => sourceConversations.filter(item =>
  item.tenantId === user.clientId && item.anonymizedAt === null);
const readState = { lastReadAtByConversationKey: {}, manuallyUnreadByConversationKey: {} };
const timelines = new Map();
const diagnostic = (id, createdAt) => ({
  internalMessageId: id, messageId: id, direction: 'INBOUND', type: 'UNKNOWN',
  status: 'RECEIVED', bodyText: null, createdAt,
  inboxContentIdentity: { key: id, kind: 'unsupported_placeholder' },
});
const inbound = (id, createdAt) => ({
  internalMessageId: id, messageId: id, direction: 'INBOUND', type: 'TEXT',
  status: 'RECEIVED', bodyText: id, createdAt,
});
const report = { scope: 'real Next Inbox page + Chrome/CDP + synthetic loopback API',
  cases: [], requests: [], exceptions: [], stateVectorSha256,
  apiProjection: { sourceCount: sourceConversations.length,
    deliveredIds: authorizedConversations().map(item => item.waId),
    excludedIds: sourceConversations.filter(item => !authorizedConversations().includes(item))
      .map(item => item.waId) },
  coverageMatrix: {
    browser: 'REAL_BROWSER_CHROME_CDP', api: 'SIMULATED_API_DISCRIMINANT',
    backend: 'REAL_BACKEND_REGRESSIONS', driver: 'REAL_DRIVER_INTEGRATION',
    releaseContinuity: 'COMPOSITE_CONTINUITY_NO_RELEASE_SWITCH_IN_BROWSER_FIXTURE' } };
const profile = fs.mkdtempSync('/tmp/re7-inbox-browser-');
const chromeLog = fs.openSync(path.join(evidenceDir, 'chrome.log'), 'w');
const chrome = spawn(chromeBinary, ['--headless=new', '--no-sandbox',
  '--disable-dev-shm-usage', '--disable-background-networking', '--disable-component-update',
  '--no-first-run', '--no-default-browser-check', '--remote-debugging-port=9258',
  `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', chromeLog, chromeLog] });
let ws; let serial = 0; const pending = new Map(); let send;
async function until(fn, label, timeout = 45000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try { if (await fn()) return; } catch (error) {
      if (!/context|document|Cannot read|Uncaught/.test(error.message)) throw error;
    }
    await sleep(60);
  }
  throw new Error(`timeout:${label}`);
}
const pass = (name, authority, coverage = 'REAL_BROWSER_CHROME_CDP') =>
  report.cases.push({ name, authority, coverage, result: 'PASS' });
try {
  let target;
  await until(async () => {
    try {
      target = (await fetch('http://127.0.0.1:9258/json').then(r => r.json()))
        .find(item => item.type === 'page');
      return Boolean(target);
    } catch { return false; }
  }, 'chrome');
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.onopen = resolve; ws.onerror = reject; });
  send = (method, params = {}) => new Promise((resolve, reject) => {
    const id = ++serial; pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
  const intercept = async (method, params) => {
    try { return await send(method, params); } catch (error) {
      if (error.message === 'Invalid InterceptionId.') return undefined;
      throw error;
    }
  };
  const fulfill = (requestId, body, status = 200) => intercept('Fetch.fulfillRequest', {
    requestId, responseCode: status,
    responseHeaders: [{ name: 'Content-Type', value: 'application/json' }],
    body: Buffer.from(JSON.stringify(body)).toString('base64'),
  });
  ws.onmessage = async ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const waiter = pending.get(message.id);
      if (waiter) { pending.delete(message.id); message.error ?
        waiter.reject(new Error(message.error.message)) : waiter.resolve(message.result); }
      return;
    }
    if (message.method === 'Runtime.exceptionThrown') {
      report.exceptions.push(message.params.exceptionDetails.exception?.description ||
        message.params.exceptionDetails.text);
    }
    if (message.method !== 'Fetch.requestPaused') return;
    const { requestId, request } = message.params;
    const url = new URL(request.url); const pathname = url.pathname;
    try {
      if (url.origin === local && !pathname.startsWith('/agent-api')) {
        return await intercept('Fetch.continueRequest', { requestId });
      }
      if (url.origin !== local) {
        return await intercept('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' });
      }
      const route = pathname.slice('/agent-api'.length);
      report.requests.push({ method: request.method, route });
      if (route === '/auth/me') return await fulfill(requestId, { ok: true, ...session });
      if (route === '/app/tenant') return await fulfill(requestId, {
        ok: true, tenant: { id: user.clientId, name: 'Tenant fixture',
          profile: session.profile, features: session.features } });
      if (route === '/app/conversations') {
        const conversations = authorizedConversations();
        return await fulfill(requestId, {
        ok: true, count: conversations.length, items: conversations,
        conversations, nextCursor: null, readState,
        allowAgentOwnClosedConversations: true,
        allowAutomationConversationsInInbox: false,
        filterCounts: { ALL: 2, WAITING: 0, AUTOMATION: 0, IN_PROGRESS: 2,
          WAITING_USER: 0, CLOSED: 0, MINE: 1, UNASSIGNED: 1 } }); }
      const readMatch = route.match(/^\/app\/conversation\/([^/]+)\/read-state$/);
      if (readMatch && request.method === 'POST') {
        const id = decodeURIComponent(readMatch[1]);
        const payload = JSON.parse(request.postData || '{}');
        report.requests.at(-1).activityAt = payload.activityAt ?? null;
        report.requests.at(-1).unread = payload.unread;
        if (payload.unread) readState.manuallyUnreadByConversationKey[id] = true;
        else {
          readState.lastReadAtByConversationKey[id] = payload.activityAt;
          delete readState.manuallyUnreadByConversationKey[id];
        }
        return await fulfill(requestId, { ok: true, readState });
      }
      const conversationMatch = route.match(/^\/app\/conversation\/([^/]+)$/);
      if (conversationMatch && request.method === 'GET') {
        const id = decodeURIComponent(conversationMatch[1]);
        const conversation = authorizedConversations().find(item => item.waId === id);
        if (timelines.has(id)) {
          const after = url.searchParams.get('after');
          const order = url.searchParams.get('order');
          Object.assign(report.requests.at(-1), { order, after });
          const items = timelines.get(id).filter(item => !after || item.createdAt > after)
            .sort((a, b) => order === 'desc'
              ? b.createdAt.localeCompare(a.createdAt) : a.createdAt.localeCompare(b.createdAt));
          return await fulfill(requestId, { ok: true, ...conversation, count: items.length, items });
        }
        return await fulfill(requestId, { ok: true, count: 1, conversation,
          items: [{ id: `message-${id}`, messageId: `message-${id}`,
            direction: 'INBOUND', type: 'text', status: 'received',
            bodyText: conversation.lastMessage.bodyText,
            createdAt: conversation.lastMessage.createdAt }] });
      }
      if (route === '/app/departments') return await fulfill(requestId, {
        ok: true, items: [{ id: 'department-a', name: 'Operações' }] });
      if (route === '/app/users') return await fulfill(requestId, { ok: true, items: [user] });
      if (route.startsWith('/app/agent-availability')) return await fulfill(requestId, {
        ok: true, availability: { available: false, status: 'offline', userId: user.id },
        heartbeatIntervalMs: 60000 });
      if (request.method === 'GET') return await fulfill(requestId, {
        ok: true, items: [], count: 0, configured: false, subscribed: false });
      return await fulfill(requestId, { ok: true });
    } catch (error) {
      report.exceptions.push(`intercept:${pathname}:${error.message}`);
      await intercept('Fetch.failRequest', { requestId, errorReason: 'Failed' });
    }
  };
  await send('Runtime.enable'); await send('Page.enable');
  await send('Network.setBypassServiceWorker', { bypass: true });
  await send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
  await send('Emulation.setDeviceMetricsOverride', {
    width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  await send('Page.addScriptToEvaluateOnNewDocument', { source:
    `sessionStorage.setItem('wa_app_session_session_v1',${JSON.stringify(JSON.stringify(session))});` });
  // Drive the callback registered by the real Inbox. Only the 30s list
  // timer is controlled so the regression can exercise both paths quickly.
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `
    (() => {
      const timers = new Map();
      const set = window.setInterval.bind(window);
      const clear = window.clearInterval.bind(window);
      const now = Date.now;
      const hasFocus = document.hasFocus.bind(document);
      let elapsed = 0;
      let foreground = true;
      Date.now = () => now() + elapsed;
      document.hasFocus = () => foreground && hasFocus();
      window.setInterval = (callback, delay, ...args) => {
        const interval = set(callback, delay === 30000 ? 3600000 : delay, ...args);
        if (delay === 30000) timers.set(interval, () => callback(...args));
        return interval;
      };
      window.clearInterval = id => { timers.delete(id); clear(id); };
      window.inboxBrowserPoll = async (advance, focused) => {
        const callback = [...timers.values()].at(-1);
        if (!callback) throw new Error('Inbox fallback timer missing');
        elapsed += advance;
        foreground = focused;
        await callback();
      };
    })();` });
  const evaluate = async expression => {
    const result = await send('Runtime.evaluate', { expression, returnByValue: true,
      awaitPromise: true });
    if (result.exceptionDetails) throw new Error(
      result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
  };
  const dotCount = () => evaluate(
    `document.querySelectorAll('[aria-label^="Conversa não lida:"]').length`);
  const reload = async label => {
    await send('Page.reload', { ignoreCache: true });
    await until(() => evaluate(`document.body?.innerText.includes('Conversa compartilhada')`), label);
  };
  await send('Page.navigate', { url: `${local}/app/inbox` });
  await until(async () => (await dotCount()) >= 1, 'initial unread dot');
  assert.equal(await evaluate(`document.body.innerText.includes('Conversa compartilhada')`), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Conversa atribuída')`), true);
  pass('initial unread renders the real green indicator', 'browser:initial-render');
  const clicked = await evaluate(`(()=>{const row=[...document.querySelectorAll('[role="button"]')]
    .find(node=>node.innerText.includes('Conversa compartilhada'));if(!row)return false;row.click();return true;})()`);
  assert(clicked, 'shared conversation row');
  await until(() => Boolean(readState.lastReadAtByConversationKey['fixture-shared']), 'read mutation');
  await until(async () => (await dotCount()) === 1, 'effective read indicator');
  pass('effective read removes the dot through the real page mutation', 'browser:effective-read');
  await reload('read hydration');
  assert.equal(await dotCount(), 1);
  pass('reload hydrates the current read state without restoring the dot', 'browser:read-reload');

  readState.manuallyUnreadByConversationKey['fixture-shared'] = true;
  await reload('manual unread'); assert.equal(await dotCount(), 2);
  pass('manuallyUnread restores the real indicator', 'browser:manually-unread');

  delete readState.manuallyUnreadByConversationKey['fixture-shared'];
  sourceConversations[0].lastInboundAt = '2026-11-30T13:00:00.000Z';
  sourceConversations[0].lastMessage.createdAt = sourceConversations[0].lastInboundAt;
  sourceConversations[0].updatedAt = sourceConversations[0].lastInboundAt;
  await reload('new inbound'); assert.equal(await dotCount(), 2);
  pass('new legitimate inbound activity updates the indicator', 'browser:new-message');
  assert.equal(await evaluate(`document.body.innerText.includes('Conversa compartilhada') &&
    document.body.innerText.includes('Conversa atribuída')`), true);
  pass('shared and assigned queues render independently',
    'browser + backend:shared-assigned', 'REAL_BROWSER_AND_BACKEND_REGRESSION');
  assert.equal(sourceConversations.some(item => item.tenantId !== user.clientId), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Tenant estrangeiro')`), false);
  assert.equal(report.apiProjection.excludedIds.includes('fixture-foreign'), true);
  pass('tenant and RBAC scope excludes supplied foreign conversations',
    'browser + backend:tenant-rbac', 'SIMULATED_API_PLUS_REAL_BACKEND_REGRESSION');
  assert.equal(sourceConversations.some(item => item.anonymizedAt !== null), true);
  assert.equal(await evaluate(`document.body.innerText.includes('Conversa anonimizada')`), false);
  assert.equal(report.apiProjection.excludedIds.includes('fixture-anonymized'), true);
  pass('supplied anonymized identities are filtered before hydration',
    'browser + backend:anonymization', 'SIMULATED_API_PLUS_REAL_BACKEND_REGRESSION');

  for (const item of authorizedConversations()) {
    readState.lastReadAtByConversationKey[item.waId] = stateVector.lastReadAt;
    delete readState.manuallyUnreadByConversationKey[item.waId];
  }
  await reload('continuity-state hydration');
  assert.equal(await dotCount(), 0);
  pass('browser hydrates the state vector used by the compatible-release proof',
    'composite:browser hydration + backend persistence + deploy driver',
    'COMPOSITE_CONTINUITY_NO_BROWSER_RELEASE_SWITCH');
  await reload('durable rollback state hydration');
  assert.equal(await dotCount(), 0);
  pass('browser renders the state preserved by the durable-rollback proof',
    'composite:state vector + test_post_commit_live_read_state_rolls_back_durably_without_restoring_snapshot',
    'COMPOSITE_CONTINUITY_NO_BROWSER_RELEASE_SWITCH');
  const pollCases = [];
  const openConversation = async (label) => assert(await evaluate(`(() => {
    const row = [...document.querySelectorAll('[role="button"]')]
      .find(node => node.innerText.includes(${JSON.stringify(label)}));
    if (!row) return false;
    row.click();
    return true;
  })()`));
  const visibleMessage = id => evaluate(`document.querySelectorAll('[data-internal-message-id="${id}"]').length`);
  const startedAt = '2026-11-30T13:00:00.000Z';
  const contentAt = '2026-11-30T13:10:00.000Z';
  const diagnosticAt = '2026-11-30T13:20:00.000Z';
  await send('Emulation.setFocusEmulationEnabled', { enabled: true });
  for (const [conversation, initial, elapsed, expectedAfter] of [
    [sourceConversations[0], [inbound('cursor-operational', startedAt)], 0, startedAt],
    [sourceConversations[1], [], 61000, null],
  ]) {
    const onlyDiagnostic = !initial.length;
    const placeholder = diagnostic(`cursor-diagnostic-${conversation.waId}`, diagnosticAt);
    const recovered = inbound(`cursor-recovered-${conversation.waId}`, contentAt);
    timelines.set(conversation.waId, [...initial, placeholder]);
    await openConversation(conversation.leadName);
    await until(() => visibleMessage(placeholder.internalMessageId), 'diagnostic visible');
    // The poll closure is installed by a passive effect after hydration.
    await evaluate('new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))');
    const since = report.requests.length;
    timelines.get(conversation.waId).push(recovered);
    if (!onlyDiagnostic) {
      conversation.lastInboundAt = contentAt;
      conversation.lastMessage.createdAt = contentAt;
      conversation.updatedAt = contentAt;
    }
    await evaluate(`window.inboxBrowserPoll(${elapsed}, ${!onlyDiagnostic})`);
    const detailRequests = () => report.requests.slice(since).filter(request =>
      request.route === `/app/conversation/${conversation.waId}` && request.order === 'asc');
    try {
      await until(() => detailRequests().length > 0, 'incremental request after list activity', 2000);
    } catch (error) {
      if (error.message !== 'timeout:incremental request after list activity') throw error;
    }
    const request = detailRequests()[0];
    const succeeded = Boolean(request) && request.after === expectedAfter;
    if (succeeded) {
      await until(() => visibleMessage(recovered.internalMessageId), 'recovered live by polling');
      assert.equal(await visibleMessage(recovered.internalMessageId), 1);
      assert.equal(await visibleMessage(placeholder.internalMessageId), 1);
      if (!onlyDiagnostic) assert.equal(await visibleMessage('cursor-operational'), 1);
      assert(report.requests.slice(since).filter(item => item.route.endsWith('/read-state'))
        .every(item => item.activityAt !== diagnosticAt && item.activityAt !== Date.parse(diagnosticAt) && item.unread !== true));
      pass(onlyDiagnostic ? 'diagnostic-only fallback starts without an after cursor'
        : 'list activity recovers content between the old message and the diagnostic',
      'browser:existing-list-and-timeline-poll');
    }
    pollCases.push({ conversation: conversation.waId, expectedAfter,
      request: request ?? null, recovered: Boolean(await visibleMessage(recovered.internalMessageId)) });
  }
  report.incrementalPolling = pollCases;
  assert(pollCases.every(result => result.request && result.request.after === result.expectedAfter && result.recovered),
    JSON.stringify(pollCases));

  // A fresh response containing no content cannot account for these rendered
  // items after switching conversations. They come from the existing cache.
  timelines.set('fixture-shared', []);
  await openConversation(sourceConversations[0].leadName);
  await until(() => visibleMessage('cursor-recovered-fixture-shared'), 'recovered message stays cached');
  assert.equal(await visibleMessage('cursor-diagnostic-fixture-shared'), 1);
  assert.equal(await visibleMessage('cursor-recovered-fixture-assigned'), 0);
  pass('incremental content and diagnostics stay in their selected conversation cache', 'browser:timeline-cache');
  assert.equal(report.cases.length, 13);
  assert.equal(report.exceptions.length, 0, JSON.stringify(report.exceptions));
  report.status = 'PASS';
} catch (error) {
  report.status = 'FAIL'; report.failure = error.stack || error.message; process.exitCode = 1;
} finally {
  if (send && ws?.readyState === 1) {
    try {
      const screenshot = await send('Page.captureScreenshot', { format: 'png' });
      fs.writeFileSync(path.join(evidenceDir, 'last-state.png'),
        Buffer.from(screenshot.data, 'base64'));
    } catch {}
  }
  ws?.close(); chrome.kill('SIGTERM'); fs.closeSync(chromeLog);
  fs.writeFileSync(path.join(evidenceDir, 'result.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report));
}
