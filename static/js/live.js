import { mountScopes } from './websiteScopes.js';
import { notifyRunEvent } from './personalMail.js';
import { metrics } from './search.js';
import { workbench, wireTools, extra } from './workbench.js';
import { mountCases, uiDraft } from './caseGrid.js';
import { unresolved as needsAssertionReview } from './oracleEditor.js';
import { mountStudio, unmountStudio } from './studio.js';
import { api, watch } from './services/liveApi.js';
import { escapeHtml as esc, renderSafeMarkdown } from './core/sanitize.js';
import { renderOrchestrationGraphSvg } from './visualizations/orchestrationGraph.js';
import { renderDonutChart, renderBarChart } from './visualizations/charts.js';
import { icon } from './core/icons.js';
import { repairProvenance } from './components/repairProvenance.js';
import { mountLiveCommandPalette, createLivePresentation } from './livePresentation.js';

const $ = (id) => document.getElementById(id);
if (!document.querySelector('link[href$="live.css"]')) {
  const style = document.createElement('link');
  style.rel = 'stylesheet';
  style.href = '/static/css/live.css';
  document.head.append(style);
}
document.body.classList.add('live');
$('app-shell').hidden = false;
const main = $('workspace-main');

const NAV_SPEC = [
  { key: 'overview', label: 'Overview', group: 'Pipeline', icon: 'workflow' },
  { key: 'agent01', label: '01  Story Intelligence', group: 'Pipeline', icon: 'story' },
  { key: 'agent02', label: '02  Test Design', group: 'Pipeline', icon: 'table' },
  { key: 'agent03', label: '03  Automation', group: 'Pipeline', icon: 'code' },
  { key: 'agent04', label: '04  Execution Studio', group: 'Pipeline', icon: 'monitor' },
  { key: 'agent05', label: '05  Reporting', group: 'Pipeline', icon: 'chart' },
  { key: 'agent06', label: '06  BugHunter', group: 'Pipeline', icon: 'bug' },
  { key: 'approvals', label: 'Approval Center', group: 'Governance & Analytics', icon: 'shieldCheck' },
  { key: 'trace', label: 'Traceability', group: 'Governance & Analytics', icon: 'gitBranch' },
  { key: 'tokens', label: 'Token Analyzer', group: 'Governance & Analytics', icon: 'cpu' },
  { key: 'history', label: 'Run History', group: 'Governance & Analytics', icon: 'history' },
  { key: 'explorer', label: 'Record Explorer', group: 'Enterprise Operations', icon: 'search' },
  { key: 'datasets', label: 'Test Data', group: 'Enterprise Operations', icon: 'layers' },
  { key: 'logs', label: 'Centralized Logs', group: 'Enterprise Operations', icon: 'terminal' },
  { key: 'support', label: 'Support', group: 'Enterprise Operations', icon: 'message' },
  { key: 'connections', label: 'Email & Mobile', group: 'Enterprise Operations', icon: 'bell' },
  { key: 'center', label: 'Integration Center', group: 'Platform & Security', icon: 'sliders' },
  { key: 'websites', label: 'Credential Vault', group: 'Platform & Security', icon: 'lock' },
  { key: 'doctor', label: 'Environment Doctor', group: 'Platform & Security', icon: 'activity' },
];

const names = Object.fromEntries(NAV_SPEC.map((x) => [x.key, x.label]));

let r, route = 'overview', disconnect, timer, selected, playback, frameIndex = 0, loading = false;
let mode = 'project', thread = 'default';
let graphZoom = 1, assistantDocked = false, centerFilter = 'All', advancedScopesOpen = false;
let centerItemsCache = null;

const chips = ['agents', 'approvals', 'story', 'documents', 'defects', 'attempts', 'usage'];
const chosen = new Set(chips);
chips.push('dataset_links', 'mobile_checks', 'mail_history', 'support', 'agent_logs');

const conversation = () => r.chat.filter((c) => (c.mode || 'project') === mode && (c.thread || 'default') === thread);
const pretty = (x) => esc(JSON.stringify(x, null, 2) ?? '');
const pre = (x) => `<pre>${pretty(x)}</pre>`;
const button = (id, text, primary = false, extraCls = '') => `<button type="button" class="btn btn-sm ${primary ? 'btn-primary' : ''} ${extraCls}" id="${id}">${text}</button>`;
const toneFor = (st) => {
  const s = String(st || '').toLowerCase();
  if (['verified', 'passed', 'completed', 'approved', 'connected', 'ok', 'pass', 'generated'].includes(s)) return 'verified';
  if (['running', 'active', 'configured', 'in_progress'].includes(s)) return 'running';
  if (['pending', 'outdated', 'partial', 'unconfigured', 'warning', 'awaiting_approval'].includes(s)) return 'pending';
  if (['failed', 'blocked', 'rejected', 'mismatch', 'cancelled', 'error'].includes(s)) return 'failed';
  return 'idle';
};
const pill = (text, tone) => `<span class="status-pill" data-tone="${tone || toneFor(text)}">${esc(text)}</span>`;
const box = (title, body, badge = '', iconName = '') => `
  <section class="card-live panel-reveal">
    <div class="card-head">
      <h2>${iconName ? icon(iconName, 16) : ''}<span>${title}</span></h2>
      ${badge}
    </div>
    ${body}
  </section>`;
const row = (...items) => `<div class="row">${items.map((x) => (String(x).startsWith('<') ? x : '<span>' + x + '</span>')).join('')}</div>`;
const options = (list, value) => list.map((k) => `<option ${value === k ? 'selected' : ''}>${esc(k)}</option>`).join('');
const area = (id, x) => `<textarea id="${id}" spellcheck="false">${pretty(x)}</textarea>`;
const base = () => `runs/${r.run_id}/`;
const link = (url, text) => `<a class="btn btn-sm" href="/api/${base()}${url}" target="_blank" rel="noopener">${icon('external', 12)} ${text}</a>`;
const attempt = () => r?.attempts.find((a) => a.id === selected) || r?.attempts.at(-1);

function notice(text, tone = 'pending') {
  const el = $('notice');
  if (!el) return;
  el.textContent = text;
  el.dataset.tone = tone;
}
function workspaceStatus() {
  if (r?.error && r.error_details?.agent === 'agent03' &&
      r.error_details.code === 'website_authorization' && !r.inputs?.scope_digest &&
      r.inputs?.confirmed && r.inputs.url?.startsWith('https://') &&
      r.error_details.stack?.at(-1)?.file === 'backend/web_access.py') {
    return ['Previous Agent 03 attempt stopped at the access check. Run Agent 03 to recheck access. The original error remains in run history.', 'pending'];
  }
  if (r?.error) return [r.error, 'failed'];
  if (!r) return ['Local workspace · Live API ready', 'verified'];
  if (r.status === 'running') return ['Local workspace · Agent executing…', 'running'];
  if (r.status === 'failed') return ['Local workspace · Review failure details', 'failed'];
  if (r.approvals?.documents?.status !== 'approved' && r.documents?.revision > 0) {
    return ['Local workspace · Awaiting Gate 1 human approval', 'pending'];
  }
  if (r.approvals?.automation?.status !== 'approved' && r.automation?.revision > 0) {
    return ['Local workspace · Awaiting Gate 2 human approval', 'pending'];
  }
  const latest = attempt();
  if (latest?.validation?.status === 'Verified') return ['Local workspace · Reports verified', 'verified'];
  if (latest?.reports && Object.keys(latest.reports).length) return ['Local workspace · Run completed · Reports ready', 'verified'];
  if (r.status === 'completed') return ['Local workspace · Run completed', 'verified'];
  return ['Local workspace · Live API connected', 'running'];
}
function guard(fn) { return async (e) => { try { await fn(e); } catch (error) { notice(error.message, 'failed'); } }; }
function bind(id, fn, event = 'click') { $(id)?.addEventListener(event, guard(fn)); }
function on(selector, fn) { main.querySelectorAll(selector).forEach((el) => { el.onclick = guard(() => fn(el)); }); }

// ---- Topbar & Sidebar Shell ----
$('topbar').innerHTML = `
  <div class="topbar-group">
    <button type="button" class="btn btn-sm btn-ghost" id="sidebar-toggle" aria-label="Toggle sidebar" title="Collapse / expand sidebar">${icon('sidebar', 15)}</button>
    <a class="brand-pill" href="/live">
      <img src="/static/assets/branding/logo-mark.svg" alt="" width="24" height="24" />
      <span class="brand-pill-name">AEROTEST OPS</span>
      <span class="brand-pill-sub">LIVE API</span>
    </a>
    <span id="run-title">No run selected</span>
    <div class="topbar-pipeline-mini" id="topbar-mini-pipe" aria-label="Pipeline stage indicators"></div>
  </div>
  <div class="topbar-group">
    <span id="elapsed" title="Active processing &amp; approval wait time"></span>
    ${button('new', `${icon('plus', 13)} New run`, true)}
    ${button('cmd-open', `${icon('search', 13)} <span class="kbd-chip">Ctrl+K</span>`)}
    ${button('theme', `${icon('sun', 13)} Light / Dark`)}
    ${button('briefing-open', `${icon('presentation', 13)} Briefing`)}
    ${button('present', `${icon('maximize', 13)} Present`)}
    <a class="btn btn-sm" href="/showcase" title="Public Cloud Showcase &amp; Verified Artifacts">Showcase</a>
    <a class="btn btn-sm" href="/" title="Open Interactive Demo Studio">${icon('sparkles', 13)} Demo</a>
    ${document.body.dataset.cloud === 'true' ? button('cloud-logout', 'Sign out') : ''}
  </div>
`;
$('context-strip').innerHTML = '<span id="notice" role="status"></span>';

function renderSidebar() {
  const groups = [...new Set(NAV_SPEC.map((x) => x.group))];
  $('sidebar').innerHTML = groups.map((grp) => `
    <div class="nav-group-label">${esc(grp)}</div>
    ${NAV_SPEC.filter((x) => x.group === grp).map((item) => {
      let badgeHtml = '';
      if (r) {
        if (r.agents[item.key]) {
          const st = r.agents[item.key].status;
          const cls = st === 'completed' ? 'is-ok' : st === 'running' ? 'is-run' : st === 'failed' ? 'is-err' : st === 'outdated' ? 'is-warn' : '';
          badgeHtml = `<span class="nav-meta ${cls}">${esc(st.slice(0, 4))}</span>`;
        } else if (item.key === 'approvals') {
          const pending = ['documents', 'automation'].filter((k) => r.approvals[k].status !== 'approved' && r[k].revision > 0).length;
          if (pending) badgeHtml = `<span class="nav-meta is-warn">${pending}</span>`;
        } else if (item.key === 'agent06' && r.defects?.length) {
          badgeHtml = `<span class="nav-meta is-err">${r.defects.length}</span>`;
        }
      }
      return `<button type="button" class="nav-item ${route === item.key ? 'active' : ''}" data-side-nav="${item.key}" title="${esc(item.label)}">
        ${icon(item.icon, 15)}
        <span class="nav-label">${esc(item.label)}</span>
        ${badgeHtml}
      </button>`;
    }).join('')}
  `).join('');
}
renderSidebar();

$('sidebar').onclick = (e) => {
  const btn = e.target.closest('[data-side-nav]');
  if (btn) go(btn.dataset.sideNav);
};

bind('sidebar-toggle', () => { $('sidebar').classList.toggle('is-collapsed'); });
bind('theme', () => { const d = document.documentElement.dataset; d.theme = d.theme === 'light' ? 'dark' : 'light'; });
bind('present', () => (document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen()));
bind('cloud-logout', async () => {
  await api('auth/logout', 'POST', {});
  window.location.href = '/live';
});
const newRunDialog = $('new-run-dialog');
let creatingRun = false;
bind('new', () => {
  if (creatingRun || newRunDialog.open) return;
  $('new-run-form').reset();
  $('new-run-error').textContent = '';
  newRunDialog.showModal();
});
bind('new-run-cancel', () => { if (!creatingRun) newRunDialog.close(); });
newRunDialog.addEventListener('cancel', (event) => { if (creatingRun) event.preventDefault(); });
newRunDialog.addEventListener('keydown', (event) => event.stopPropagation());
bind('new-run-form', async (event) => {
  event.preventDefault();
  if (creatingRun || !newRunDialog.open || !event.target.reportValidity()) return;
  creatingRun = true;
  $('new-run-submit').disabled = $('new-run-cancel').disabled = true;
  $('new-run-name').readOnly = true;
  try {
    const { run_id } = await api('runs', 'POST', { name: $('new-run-name').value.trim() });
    newRunDialog.close();
    await openRun(run_id);
    go('agent01');
    $('prompt').focus();
  } catch (error) {
    if (!newRunDialog.open) throw error;
    $('new-run-error').textContent = error.message;
    $('new-run-name').focus();
  } finally {
    creatingRun = false;
    $('new-run-name').readOnly = false;
    $('new-run-submit').disabled = $('new-run-cancel').disabled = false;
  }
}, 'submit');

const presentation = createLivePresentation({ getRun: () => r, onNavigate: (k) => go(k) });
bind('briefing-open', () => presentation.open(centerItemsCache));

const palette = mountLiveCommandPalette({
  routes: NAV_SPEC,
  onNavigate: (k) => go(k),
  onAction: (act) => {
    if (act === 'new') $('new')?.click();
    else if (act === 'theme') $('theme')?.click();
    else if (act === 'briefing') presentation.open(centerItemsCache);
  },
});
bind('cmd-open', () => palette.open());

setInterval(() => {
  if (!r || document.hidden) return;
  const active = Object.values(r.agents).reduce((n, a) => n + a.durationMs + (a.startedAt ? Math.max(0, Date.now() - 1000 * a.startedAt) : 0), 0);
  $('elapsed').textContent = `Active ${(active / 1000).toFixed(1)}s · Waiting ${Math.round(r.waiting + (r.waiting_since ? Date.now() / 1000 - r.waiting_since : 0))}s`;
}, 1000);

function findingEvidence(d) {
  const attempt = r.attempts.find(a => a.id === d.attempt);
  const result = attempt?.results?.[d.test];
  if (!result) return '';
  const detail = result.diagnostic;
  const action = attempt.bindings?.[d.test]?.[result.step - 1];
  const peers = action ? Object.keys(attempt.results).filter(id => {
    const other = attempt.results[id];
    const step = attempt.bindings?.[id]?.[other.step - 1];
    return other.status === 'failed' && result.step === other.step &&
      step?.operation === action.operation && step?.selector === action.selector;
  }) : [];
  const reason = d.analysis?.reason || 'Historical finding. The original suggestion is unverified. Review the assertion and screenshot before classifying.';
  const fields = {
    attempt: d.attempt, test: d.test, retries: result.retry ?? 'unknown', step: result.step,
    operation: action?.operation, locator: action?.selector, related_cases: peers.length > 1 ? peers : [],
    expected: detail?.expected ?? (action?.operation?.endsWith('expect_text') ? action.value : undefined),
    observed: detail?.observed ?? 'unavailable', matches: detail?.match_count ?? 'unknown',
    timeout_ms: detail?.timeout_ms ?? (attempt.config?.timeout ? attempt.config.timeout * 1000 : undefined),
    timed_out: detail?.timed_out ?? 'unknown',
    screenshot: detail?.screenshot ?? (attempt.frames || []).find(f => f.test === d.test && f.step === result.step && !f.diagnostics)?.frame
  };
  return `<div class="finding-evidence"><p>${esc(reason)}</p>${pre(fields)}</div>`;
}

function updateMiniPipe() {
  const host = $('topbar-mini-pipe');
  if (!host) return;
  if (!r) { host.innerHTML = ''; return; }
  const keys = ['agent01', 'agent02', 'agent03', 'agent04', 'agent05', 'agent06'];
  host.innerHTML = keys.map((k, idx) => {
    const st = r.agents[k]?.status || 'idle';
    return `<button type="button" class="mini-stage-dot" data-state="${esc(st)}" data-jump="${k}" title="Agent 0${idx + 1}: ${esc(st)}"></button>`;
  }).join('');
  host.querySelectorAll('[data-jump]').forEach((b) => { b.onclick = () => go(b.dataset.jump); });
}

async function openRun(id) {
  disconnect?.(); clearTimeout(timer); timer = null; selected = null;
  mode = 'project'; thread = 'default';
  r = await api('runs/' + id + '/status');
  const refresh = (evt) => {
    if (evt?.type === 'copilot.preview' && $('ask')?.disabled && evt.at * 1000 >= Number($('ask').dataset.start)) {
      $('answer-preview').textContent = evt.payload.content;
    }
    if (timer) return;
    timer = setTimeout(async () => {
      timer = null;
      if (loading || r.run_id !== id) return;
      try {
        const previous = r;
        const fresh = await api('runs/' + id + '/status');
        if (loading || previous !== r || r.run_id !== id) return;
        const changed = r.status !== fresh.status;
        r = fresh;
        updateMiniPipe();
        if ($('repair-provenance')) $('repair-provenance').textContent = repairProvenance(r);
        if (route === 'agent04' && $('log') && r.status === 'running') {
          $('log').textContent = (attempt()?.logs || []).filter((l) => l.includes($('search-log').value)).join('\n');
          $('log').scrollTop = $('log').scrollHeight;
        }
        if (changed || (r.status === 'running' && route === 'overview')) render();
      } catch (error) { notice(error.message); }
    }, 220);
  };
  const since = Date.now();
  const unwatch = watch(id, event => {
    if (event && id === r?.run_id && event.at * 1000 >= since) notifyRunEvent(id, event);
    refresh(event);
  });
  const recovery = setInterval(() => { if (r.run_id === id && r.status === 'running') refresh(null); }, 3000);
  disconnect = () => { clearInterval(recovery); unwatch(); };
  render();
}

async function update(path, method = 'POST', data = {}) {
  loading = true;
  try {
    const id = r.run_id;
    const result = await api(base() + path, method, data);
    if (id !== r.run_id) return;
    r = result; selected = null; render(); notice('Saved · ' + r.status, 'verified');
  } catch (error) {
    if (path === 'defects/jira-submit') {
      const saved = await api(base() + 'status');
      if (saved.run_id === r.run_id) { r = saved; render(); }
    }
    throw error;
  } finally { loading = false; }
}

function go(key) {
  if (key !== 'explorer' && location.hash.startsWith('#records?')) history.pushState(null, '', location.pathname);
  route = key;
  clearTimeout(playback);
  playback = null;
  render();
  main.scrollTop = 0;
}

function graph() {
  return `
    <div class="row" style="justify-content:space-between;margin-top:0;">
      <span class="muted-note">Click any agent node or approval checkpoint to open its workspace.</span>
      <div class="row" style="margin:0;">
        <button type="button" class="btn btn-sm" id="ov-zoom-out" title="Zoom out">${icon('zoomOut', 12)}</button>
        <button type="button" class="btn btn-sm" id="ov-zoom-fit">Fit</button>
        <button type="button" class="btn btn-sm" id="ov-zoom-in" title="Zoom in">${icon('zoomIn', 12)}</button>
      </div>
    </div>
    <div class="graph-live" id="live-graph-stage">${renderOrchestrationGraphSvg({ ...r, ui: { selectedGraphNode: route } }, { zoom: graphZoom })}</div>
  `;
}

function approval(key) {
  const obj = r[key];
  const st = r.approvals[key].status;
  const covered = new Set((r.documents.body?.cases || []).map(c => c.requirement));
  const missing = key === 'documents' ? (r.story.body?.acceptance || []).filter(c => !covered.has(c)) : [];
  const unresolved = key === 'documents' && st !== 'approved'
    ? (r.documents.body?.cases || []).filter(c => needsAssertionReview(uiDraft(c, !!r.dataset_links?.[c.id]))).map(c => c.id)
    : [];
  const clarification = unresolved.length && route !== 'agent02'
    ? `<p role="alert">Open Agent 02 to review assertion fields for ${esc(unresolved.join(', '))}.</p>` : '';
  const coverageNotice = missing.length ? `<p role="status">Uncovered acceptance criteria:</p><ul>${missing.map(c => `<li>${esc(c)}</li>`).join('')}</ul>` : '';
  return box(
    key === 'documents' ? 'Gate 1 · Test Design Documents' : 'Gate 2 · Automation Engineering',
    row(
      `<span class="kbd-chip">Revision ${obj.revision}</span>`,
      pill(st),
      button('review-' + key, `${icon('eye', 12)} Review`),
      obj.revision ? (missing.length || clarification ? '' : button('approve-' + key, `${icon('check', 12)} Approve revision`, true)) + button('reject-' + key, `${icon('x', 12)} Reject`, false, 'btn-danger') : ''
    ) + clarification + coverageNotice + `<details><summary style="cursor:pointer;font-size:11.5px;color:var(--text-muted);font-family:var(--font-mono);">Revision digest</summary>${pre(obj.hash)}</details>`,
    pill(st),
    'shieldCheck'
  );
}

function overviewKpis() {
  const cases = r.documents.body?.cases || [];
  const reqs = r.story.body?.acceptance || [];
  const latest = attempt();
  const passRate = latest?.metrics?.pass_rate != null ? `${(100 * latest.metrics.pass_rate).toFixed(1)}%` : '—';
  const totalTok = (r.usage || []).reduce((n, x) => n + (x.total || 0), 0);
  const g1 = r.approvals.documents.status;
  const g2 = r.approvals.automation.status;
  return `
    <div class="live-kpi-grid">
      <button type="button" class="live-kpi-tile" data-kpi-go="agent02">
        <span class="live-kpi-label"><span>Designed Cases</span>${icon('table', 13)}</span>
        <span class="live-kpi-val">${cases.length}</span>
        <span class="live-kpi-sub">${reqs.length} acceptance criteria · Rev ${r.documents.revision}</span>
      </button>
      <button type="button" class="live-kpi-tile" data-kpi-go="agent05">
        <span class="live-kpi-label"><span>Latest Pass Rate</span>${icon('chart', 13)}</span>
        <span class="live-kpi-val">${passRate}</span>
        <span class="live-kpi-sub">${r.attempts.length} attempt${r.attempts.length === 1 ? '' : 's'} recorded</span>
      </button>
      <button type="button" class="live-kpi-tile" data-kpi-go="agent06">
        <span class="live-kpi-label"><span>Defect Findings</span>${icon('bug', 13)}</span>
        <span class="live-kpi-val">${r.defects.length}</span>
        <span class="live-kpi-sub">${r.defects.filter((d) => d.issue).length} linked in Jira</span>
      </button>
      <button type="button" class="live-kpi-tile" data-kpi-go="tokens">
        <span class="live-kpi-label"><span>Measured Tokens</span>${icon('cpu', 13)}</span>
        <span class="live-kpi-val">${totalTok.toLocaleString()}</span>
        <span class="live-kpi-sub">${r.usage.length} provider call${r.usage.length === 1 ? '' : 's'}</span>
      </button>
      <button type="button" class="live-kpi-tile" data-kpi-go="approvals">
        <span class="live-kpi-label"><span>Human Gates</span>${icon('shieldCheck', 13)}</span>
        <span class="live-kpi-val" style="font-size:1.05rem;">${esc(g1)} / ${esc(g2)}</span>
        <span class="live-kpi-sub">Gate 1 (Docs) · Gate 2 (Code)</span>
      </button>
    </div>
  `;
}

function companionEvidenceCard() {
  const items = r?.mobile_companion_evidence || [];
  if (!items.length) return '';
  return box(
    'Zero-Debugging Mobile Companion Evidence',
    `<p class="muted-note">Accepted synthetic notification verification records from the standalone Android Companion (clearly separated from live wireless ADB execution and SMTP acceptance).</p>` +
    items.map((ev) => `
      <div class="row" style="justify-content:space-between;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);margin-top:6px;">
        <div>
          <strong>${esc(ev.test_id || ev.id)}</strong> · <code>${esc(ev.marker)}</code> · ${pill(ev.status, ev.status === 'passed' ? 'verified' : 'failed')}
          ${pill(ev.verification_origin === 'offline_imported_device_evidence' ? 'Offline Imported Device Evidence' : 'Live Companion Push', 'active')}
          ${ev.signature_status === 'verified' ? pill('ECDSA Signed', 'verified') : pill(ev.signature_status || 'Unsigned', 'idle')}<br>
          <small class="muted-note">${esc(ev.device_name || ev.device_id)} · ${esc(ev.source_package)} · ${ev.delivery_latency_ms != null ? `Latency ${ev.delivery_latency_ms} ms` : (ev.clock_consistent === false ? 'Latency withheld (clock skew)' : 'Latency n/a')}${ev.failure_reason ? ' · ' + esc(ev.failure_reason) : ''}</small>
        </div>
        <a class="btn btn-sm" href="/api/mobile/companion/evidence/${encodeURIComponent(ev.id)}/report" target="_blank" rel="noopener">JSON report</a>
      </div>`).join(''),
    pill(`${items.length} Record${items.length === 1 ? '' : 's'}`, 'verified'),
    'mobile'
  );
}

function studio() {
  const a = attempt(), cfg = r?.config || {};
  return '<div id="live-studio"></div>' +
    box('Execution settings &amp; rerun controls',
      row(
        `<label>Browser <select id="browser">${options(['chromium', 'firefox', 'webkit'], cfg.browser)}</select></label>`,
        `<label>Viewport <select id="preset">${options(['desktop', 'tablet', 'mobile'], cfg.preset)}</select></label>`,
        `<label>Screenshots <select id="shots">${options(['steps', 'failures', 'off'], cfg.screenshots)}</select></label>`,
        `<label style="display:inline-flex;align-items:center;gap:6px;"><input id="headless" type="checkbox" ${cfg.headless === false ? '' : 'checked'}> Headless</label>`,
        `<label>Timeout (s) <input id="timeout" type="number" min="1" max="60" value="${cfg.timeout || 5}" style="width:72px;"></label>`,
        `<label>Retries <input id="retry" type="number" min="0" max="2" value="${cfg.retries || 0}" style="width:64px;"></label>`
      ) +
      row(
        ...['priority', 'severity', 'suite', 'technique', 'test_ids'].map((k) => `<input id="${k}" placeholder="${k} · comma list" value="${esc(cfg[k]?.join(',') || '')}" style="min-width:130px;">`),
        button('configure', `${icon('check', 12)} Save filters`, true),
        button('save-preset', 'Save preset'),
        '<select id="exec-presets" aria-label="Execution presets"></select>',
        button('use-preset', 'Apply preset'),
        ...['all', 'failed', 'skipped', 'unfinished', 'selected'].map((k) => button('rerun-' + k, 'Rerun ' + k)),
        button('open-mobile-studio', `${icon('mobile', 12)} Mobile Companion &amp; Android Studio`)
      ),
      pill(cfg.browser || 'chromium', 'active'),
      'sliders'
    ) +
    box('Recorded Replay · ' + (a ? esc(a.status) : 'No attempt'),
      row(
        `<select id="attempt">${(r?.attempts || []).map((t, i) => `<option value="${t.id}" ${a?.id === t.id ? 'selected' : ''}>Attempt ${i + 1} · Rev ${t.revision}</option>`).join('')}</select>`,
        button('play', `${icon('play', 12)} Play / pause`, true),
        '<select id="speed" aria-label="Playback speed"><option>1</option><option>2</option><option>4</option></select>',
        '<input type="range" id="scrub" min="0" value="0" style="flex:1;min-width:160px;accent-color:var(--accent-teal);"><span id="step" class="kbd-chip"></span>',
        button('full', `${icon('maximize', 12)} Fullscreen`)
      ) +
      `<div class="split">
        <div>
          <canvas id="integrated-browser-canvas" width="1280" height="720"></canvas>
          <div class="row" id="frame-link" style="margin-top:8px;"></div>
          <details><summary style="cursor:pointer;font-size:12px;color:var(--text-secondary);">Recorded diagnostics and output</summary><pre id="replay-details" style="max-height:22rem;overflow:auto"></pre></details>
        </div>
        <div class="log-live">${pre(a?.results || {})}</div>
      </div>`,
      a ? pill(a.status) : pill('idle'),
      'eye'
    ) +
    box('Runner output · ' + (a?.exit_code != null ? 'exit ' + a.exit_code : 'read only'),
      row('<input id="search-log" type="search" placeholder="Filter output" style="min-width:220px;">', button('copy-log', `${icon('copy', 12)} Copy`), a ? link('reports/log?attempt=' + a.id, 'Download log') : '') +
      '<pre class="log-live" id="log"></pre>',
      a?.exit_code != null ? pill('exit ' + a.exit_code, a.exit_code === 0 ? 'verified' : 'failed') : pill('read only', 'idle'),
      'terminal'
    ) +
    box('DevTools · observed elements and network status',
      `<details><summary style="cursor:pointer;font-size:12.5px;">DOM at generation</summary>${pre(r?.automation.body?.dom || [])}</details>${pre(a?.activity || [])}`,
      '',
      'inspect'
    ) + companionEvidenceCard();
}

function reportPanel(a, i) {
  const pct = (x) => (x == null ? '—' : (100 * x).toFixed(1) + '%');
  const m = a.metrics || {};
  const counts = m.counts || { passed: 0, failed: 0, skipped: 0, blocked: 0, cancelled: 0 };
  const files = Object.keys(a.reports || { log: true });
  const links = files.concat('bundle.zip').map((k) => link('reports/' + k + '?attempt=' + a.id, k));
  const viewers = files.filter((k) => k !== 'log').map((k) =>
    `<details style="margin-top:10px;"><summary style="cursor:pointer;font-weight:600;">Preview ${esc(k)}</summary><iframe loading="lazy" title="${esc(k)} report" sandbox="allow-scripts"
      style="width:100%;height:65vh;background:white;border-radius:8px;border:1px solid var(--border-subtle);margin-top:8px;" src="/api/${base()}reports/${k}?attempt=${a.id}&amp;preview=1"></iframe></details>`);

  const donutHtml = renderDonutChart({
    segments: [
      { label: 'Passed', value: counts.passed || 0, color: 'var(--accent-emerald)' },
      { label: 'Failed', value: counts.failed || 0, color: 'var(--accent-rose)' },
      { label: 'Skipped', value: counts.skipped || 0, color: 'var(--accent-amber)' },
      { label: 'Blocked', value: (counts.blocked || 0) + (counts.cancelled || 0), color: 'var(--text-muted)' },
    ],
    centerLabel: pct(m.pass_rate),
    centerSub: 'PASS RATE',
    size: 148,
  });

  return box(
    'Attempt ' + (i + 1) + ' · ' + (m.full_suite ? 'Full suite' : 'Selection or unreported') + ' · ' + esc(a.status),
    `<div class="split">
      <div>
        ${a.reports ? `<div class="row"><button type="button" class="btn btn-sm btn-primary" data-verify="${a.id}">${icon('shieldCheck', 12)} Verify report</button><button type="button" class="btn btn-sm" data-indep-run="${a.id}">Run Independent Local Check (SQLite + JUnit)</button><button type="button" class="btn btn-sm" data-indep-cmp="${a.id}">Compare Independent Sources</button>${a.validation?.status ? pill(a.validation.status) : pill('Unchecked', 'idle')}</div><pre id="indep-out-${a.id}" hidden></pre>` + pre(a.validation || 'Unchecked') : ''}
        ${a.assisted ? `<div class="row">${pill('Manual handover recorded', 'warning')}</div>` : ''}
        ${row(
          `<span class="kbd-chip">Requirements designed ${pct(m.design_coverage)}</span>`,
          `<span class="kbd-chip">Requirements exercised ${pct(m.executed_requirements)}</span>`,
          `<span class="kbd-chip">Cases executed ${pct(m.execution_coverage)}</span>`,
          `<span class="kbd-chip">Attempt pass rate ${pct(m.pass_rate)}</span>`,
          `<span class="kbd-chip">Full suite pass rate ${pct(m.full_suite_pass_rate)}</span>`
        )}
        ${metrics(r, a)}
      </div>
      <div style="display:flex;align-items:center;justify-content:center;padding:8px;">${donutHtml}</div>
    </div>` +
    (a.notification ? box('Android assertion', pre(a.notification) + (a.notification.frame ? link('attempts/' + a.id + '/evidence/' + a.notification.test, 'App view') : ''), pill('Android', 'active'), 'mobile') : '') +
    (i && r.attempts[i - 1]?.metrics ? row(
      'Previous attempt pass rate ' + pct(r.attempts[i - 1].metrics.pass_rate),
      'Previous duration ' + r.attempts[i - 1].metrics.duration.toFixed(2) + ' s',
      'Same selection ' + (JSON.stringify(r.attempts[i - 1].config.selected) === JSON.stringify(a.config.selected) ? 'yes' : 'no')
    ) : '') +
    row(...links) +
    (a.report_errors ? pre(a.report_errors) : '') +
    viewers.join('') +
    '<details style="margin-top:8px;"><summary style="cursor:pointer;font-size:12.5px;">Breakdowns and test outcomes</summary>' + pre(m) + pre(a.results) + '</details>',
    pill(a.status),
    'chart'
  );
}

function content() {
  if (route === 'agent04') return studio();
  if (route === 'center') {
    return box(
      'Integration Center',
      `<p class="muted-note">Settings come from the local host. Use <code>Configure.ps1</code> before startup and restart to apply changes. Connection tests are read-only and scoped to each displayed capability. Results reset on restart.</p>
       <div class="row" style="justify-content:space-between;">
         <div class="filter-pill-row" id="center-filters">
           ${['All', 'Verified', 'Connected', 'Configured', 'Unconfigured', 'Failed', 'Unavailable'].map((f) => `<button type="button" class="filter-pill ${centerFilter === f ? 'is-active' : ''}" data-center-filter="${f}">${f}</button>`).join('')}
         </div>
         ${button('reload-center', `${icon('refresh', 12)} Refresh settings`, true)}
       </div>
       <div id="center-summary" class="row"></div>
       <div id="connection-list" class="live-center-grid" aria-live="polite">Loading settings...</div>
       <div id="center-optional-adapters" style="margin-top:16px;"></div>`,
      pill('Host Scoped', 'active'),
      'sliders'
    );
  }
  if (route === 'doctor') {
    return box(
      'Host &amp; Environment Diagnostics',
      `<p class="muted-note">Live read-only verification of local runtimes, browser engines, Java/Maven reporting tools, and configured integration boundaries.</p>
       ${row(button('probe', `${icon('activity', 13)} Probe local host`, true))}
       <div id="checks"></div>`,
      pill('Diagnostics', 'active'),
      'activity'
    );
  }
  if (route === 'history') return box('Persistent Runs', '<div id="runs"></div>', pill('SQLite Store', 'active'), 'history');
  if (route === 'websites') {
    return box(
      'Local Encrypted Credential Vault',
      `<p class="muted-note">Store secure login credentials encrypted at rest via Windows DPAPI + Fernet. Secrets are never saved in browser storage or shown in plaintext. You do not need to visit this page before running Agent 01 or Agent 02.</p>
      <div class="row" id="vault-status-bar"><span id="vault-status-text" class="muted-note">Checking vault status...</span>${button('init-dpapi-vault', `${icon('lock', 12)} Initialize Local Windows DPAPI Vault`)}</div>` +
      row('<select id="profile" aria-label="Website"></select>', '<input id="credential" placeholder="Credential label">', '<input id="vault-account" type="password" autocomplete="off" placeholder="Optional test username"><input id="secret" type="password" autocomplete="off" placeholder="Secret value">', button('vault', `${icon('lock', 12)} Store`, true)) +
      '<div id="vault-list"></div>',
      pill('Fernet + DPAPI', 'verified'),
      'lock'
    ) + box(
      'Website History (Previously Used URLs)',
      `<p class="muted-note">URLs entered in Agent 01 are automatically validated, normalized, and tracked here for credential binding and quick reuse.</p>
      <div id="website-history"></div>`,
      pill('Automatic', 'active'),
      'globe'
    ) + box(
      'Advanced Authorization Settings (Optional · Restricted Environments)',
      `<details id="advanced-scope-settings" ${advancedScopesOpen ? 'open' : ''}>
        <summary style="cursor:pointer;font-weight:600;">Expand advanced owner-scope signing, export/import &amp; host allowlist</summary>
        <div style="margin-top:12px;">
          <div id="website-scopes"></div>
          <hr style="border:0;border-top:1px solid var(--border-hairline);margin:14px 0;">
          <h3 style="margin:0 0 8px 0;">Host Allowlist Profiles</h3>
          ${row('<input id="site" placeholder="Profile name">', '<input id="url" type="url" placeholder="Allowlisted URL">', button('add-site', `${icon('plus', 12)} Add website`, true))}
          <div id="profiles"></div>
        </div>
      </details>`,
      pill('Optional', 'idle'),
      'shieldCheck'
    );
  }
  if (!r) {
    return box(
      'Start a Live Testing Run',
      `<p class="muted-note">Choose <strong>New run</strong> in the top bar to enter natural-language requirements, connect Jira, or upload documents — or open an existing run from <strong>Run History</strong>. Enter a permitted URL directly. Advanced access is optional for public inspection.</p>`,
      pill('Ready', 'active'),
      'workflow'
    );
  }
  const tools = workbench(r, route);
  if (tools !== undefined) return tools;
  const input = r.inputs;

  switch (route) {
    case 'overview':
      return overviewKpis() +
        box(
          'Six-Agent Orchestration Pipeline',
          graph() +
          row(
            button('pipeline', `${icon('play', 13)} Run pipeline`, true),
            button('resume', `${icon('skipForward', 12)} Resume`),
            button('pause', `${icon('pause', 12)} Pause after stage`),
            button('cancel', `${icon('stop', 12)} Cancel`, false, 'btn-danger')
          ) +
          `<div class="agent-chip-grid">${Object.entries(r.agents).map(([k, v]) => `
            <button type="button" class="agent-chip-btn" id="open-${k}">
              <span>${esc(k)} · ${esc(v.status)}</span>
              ${pill(v.status)}
            </button>
          `).join('')}</div>`,
          pill(r.status),
          'workflow'
        ) +
        `<div class="split">${approval('documents')}${approval('automation')}</div>` +
        box('Pipeline Incidents', (r.incidents || []).length ? pre(r.incidents) : '<p class="muted-note">No incidents reported in this run.</p>', pill(`${(r.incidents || []).length} events`, (r.incidents || []).length ? 'warning' : 'verified'), 'alert');

    case 'agent01':
      return box(
        'Source &amp; Target Environment',
        row(
          `<label>Mode <select id="source">${options(['prompt', 'jira', 'upload'], input.source_mode)}</select></label>`,
          `<label>Engine <select id="engine">${options(['python', 'java', 'java-cucumber'], input.java_bdd ? 'java-cucumber' : input.engine)}</select></label>`,
          `<label style="flex:1;min-width:260px;">Target URL <input id="url" type="url" list="recent-urls" placeholder="https://www.air.irctc.co.in/ or http://localhost:5105/" value="${esc(input.url || '')}" style="width:100%;"></label><datalist id="recent-urls"></datalist>`,
          `<label>Recent (optional) <select id="run-profile" data-previous="${esc(input.scope_digest || '')}"><option value="">Direct URL</option>${input.website_id ? `<option value="${esc(input.website_id)}" selected>Saved website</option>` : ''}</select></label>`
        ) +
        row(
          `<label style="display:inline-flex;align-items:center;gap:6px;"><input id="confirm-url" type="checkbox" ${input.confirmed ? 'checked' : ''}> I confirm permission to inspect and run automated tests against this target within allowed policy</label>`
        ) +
        '<div id="scope-review" class="muted-note" style="white-space:pre-wrap;overflow-wrap:anywhere;margin:4px 0 8px 0;"></div>' +
        '<p class="muted-note">Enter any supported HTTP (localhost/127.0.0.1) or HTTPS target URL directly — no manual website registration is required for Agent 01 or Agent 02. Changing the target URL resets downstream approvals.</p>'+
        '<div class="row"><select id="workflow-example" aria-label="Workflow draft"><option value="">Choose a planning example</option><option>IRCTC Air one-way</option><option>IRCTC Air round trip</option><option>Flipkart search and filtering</option><option>Amazon India search and navigation</option><option>Authorized local synthetic login</option></select>'+button('apply-example','Load prompt only')+'</div>'+
        `<textarea id="prompt" placeholder="Describe testing requirements, user flows, edge cases, and expected outcomes...">${esc(input.prompt)}</textarea>
         <div class="row" style="margin:6px 0;"><div id="validator" class="muted-note" style="color:var(--accent-amber);font-weight:500;"></div><button type="button" class="btn btn-sm btn-ghost" id="apply-detected-url" hidden>Apply detected URL</button></div>` +
        row(
          button('safe', `${icon('shieldCheck', 12)} Use safe rewrite`),
          button('inputs', `${icon('check', 12)} Save inputs`, true),
          '<input id="source-file" type="file" accept=".json,.txt,.csv,.xls,.xlsx">',
          button('upload', `${icon('upload', 12)} Import source`)
        ) +
        row(
          button('jira-test', 'Test Jira'),
          button('jira', 'Jira projects'),
          '<select id="projects" aria-label="Jira projects"></select>',
          '<input id="query" placeholder="Search by story key">',
          '<select id="jira-transport" aria-label="Jira story discovery"><option value="rest">Jira REST</option><option value="mcp">Jira MCP (read only)</option></select>',
          button('find', `${icon('search', 12)} Find stories`),
          '<select id="issues" aria-label="Jira stories"></select>',
          button('local-review','Review selected story locally'),
          '<pre id="local-story" style="white-space:pre-wrap;max-height:320px;overflow:auto" hidden></pre>',
          input.source_mode === 'jira' && input.issue ? button('jira-consent', `Authorize saved story ${esc(input.issue)} for AI`) : '',
          r.jira_consent ? button('jira-revoke', 'Revoke Jira AI consent') : ''
        ) +
        (r.original ? `<details><summary style="cursor:pointer;font-size:12px;color:var(--text-muted);">Original source snapshot</summary>${pre(r.original)}</details>` : pre(r.original)),
        pill(input.engine || 'python', 'active'),
        'story'
      ) + box(
        'Structured User Story · revision ' + r.story.revision,
        area('story', r.story.body || {}) + row(button('save-story', `${icon('check', 12)} Save story`, true)),
        pill('Rev ' + r.story.revision, 'active'),
        'file'
      );

    case 'agent02':
      return box(
        'Test Cases · revision ' + r.documents.revision,
        row(
          ...['json', 'csv', 'xls', 'xlsx'].map((k) => link('documents/export?format=' + k, k.toUpperCase())),
          '<input type="file" id="cases">',
          button('import', `${icon('upload', 12)} Import cases`)
        ) +
        '<p>Describe the intended outcome in Business expectation. Choose an assertion type and describe the observable target without selectors. Add checks in execution order. Saved names apply within one case. Range bounds are inclusive. Sorting needs at least two results. Evidence requires per-step screenshots and a non-private scope.</p><div id="case-grid"></div>' +
        '<details style="margin-top:12px;"><summary style="cursor:pointer;font-weight:600;">JSON source</summary>' + area('documents', r.documents.body || { cases: [] }) + '</details>' +
        row(button('save-doc', `${icon('check', 12)} Save cases`, true), button('versions', `${icon('history', 12)} Revision history`)) +
        '<div id="history"></div>',
        pill('Rev ' + r.documents.revision, 'active'),
        'table'
      ) + approval('documents');

    case 'agent03':
      return box(
        'Automation Engineering · revision ' + r.automation.revision,
        row(
          `<select id="files" aria-label="Automation file">${options(Object.keys(r.automation.body?.files || {}), 'bindings.json')}</select>`,
          button('copy', `${icon('copy', 12)} Copy`),
          button('validate', `${icon('shieldCheck', 12)} Validate`),
          link('automation/download.zip', 'Project ZIP')
        ) +
        '<p class="muted-note">Edit <code>bindings.json</code> to regenerate the runner. Optional per-case <code>only_browsers</code> lists reviewed applicable browsers; other browsers report a native skip. Generated files are read-only. If present, review <code>owner-scope.json</code> (allowed paths, methods, resources and any vault reference) before Gate 2. Reapprove each edit.</p>' +
        '<div id="steps" class="row"></div>' +
        '<textarea id="code" style="min-height:360px"></textarea>' +
        row(button('save-code', `${icon('check', 12)} Save bindings`, true), button('versions', `${icon('history', 12)} Revision history`)) +
        '<div id="history"></div>',
        pill('Rev ' + r.automation.revision, 'active'),
        'code'
      ) + approval('automation');

    case 'agent05':
      return companionEvidenceCard() + (r.attempts.map(reportPanel).reverse().join('') || box('Reports &amp; Analytics', '<p class="muted-note">No attempts yet. Execute approved automation in Agent 04 to generate Log, ExtentReports, and Allure artifacts.</p>', pill('No attempts', 'idle'), 'chart'));

    case 'agent06':
      return (r.incidents || []).map((i) => box('Pipeline incident · not a product defect',
        `<p>${esc(i.error)}</p><p>Review the diagnostic, reconcile any side effects, and verify current approvals before a manual retry. No automatic recovery or Jira submission.</p>`,
        pill(i.diagnostic?.agent || 'Pipeline', 'warning'), 'alert')).join('') + r.defects.map((d) => box(
        esc(d.title),
        `<div class="row" style="margin-top:0;">
          ${pill(d.category, d.category === 'False positive' ? 'idle' : 'failed')}
          ${pill(d.priority, 'warning')}
          ${pill(d.severity, 'warning')}
          ${d.issue ? pill('Jira ' + d.issue, 'verified') : d.pending ? pill('Submission Pending', 'pending') : pill('Local Triage', 'active')}
        </div>` +
        `${findingEvidence(d)}<details ${d.analysis ? 'open' : ''}><summary style="cursor:pointer;font-size:12px;color:var(--text-muted);">Defect evidence record</summary>${pre(d)}</details>` +
        row(
          `<select id="category-${d.id}">${options(['Product defect', 'Automation defect', 'Locator failure', 'Environmental failure', 'Data issue', 'Flaky test', 'False positive', 'Uncertain finding'], d.category)}</select>`,
          `<select id="priority-${d.id}">${options(['P0', 'P1', 'P2', 'P3', 'P4'], d.priority)}</select>`,
          `<select id="severity-${d.id}">${options(['S1', 'S2', 'S3', 'S4', 'S5'], d.severity)}</select>`,
          `<textarea placeholder="Review notes" id="notes-${d.id}" style="min-height:76px;">${esc(d.notes || '')}</textarea>`,
          ...((r.attempts.find((a) => a.id === d.attempt)?.frames || []).filter((f) => f.test === d.test).map((f) => link('attempts/' + d.attempt + '/evidence/' + d.test + '?frame=' + encodeURIComponent(f.frame), 'Step ' + f.step))),
          button('triage-' + d.id, `${icon('check', 12)} Save triage`, true),
          d.issue ? `<span class="status-pill" data-tone="verified">${esc(d.issue)}</span>` : d.pending ? button('resolve-' + d.id, 'Check Jira status') : button('submit-' + d.id, `${icon('external', 12)} Create Jira issue`)
        ),
        pill(d.test || 'Finding', 'failed'),
        'bug'
      )).join('') || box('BugHunter Findings', '<p class="muted-note">No findings recorded for this run.</p>', pill('Clean', 'verified'), 'bug');

    case 'approvals':
      return `<div class="split">${approval('documents')}${approval('automation')}</div>`;

    case 'trace':
      return (r.story.body?.acceptance || []).map((req, idx) => {
        const linked = (r.documents.body?.cases || []).filter((c) => c.requirement === req).map((c) => ({
          scenario: c.scenario,
          test: c.id,
          attempts: r.attempts.filter((a) => a.results[c.id]).map((a) => ({ id: a.id, result: a.results[c.id].status, revision: a.revision })),
          findings: r.defects.filter((d) => d.test === c.id).map((d) => d.issue || d.category),
        }));
        return box(
          esc(req),
          (linked.length ? `<div class="row">${linked.map((x) => pill(`${x.test}: ${x.attempts.at(-1)?.result || 'unrun'}`, toneFor(x.attempts.at(-1)?.result || 'idle'))).join('')}</div>` : '') + pre(linked),
          pill(`REQ-0${idx + 1} · ${linked.length} cases`, linked.length ? 'verified' : 'warning'),
          'gitBranch'
        );
      }).join('') || box('Traceability Explorer', '<p class="muted-note">No story acceptance criteria yet.</p>', pill('Empty', 'idle'), 'gitBranch');

    case 'tokens': {
      const total = r.usage.reduce((n, x) => n + x.total, 0);
      const waitSec = Math.round(r.waiting + (r.waiting_since ? Date.now() / 1000 - r.waiting_since : 0));
      const retries = r.usage.reduce((n, v) => n + v.retry, 0);
      const repairTok = r.usage.filter((v) => v.agent === 'repair').reduce((n, v) => n + v.total, 0);
      const costStr = r.usage.length && r.usage.every((v) => Number.isFinite(v.estimated_usd))
        ? 'Estimated $' + r.usage.reduce((n, v) => n + v.estimated_usd, 0).toFixed(6)
        : 'Cost unavailable';
      const byAgent = {};
      for (const u of r.usage) { byAgent[u.agent || 'other'] = (byAgent[u.agent || 'other'] || 0) + (u.total || 0); }
      const chartHtml = Object.keys(byAgent).length
        ? renderBarChart({
            items: Object.entries(byAgent).map(([k, v]) => ({ label: k, shortLabel: k.slice(0, 8), value: v, color: 'var(--accent-teal)' })),
            height: 185,
          })
        : '<p class="muted-note">No measured token records reported for this run yet.</p>';

      return box(
        total + ' measured tokens',
        `<div class="live-kpi-grid">
          <div class="live-kpi-tile" style="cursor:default;"><span class="live-kpi-label">Total Measured</span><span class="live-kpi-val">${total.toLocaleString()}</span><span class="live-kpi-sub">${esc(costStr)}</span></div>
          <div class="live-kpi-tile" style="cursor:default;"><span class="live-kpi-label">Approval Wait</span><span class="live-kpi-val">${waitSec}s</span><span class="live-kpi-sub">Human governance pause</span></div>
          <div class="live-kpi-tile" style="cursor:default;"><span class="live-kpi-label">Provider Retries</span><span class="live-kpi-val">${retries}</span><span class="live-kpi-sub">Transient retries</span></div>
          <div class="live-kpi-tile" style="cursor:default;"><span class="live-kpi-label">Repair Tokens</span><span class="live-kpi-val">${repairTok.toLocaleString()}</span><span class="live-kpi-sub">AI Repair diagnostics</span></div>
        </div>` +
        row('Approval waiting time ' + waitSec + ' s', 'Provider retries ' + retries, 'Repair tokens ' + repairTok, costStr) +
        chartHtml +
        `<details style="margin-top:10px;"><summary style="cursor:pointer;font-size:12.5px;">Usage ledger &amp; per-agent timings</summary>${pre(r.usage)}${pre(r.agents)}</details>`,
        pill(costStr, r.usage.length ? 'active' : 'idle'),
        'cpu'
      ) + box('Attempt Comparison', pre(r.attempts.map((a) => ({ attempt: a.id, revision: a.revision, results: a.metrics?.counts, seconds: a.metrics?.duration, retries: a.trials?.filter((t) => t.retry > 0) }))), pill(`${r.attempts.length} attempts`, 'active'), 'history');
    }
  }
}

function render() {
  unmountStudio();
  clearInterval(playback);
  playback = null;
  renderSidebar();
  updateMiniPipe();
  $('run-title').textContent = r ? r.name + ' · ' + r.status : 'No run selected';
  const [statusText, statusTone] = workspaceStatus();
  notice(statusText, statusTone);
  const agent = r?.agents[route];
  const currentSpec = NAV_SPEC.find((x) => x.key === route);
  main.innerHTML = `
    <div class="live-page-head">
      <div>
        <div class="live-page-kicker">${esc(currentSpec?.group || 'Workspace')}</div>
        <h1>${esc(names[route])}</h1>
      </div>
      <div class="row" style="margin:0;">
        ${agent ? pill(agent.status) + button('run', `${icon('play', 12)} ${agent.status === 'failed' ? 'Retry agent' : 'Run agent'}`, true) + button('cancel', `${icon('stop', 12)} Cancel`, false, 'btn-danger') : ''}
      </div>
    </div>
  ` + content() + extra(r, route);

  $('assistant')?.remove();
  if (r) {
    document.body.insertAdjacentHTML('beforeend', `
      <details class="card-live ${assistantDocked ? 'is-docked' : ''}" id="assistant">
        <summary>${icon('sparkles', 14)} <span>AI Copilot &amp; Repair</span></summary>
        <div class="row" style="margin-top:10px;">
          <select id="mode" aria-label="Chat mode">${options(['project', 'general'], mode)}</select>
          <select id="thread" aria-label="Conversation thread">${options([...new Set(['default', thread, ...r.chat.filter((c) => (c.mode || 'project') === mode).map((c) => c.thread || 'default')])], thread)}</select>
          ${button('fresh', `${icon('plus', 12)} New conversation`)}
          ${button('export-chat', `${icon('download', 12)} Export conversation`)}
          <button type="button" class="btn btn-sm" id="assistant-dock-toggle" title="Toggle right dock">${icon('panelRight', 12)} ${assistantDocked ? 'Float' : 'Dock'}</button>
        </div>
        <div class="row" style="gap:6px;">
          ${mode === 'project'
            ? chips.map((k) => `<label style="display:inline-flex;align-items:center;gap:4px;padding:3px 7px;border-radius:999px;background:var(--bg-elevated);border:1px solid var(--border-subtle);font-size:11px;cursor:pointer;"><input type="checkbox" data-chip="${k}" ${chosen.has(k) ? 'checked' : ''}>${k}</label>`).join('')
            : '<span class="muted-note">General conversation without project context</span>'}
        </div>
        <div>
          ${conversation().map((c) => `<div class="copilot-msg is-user"><strong>${esc(c.question)}</strong></div><div class="copilot-msg">${renderSafeMarkdown(c.content)}</div>`).join('')}
        </div>
        <pre id="answer-preview" aria-live="polite" style="min-height:0;"></pre>
        <textarea id="question" placeholder="Ask about this run, agents, logs, or testing strategy..." style="min-height:76px;"></textarea>
        <section aria-label="Repair failure provenance"><strong>Repair failure provenance</strong><pre id="repair-provenance"></pre></section>
        ${row(button('ask',  `${icon('send', 12)} Ask`, true), button('repair', `${icon('wrench', 12)} Suggest locator repair`))}
        ${r.repairs.map((p) => `<div class="copilot-msg">${pre(p)}${p.status === 'pending' ? row(button('accept-' + p.id, 'Apply', true), button('decline-' + p.id, 'Reject', false, 'btn-danger')) : ''}</div>`).join('')}
      </details>
    `);
    $('repair-provenance').textContent = repairProvenance(r);
  }
  wire();
}

function wire() {
  wireTools(r, route, update, guard);
  bind('pipeline', () => update('pipeline/run'));
  bind('run', () => update('agents/' + route + '/run'));
  for (const key of ['pause', 'cancel']) bind(key, async () => { await api(base() + key, 'POST'); notice(key + ' requested'); });
  bind('resume', () => update('resume'));
  on('[data-kpi-go]', (el) => go(el.dataset.kpiGo));

  if (route === 'overview') {
    const activateNode = (event) => {
      const node = event.target.closest('[data-graph-node]');
      if (!node) return;
      if (event.type === 'keydown') {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        event.preventDefault();
        if (event.repeat) return;
      }
      go(({ gate1: 'agent02', gate2: 'agent03' })[node.dataset.graphNode] || node.dataset.graphNode);
    };
    bind('live-graph-stage', activateNode);
    bind('live-graph-stage', activateNode, 'keydown');
    const redrawGraph = () => {
      const stage = $('live-graph-stage');
      if (stage) stage.innerHTML = renderOrchestrationGraphSvg({ ...r, ui: { selectedGraphNode: route } }, { zoom: graphZoom });
    };
    bind('ov-zoom-in', () => { graphZoom = Math.min(1.4, +(graphZoom + 0.12).toFixed(2)); redrawGraph(); });
    bind('ov-zoom-out', () => { graphZoom = Math.max(0.7, +(graphZoom - 0.12).toFixed(2)); redrawGraph(); });
    bind('ov-zoom-fit', () => { graphZoom = 1; redrawGraph(); });
  }

  for (const k of Object.keys(r?.agents || {})) bind('open-' + k, () => go(k));
  for (const key of ['documents', 'automation']) {
    const { revision, hash } = r?.[key] || {};
    bind('review-' + key, () => go(key === 'documents' ? 'agent02' : 'agent03'));
    for (const action of ['approve', 'reject']) {
      bind(action + '-' + key, () => {
        if (confirm(action + ' ' + key + ' revision ' + revision + '?')) {
          return update('approvals/' + key, 'POST', { action: action === 'approve' ? 'approved' : 'rejected', revision, hash });
        }
      });
    }
  }

  if (route === 'agent01' && $('run-profile')) {
    const profile = $('run-profile');
    const review = () => {
      const rawUrl = ($('url')?.value || '').trim();
      const access = JSON.parse(profile.selectedOptions[0]?.dataset.access || '{}');
      const box = $('scope-review');
      if (!rawUrl) {
        box.textContent = 'Design-only mode: Agent 01 and Agent 02 require no website URL or network access.';
        $('confirm-url').disabled = false;
        return;
      }
      const isLocal = /^http:\/\/(127\.0\.0\.1|localhost):\d+/i.test(rawUrl);
      if (access.scope_digest) {
        box.textContent = [
          access.mode + ' / ' + access.reference + ' / expires ' + new Date(access.expires * 1000).toLocaleString(),
          access.limit + ' requests per session / minimum interval ' + access.interval_ms + ' ms',
          access.login ? 'Discovery may sign in with the approved test account and load reviewed pages.' : 'Discovery loads reviewed pages.',
          ...access.routes.map(rule => rule.method + ' ' + rule.path + ' (' + rule.purpose + ')'),
          ...Object.entries(access.controls).map(([name, ops]) => name + ' / ' + ops.join(', ')),
          'Review ID ' + access.scope_digest
        ].join('\n');
        $('confirm-url').disabled = false;
      } else if (isLocal || access.legacy || access.auto_local) {
        box.textContent = 'Local target ready: Agent 01 and Agent 02 work immediately. Agent 03 automatically discovers permitted local DOM controls when permission is confirmed.';
        $('confirm-url').disabled = false;
      } else {
        box.textContent = 'Agent 03 checks the site and network policy before anonymous HTTPS inspection. Confirm only permitted testing. Use advanced access for authentication or broader operations.';
        $('confirm-url').disabled = false;
      }
      if ((access.scope_digest || '') !== (profile.dataset.previous || '') && access.scope_digest) $('confirm-url').checked = false;
    };
    guard(async () => {
      const { websites } = await api('websites');
      if (!profile.isConnected) return;
      const selected = profile.value;
      profile.replaceChildren(new Option('Direct URL', ''), ...websites.map(site => {
        const option = new Option(site.name, site.id);
        option.dataset.url = site.url;
        option.dataset.access = JSON.stringify(site.access || {});
        return option;
      }));
      if ($('recent-urls')) {
        $('recent-urls').innerHTML = websites.map(site => `<option value="${esc(site.url)}">${esc(site.name)}</option>`).join('');
      }
      profile.value = selected;
      if (!profile.value && $('url')?.value) {
        const matched = [...profile.options].find(x => x.dataset.url === $('url').value.trim());
        if (matched) profile.value = matched.value;
      }
      review();
    })();
    bind('run-profile', () => {
      if (profile.value) $('url').value = profile.selectedOptions[0].dataset.url || '';
      review();
      $('confirm-url').checked = false;
    }, 'change');
    bind('url', () => {
      const val = $('url').value.trim();
      profile.value = [...profile.options].find(x => x.dataset.url === val)?.value || '';
      review();
      $('confirm-url').checked = false;
    }, 'input');
  }
  bind('inputs', () => update('inputs', 'PATCH', {
    website_id: $('run-profile').value || null,
    scope_digest: JSON.parse($('run-profile').selectedOptions[0]?.dataset.access || '{}').scope_digest || null,
    url: $('url').value.trim(),
    confirmed: $('confirm-url').checked,
    prompt: $('prompt').value,
    engine: $('engine').value === 'java-cucumber' ? 'java' : $('engine').value,
    java_bdd: $('engine').value === 'java-cucumber',
    source_mode: $('source').value,
    issue: $('source').value === 'jira' ? ($('issues').value || r.inputs.issue) : null,
  }));

  const editor = $('prompt');
  let detectedUrl = '';
  const validate = async () => {
    const value = $('prompt').value;
    const result = await api('prompt/validate', 'POST', { prompt: value });
    if (editor.isConnected && route === 'agent01' && $('prompt')?.value === value) {
      $('validator').textContent = result.warnings.join(' · ') + (result.suggested_url ? ' · Suggested ' + result.suggested_url : '');
      detectedUrl = result.suggested_url || '';
      if ($('apply-detected-url')) $('apply-detected-url').hidden = !detectedUrl;
    }
    return result;
  };
  bind('apply-detected-url', () => {
    if (!detectedUrl || !$('url')) return;
    $('url').value = detectedUrl;
    $('url').dispatchEvent(new Event('input'));
    notice('Detected URL applied. Save inputs to run Agent 01.', 'running');
  });
  let debounce;
  bind('prompt', () => { clearTimeout(debounce); debounce = setTimeout(guard(() => editor.isConnected && route === 'agent01' && validate()), 450); }, 'input');
  bind('apply-example',()=>{
    const i=$('workflow-example').selectedIndex;
    if(!i)return;
    if(editor.value && !confirm('Replace only the unsaved prompt? No website will be contacted.'))return;
    const common='Plan only for an authorized environment. Anonymous access only. Stop at any challenge or mandatory sign-in. No login, account changes, cart, booking, payment or checkout. Do not infer labels or results.';
    const trip=' Check the travel mode, choose DEL and BOM from suggestions, choose an available relative future departure date (today+7d), and set one adult in economy. If explicitly permitted, submit one search and verify route, dates and passenger state. Only if a separately authorized, non-mutating navigation exposes a login popup, verify it and stop. Do not reserve seats, select a fare that creates a booking, or enter personal data.';
    editor.value=[
      '', 'IRCTC Air one-way. Verify no return date is required.'+trip,
      'IRCTC Air round trip. Select an available relative future return date (today+10d) after departure. Verify both dates and both directions.'+trip,
      'Flipkart. Search for wireless mouse, inspect suggestions, apply one available brand filter, sort comparable items by price, open a product and navigate back. Verify filter state and clear the filter. Close optional overlays normally.',
      'Amazon India. Search for stainless steel water bottle, check suggestions, apply a material filter, sort by price, open an organic product and verify its identity. Return to results, check navigation and dismiss optional overlays.',
      'Authorized local synthetic login. Sign in using the vault credential reference on the approved local login page, verify the authenticated dashboard banner and session state, then sign out cleanly.'
    ][i]+' '+common;
    $('source').value='prompt';
    editor.dispatchEvent(new Event('input'));
  });
  bind('safe', async () => { const value = editor.value, result = await validate(); if (editor.isConnected && editor.value === value) editor.value = result.rewrite; });
  bind('jira-test', async () => { await api('integrations/jira/test', 'POST'); notice('Jira identity verified'); });
  bind('jira', async () => { $('projects').innerHTML = options((await api('integrations/jira/projects')).projects.map((p) => p.key)); });
  const clearLocalStory = () => { $('local-story').hidden=true; $('local-story').textContent=''; };
  bind('jira-transport', () => { $('issues').replaceChildren(); clearLocalStory(); }, 'change');
  bind('issues',clearLocalStory,'change');
  bind('local-review',async()=>{
    const key=$('issues').value, box=$('local-story');
    if(!key)throw Error('Choose Jira projects, find stories and select a key first.');
    if(!confirm('Read '+key+' locally through Jira MCP? No AI processing or run import.'))return;
    const data=await api('integrations/jira/local-review','POST',{key,review:true});
    if(!box.isConnected||$('issues').value!==key)return;
    const issue=data.get_issue;
    box.textContent=[issue.key+' / '+issue.updated,issue.summary,issue.description,'Acceptance criteria',data.get_acceptance_criteria.text||'No explicit field or label found','Business rules',data.get_business_rules.text||'No explicit field or label found','For synthetic stories only, select Jira, save inputs and review the separate AI authorization.'].join('\n\n');
    box.hidden=false;
    $('source').value='jira';
  });
  bind('find', async () => {
    clearLocalStory();
    const issues = $('issues'), transport = $('jira-transport').value;
    issues.replaceChildren();
    if (transport === 'mcp' && !confirm('Read story keys from the approved Jira MCP gateway?')) return;
    if(!$('projects').value)$('projects').innerHTML=options((await api('integrations/jira/projects')).projects.map(p=>p.key));
    const params = new URLSearchParams({ project: $('projects').value, q: $('query').value });
    if (transport === 'mcp') params.set('transport', transport);
    const { stories } = await api('integrations/jira/stories?' + params);
    if (issues.isConnected && $('jira-transport').value === transport)
      issues.replaceChildren(new Option('Choose a story',''),...stories.map(i => new Option(i.key, i.key)));
  });
  bind('jira-revoke', () => update('jira/revoke', 'POST', {}));
  bind('jira-consent', async () => {
    const path = base();
    const { scope, revision } = await api(path + 'jira/source-preview', 'POST', {});
    if (path !== base() || !confirm(`Confirm only if this is a synthetic story and you have data-owner authority for it. By continuing, you attest that you have that authority and authorize import and AI processing of the listed fields and derived material for this run. This is your attestation, not independent verification.\nStory: ${scope.host} / ${scope.project} / ${scope.key}, revision ${scope.version}.\nFields: ${scope.fields.join(', ')}\nRecipient: ${scope.provider}, model ${scope.model}, account scope ${scope.provider_scope}.`)) return;
    const approved = await api(path + 'jira/authorize', 'POST', { revision, data_owner_confirmed: true, provider_sharing: true });
    if (path === base()) {
      alert('Authorized sanitized story preview:\n' + JSON.stringify(approved.preview, null, 2));
      const saved = await api(path + 'status');
      if (path === base()) { r = saved; render(); }
    }
  });
  bind('save-story', () => update('story', 'PATCH', JSON.parse($('story').value)));
  if ($('case-grid')) mountCases($('documents'), $('case-grid'), notice, r.dataset_links || {});
  bind('save-doc', () => update('documents', 'PATCH', JSON.parse($('documents').value)));
  for (const [id, key, path] of [['upload', 'source-file', 'story/import'], ['import', 'cases', 'documents/import']]) {
    bind(id, () => {
      const data = new FormData();
      data.append('file', $(key).files[0]);
      return update(path, 'POST', data);
    });
  }
  bind('versions', async () => { $('history').innerHTML = pre(await api(base() + 'revisions')); });

  function steps() {
    const host = $('steps');
    host.replaceChildren();
    if ($('code').readOnly) return;
    const plan = JSON.parse($('code').value);
    for (const test of plan.tests) {
      for (const [i, action] of test.actions.entries()) {
        const label = document.createElement('label'), select = document.createElement('select');
        label.style.cssText = 'display:inline-flex;align-items:center;gap:6px;padding:4px 8px;border-radius:6px;background:var(--bg-elevated);border:1px solid var(--border-hairline);';
        label.textContent = test.id + ' / ' + (i + 1) + ' ' + action.operation + ' ';
        select.innerHTML = options(r.automation.body.dom.map((e) => e.selector), action.selector);
        select.onchange = () => { action.selector = select.value; $('code').value = JSON.stringify(plan, null, 2); };
        label.append(select);
        host.append(label);
      }
    }
  }
  bind('code', steps, 'change');
  function file() {
    $('code').value = r.automation.body?.files[$('files').value] || '';
    $('code').readOnly = $('files').value !== 'bindings.json';
    $('save-code').disabled = $('code').readOnly;
    steps();
  }
  if ($('files')) file();
  bind('files', file, 'change');
  bind('copy', () => navigator.clipboard.writeText($('code').value));
  bind('save-code', () => update('automation/files/bindings.json', 'PATCH', { content: $('code').value }));
  bind('validate', () => update('automation/validate'));

  if (route === 'center') {
    const list = $('connection-list');
    const summaryHost = $('center-summary');
    const when = (t) => (t ? new Date(t * 1000).toLocaleString() : 'Never');
    const card = (c) => `
      <section class="card-live live-service-card" data-status="${esc(c.status)}">
        <div>
          <div class="card-head" style="margin-bottom:8px;padding-bottom:8px;">
            <h2 style="font-size:0.95rem;">${esc(c.label)}</h2>
            <div style="display:flex;gap:4px;align-items:center;">
              <span class="kbd-chip">${esc(c.tier === 'optional' ? 'Optional' : 'Required')}</span>
              <span class="status-pill" data-tone="${toneFor(c.status)}">${esc(c.status)}</span>
            </div>
          </div>
          <p class="muted-note" style="color:var(--text-primary);margin-bottom:6px;">${esc(c.capabilities)}</p>
          ${c.optional_note ? `<p class="muted-note" style="color:var(--accent-teal);font-weight:500;">${esc(c.optional_note)}</p>` : ''}
          <p class="muted-note">${esc(c.detail)}</p>
        </div>
        <div>
          <div class="row" style="justify-content:space-between;margin:8px 0;">
            <button type="button" class="btn btn-sm btn-primary" data-test-service="${esc(c.id)}">Test connection</button>
            <small class="muted-note" style="font-family:var(--font-mono);font-size:11px;">Last check: ${esc(when(c.checked))}</small>
          </div>
          <details>
            <summary>Configuration &amp; diagnostics</summary>
            <div class="live-service-meta">
              <div><strong>Configuration:</strong> ${esc(c.configuration)} · ${esc(c.settings.join(', ') || 'Local installation')}</div>
              <div><strong>Missing settings:</strong> ${esc(c.missing.join(', ') || 'None')}</div>
              <div><strong>Missing dependencies:</strong> ${esc(c.dependencies.join(', ') || 'None detected')}</div>
              <div><strong>Permissions:</strong> ${esc(c.permissions)}</div>
              <div><strong>Connection</strong> ${esc(c.connection || 'Untested')}</div>
              <div><strong>Latest check</strong> ${esc(c.last_success ? when(c.last_success) + " (passed for this scope)" : c.checked ? "No success on latest check" : "Untested")}</div>
              <div><strong>Next action</strong> ${esc(c.next_action || 'Review settings')}</div>
              <div><strong>Result freshness:</strong> ${esc(c.cache_state || 'untested')}${c.cache_state === 'stale' ? ' · Settings changed; test again.' : ''}</div>
            </div>
          </details>
        </div>
      </section>
    `;

    const drawCenter = (items) => {
      if (!list?.isConnected) return;
      const counts = items.reduce((acc, it) => { acc[it.status] = (acc[it.status] || 0) + 1; return acc; }, {});
      if (summaryHost) {
        summaryHost.innerHTML = [
          pill(`${items.length} Services`, 'active'),
          pill(`${counts.Verified || 0} Verified`, 'verified'),
          pill(`${counts.Connected || 0} Connected`, 'active'),
          pill(`${counts.Configured || 0} Configured`, 'running'),
          pill(`${counts.Unconfigured || 0} Unconfigured`, 'pending'),
          pill(`${counts.Unavailable || 0} Unavailable`, 'warning'),
          pill(`${counts.Failed || 0} Failed`, 'failed'),
        ].join('');
      }
      const shown = centerFilter === 'All' ? items : items.filter((it) => it.status === centerFilter);
      list.innerHTML = shown.map(card).join('') || '<p class="muted-note">No services match this status filter.</p>';
      list.querySelectorAll('[data-test-service]').forEach((el) => {
        el.onclick = guard(async () => {
          const id = el.dataset.testService;
          if (['openai', 'jira', 'jira_mcp', 'diagnostics', 'outlook', 'android', 'sqlite', 'junit'].includes(id) && !confirm('Test the configured ' + id + ' service using authorized read access?')) return;
          list.querySelectorAll('button').forEach((b) => { b.disabled = true; });
          el.textContent = 'Testing...';
          try { await api('integration-center/' + id, 'POST'); } finally { await load(); }
          list.querySelector('[data-test-service="' + id + '"]')?.focus({ preventScroll: true });
        });
      });
    };

    const load = async () => {
      try {
        const data = await api('integration-center');
        if (!list?.isConnected) return;
        centerItemsCache = data.items;
        presentation.setCenterSnapshot(data.items);
        drawCenter(data.items);
        const optHost = $('center-optional-adapters');
        if (optHost && data.optional_adapters?.length) {
          optHost.innerHTML = '<h3>Personal &amp; Optional Platform Capabilities</h3><div class="live-center-grid">' +
            data.optional_adapters.map((a) => `<section class="card-live live-service-card"><div class="card-head"><strong>${esc(a.label)}</strong><span class="status-pill" data-tone="${toneFor(a.status)}">${esc(a.status)}</span></div><p class="muted-note">${esc(a.detail)}</p></section>`).join('') +
            '</div>';
        }
      } catch (error) {
        if (!list?.isConnected) return;
        centerItemsCache = null;
        presentation.setCenterSnapshot(null);
        summaryHost.textContent = 'Current service status unavailable';
        list.innerHTML = '<p class="muted-note">Settings unavailable. Refresh settings to retry.</p>';
        throw error;
      }
    };

    main.querySelectorAll('[data-center-filter]').forEach((b) => {
      b.onclick = () => {
        centerFilter = b.dataset.centerFilter;
        main.querySelectorAll('[data-center-filter]').forEach((x) => x.classList.toggle('is-active', x.dataset.centerFilter === centerFilter));
        if (centerItemsCache) drawCenter(centerItemsCache);
      };
    });

    bind('reload-center', load);
    guard(load)();
  }

  bind('probe', async () => {
    const host = $('checks');
    host.textContent = 'Checking local installation...';
    try {
      const data = await api('integrations/status');
      if (!host.isConnected) return;
      const cardsHtml = (data.checks || []).map((check) => `<div class="doctor-item">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <strong style="font-family:var(--font-mono);font-size:12px;">${esc(check.label || check.id)}</strong>
          ${pill(check.status || 'unavailable')}
        </div>
        <span class="muted-note" style="font-size:11.5px;">${esc(check.detail || '')}</span>
      </div>`).join('');
      host.innerHTML = `<p class="muted-note">Local installation probe only; provider connectivity is not tested. ${esc(data.timestamp || '')}</p><div class="doctor-grid">${cardsHtml}</div><details open><summary style="cursor:pointer;font-size:12px;color:var(--text-muted);font-family:var(--font-mono);">Raw host probe JSON</summary>${pre(data)}</details>`;
    } catch (error) {
      if (host.isConnected) host.textContent = 'Host probe unavailable. Retry the local checks.';
      throw error;
    }
  });

  if (route === 'history') {
    guard(async () => {
      const data = await api('runs');
      if (route !== 'history') return;
      $('runs').innerHTML = data.runs.map((x) => `
        <div class="row" style="justify-content:space-between;padding:10px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);">
          <div class="row" style="margin:0;">
            ${button('load-' + x.run_id, esc(x.name), true)}
            ${pill(x.status)}
          </div>
          <span class="muted-note" style="font-family:var(--font-mono);font-size:11.5px;">${esc(new Date(x.created_at * 1000).toLocaleString())}</span>
        </div>
      `).join('') || '<p class="muted-note">No saved runs</p>';
      for (const x of data.runs) bind('load-' + x.run_id, async () => { await openRun(x.run_id); go('overview'); });
    })();
  }

  if (route === 'websites') {
    bind('advanced-scope-settings', (e) => { advancedScopesOpen = e.target.open; }, 'toggle');
    guard(async () => {
      const [sites, vault, vstat] = await Promise.all([api('websites'), api('credentials'), api('vault/status')]);
      if (route !== 'websites') return;
      if ($('vault-status-text')) $('vault-status-text').textContent = `${vstat.ready ? 'Ready' : 'Uninitialized'} (${vstat.mode}) · ${vstat.detail}`;
      if ($('init-dpapi-vault')) $('init-dpapi-vault').hidden = Boolean(vstat.ready);
      const root = $('website-scopes');
      const refresh = async id => {
        const saved = await api('websites');
        if (!root.isConnected) return;
        $('profile').replaceChildren(...saved.websites.map(s => new Option(s.name, s.id)));
        $('profile').value = id;
        await mountScopes(root, refresh, id);
      };
      await mountScopes(root, refresh);
      if (!root.isConnected) return;
      $('profile').replaceChildren(...sites.websites.map((s) => new Option(s.name, s.id)));
      if ($('website-history')) {
        const sortedSites = [...sites.websites].sort((a, b) => (b.last_used_at || 0) - (a.last_used_at || 0));
        $('website-history').innerHTML = sortedSites.map((s) => {
          const stLabel = s.access?.scope_digest ? 'Owner Scope Active' : (s.access?.legacy || s.access?.auto_local ? 'Local Auto-Permitted' : 'Pending access checks');
          const stTone = s.access?.scope_digest || s.access?.legacy || s.access?.auto_local ? 'verified' : 'pending';
          const lastUsed = s.last_used_at ? new Date(s.last_used_at * 1000).toLocaleString() : 'Previously saved';
          return `<div class="row" style="justify-content:space-between;padding:9px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);">
            <div><strong>${esc(s.name)}</strong> · <span class="muted-note" style="font-family:var(--font-mono);">${esc(s.url)}</span><br><small class="muted-note">${esc(s.access?.mode || 'Design ready')} · Last used: ${esc(lastUsed)}</small></div>
            ${pill(stLabel, stTone)}
          </div>`;
        }).join('') || '<p class="muted-note">No websites used yet. Enter any target URL directly in Agent 01.</p>';
      }
      $('profiles').innerHTML = sites.websites.filter(s => !s.managed && !s.auto_created).map((s) => `
        <div class="row" style="justify-content:space-between;padding:9px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);">
          <div><strong>${esc(s.name)}</strong> · <span class="muted-note" style="font-family:var(--font-mono);">${esc(s.url)}</span><br><small>${esc(s.access?.mode || 'Unavailable')} / ${esc(s.id)}</small></div>
          <div class="row" style="margin:0;">${button('edit-' + s.id, 'Edit')}${button('delete-' + s.id, 'Delete', false, 'btn-danger')}</div>
        </div>
      `).join('') || '<p class="muted-note">No target profiles added yet.</p>';
      $('vault-list').innerHTML = vault.credentials.map((c) => `
        <div class="row" style="justify-content:space-between;padding:9px 12px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border-hairline);">
          <div><strong>${esc(c.name)}</strong> · <span class="kbd-chip">${esc(c.secret_masked)}</span> <small>${esc(c.id)}</small></div>
          <div class="row" style="margin:0;">${button('replace-' + c.id, 'Replace')}${button('delete-' + c.id, 'Delete', false, 'btn-danger')}</div>
        </div>
      `).join('') || '<p class="muted-note">No credentials stored in local vault.</p>';
      for (const c of vault.credentials) {
        bind('replace-' + c.id, () => {
          $('profile').value = c.website_id;
          $('credential').value = c.name;
          $('vault').textContent = 'Replace credential';
          $('vault').dataset.id = c.id;
          $('secret').focus();
        });
      }
      for (const s of sites.websites) {
        bind('edit-' + s.id, () => {
          $('site').value = s.name;
          $('url').value = s.url;
          $('add-site').textContent = 'Save website';
          $('add-site').dataset.id = s.id;
        });
      }
      for (const [kind, items] of [['websites', sites.websites], ['credentials', vault.credentials]]) {
        for (const item of items) {
          bind('delete-' + item.id, async () => {
            if (confirm('Delete ' + item.name + '?')) { await api(kind + '/' + item.id, 'DELETE'); render(); }
          });
        }
      }
    })();
  }

  bind('add-site', async () => { const id = $('add-site').dataset.id; await api(id ? 'websites/' + id : 'websites', id ? 'PUT' : 'POST', { url: $('url').value, name: $('site').value }); render(); });
  bind('init-dpapi-vault', async () => { const res = await api('vault/init-local', 'POST', {}); notice(res.detail); render(); });
  bind('vault', async () => { const id = $('vault').dataset.id; const account = $('vault-account').value; $('vault-account').value = ''; const secret_value = $('secret').value; $('secret').value = ''; await api(id ? 'credentials/' + id : 'credentials', id ? 'PUT' : 'POST', { name: $('credential').value, website_id: $('profile').value, account, secret_value }); render(); });
  bind('open-mobile-studio', () => go('connections'));
  on('[data-indep-run]', async (el) => {
    const aid = el.dataset.indepRun;
    const out = $('indep-out-' + aid);
    if (out) { out.hidden = false; out.textContent = 'Running independent local verification subprocess...'; }
    const res = await api('reconcile/run-independent', 'POST', { run_id: r.run_id, attempt_id: aid });
    if (out) out.textContent = JSON.stringify(res, null, 2);
    notice(`Independent local verification: ${res.overall}`);
  });
  on('[data-indep-cmp]', async (el) => {
    const aid = el.dataset.indepCmp;
    const out = $('indep-out-' + aid);
    const res = await api('reconcile/compare', 'POST', { run_id: r.run_id, attempt_id: aid });
    if (out) { out.hidden = false; out.textContent = JSON.stringify(res, null, 2); }
    notice(`Independent reconciliation: ${res.overall}`);
  });

  for (const d of r?.defects || []) {
    bind('triage-' + d.id, () => update('defects/' + d.id, 'PATCH', Object.fromEntries(['category', 'priority', 'severity', 'notes'].map((k) => [k, $(k + '-' + d.id).value]))));
    bind('resolve-' + d.id, () => update('defects/reconcile', 'POST', { id: d.id }));
    bind('submit-' + d.id, async () => {
      const path = base(), defect_ids = [d.id];
      const preview = await api(path + 'defects/jira-preview', 'POST', { defect_ids });
      if (path !== base()) return;
      const review = document.createElement('dialog');
      review.setAttribute('aria-label', 'Review exact Jira submission');
      review.innerHTML = `<h3>Review exact Jira submission</h3>${pre(preview.findings)}<form method="dialog"><button class="btn" value="cancel" autofocus>Cancel</button> <button id="confirm-jira-write" class="btn btn-primary" value="submit">Create this Jira issue</button></form>`;
      document.body.append(review);
      const confirmed = new Promise(resolve => review.addEventListener('close', () => {
        resolve(review.returnValue === 'submit'); review.remove();
      }, { once: true }));
      review.showModal();
      if (await confirmed && path === base()) return update('defects/jira-submit', 'POST', { defect_ids, revision: preview.revision, human_confirmed: true });
    });
  }

  function reopen() { render(); $('assistant').open = true; }
  bind('assistant-dock-toggle', () => { assistantDocked = !assistantDocked; reopen(); });
  bind('mode', () => { mode = $('mode').value; thread = 'default'; reopen(); }, 'change');
  bind('thread', () => { thread = $('thread').value; reopen(); }, 'change');
  bind('fresh', () => { thread = crypto.randomUUID(); reopen(); });
  document.querySelectorAll('[data-chip]').forEach((el) => { el.onchange = () => (el.checked ? chosen.add(el.dataset.chip) : chosen.delete(el.dataset.chip)); });
  bind('export-chat', () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(conversation(), null, 2)], { type: 'application/json' }));
    a.download = 'conversation.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  bind('ask', async () => {
    const btn = $('ask');
    btn.disabled = true;
    btn.dataset.start = Date.now();
    try {
      await api('helpdesk/chat', 'POST', { stream: true, run_id: r.run_id, message: $('question').value, mode, thread, context_chips: [...chosen] });
    } finally { btn.disabled = false; }
    r = await api(base() + 'status');
    render();
    $('assistant').open = true;
  });
  bind('repair', async () => { await update('repairs/propose'); $('assistant').open = true; });
  for (const p of r?.repairs || []) {
    for (const choice of ['accept', 'decline']) {
      bind(choice + '-' + p.id, () => update('repairs/' + p.id, 'POST', { decision: choice === 'accept' ? 'accepted' : 'rejected' }));
    }
  }
  if (route === 'agent04') wireStudio();
}

function wireStudio() {
  if (r) mountStudio(r.run_id);
  const a = attempt(), frames = a?.frames || [], canvas = $('integrated-browser-canvas');
  const settings = () => {
    const cfg = { browser: $('browser').value, preset: $('preset').value, headless: $('headless').checked, timeout: +$('timeout').value, retries: +$('retry').value, screenshots: $('shots').value };
    for (const k of ['priority', 'severity', 'suite', 'technique', 'test_ids']) if ($(k).value) cfg[k] = $(k).value.split(',').map((v) => v.trim());
    return cfg;
  };
  bind('configure', () => update('execution/config', 'PUT', settings()));
  const list = $('exec-presets');
  const reload = guard(async () => {
    const saved = (await api('presets')).presets.filter((x) => x.kind === 'execution');
    list.innerHTML = options(saved.map((x) => x.name));
    $('use-preset').onclick = guard(() => list.value && update('execution/config', 'PUT', saved[list.selectedIndex].filters));
  });
  reload();
  bind('save-preset', async () => { const name = prompt('Execution preset name'); if (name) { await api('presets', 'POST', { kind: 'execution', name, filters: settings() }); reload(); } });
  for (const scope of ['all', 'failed', 'skipped', 'unfinished', 'selected']) {
    bind('rerun-' + scope, () => update('execution/rerun', 'POST', scope === 'selected'
      ? { scope, test_ids: $('test_ids').value.split(',').map((v) => v.trim()) }
      : { scope, attempt: a?.id }));
  }
  bind('attempt', () => { clearTimeout(playback); playback = null; selected = $('attempt').value; render(); }, 'change');
  function show(i) {
    if (!frames.length) return;
    frameIndex = i; $('scrub').value = i;
    const f = frames[i], img = new Image();
    const url = 'attempts/' + a.id + '/evidence/' + f.test + '?frame=' + encodeURIComponent(f.frame);
    $('frame-link').innerHTML = link(url, 'Open screenshot');
    $('step').textContent = f.test + ' · step ' + f.step;
    const panel = $('replay-details');
    const output = (a.logs || []).slice(0, f.log_end ?? 0).slice(-10).join('\n');
    panel.textContent = output;
    if (f.diagnostics) {
      api(base() + url + '&diagnostics=1').then((data) => {
        if (frameIndex === i) panel.textContent = output + '\n' + JSON.stringify(data, null, 2);
      }).catch((error) => { if (frameIndex === i) panel.textContent = error.message; });
    }
    img.onload = () => { if (frameIndex === i) { canvas.width = img.width; canvas.height = img.height; canvas.getContext('2d').drawImage(img, 0, 0); } };
    img.src = '/api/' + base() + url;
  }
  $('scrub').max = Math.max(0, frames.length - 1);
  for (const id of ['play', 'speed', 'scrub', 'full']) $(id).disabled = !frames.length;
  show(frames.length - 1);
  bind('scrub', () => show(+$('scrub').value), 'input');
  bind('play', () => {
    if (playback) { clearInterval(playback); playback = null; return; }
    function advance() {
      if (!frames.length) return;
      const i = (frameIndex + 1) % frames.length;
      const gap = (frames[i].at - frames[frameIndex].at) * 1000;
      playback = setTimeout(() => { show(i); advance(); }, Math.max(120, Math.min(3000, gap > 0 ? gap : 700)) / +$('speed').value);
    }
    advance();
  });
  bind('full', () => canvas.requestFullscreen());
  const filter = () => { $('log').textContent = (a?.logs || []).filter((line) => line.includes($('search-log').value)).join('\n'); $('log').scrollTop = $('log').scrollHeight; };
  filter();
  bind('search-log', filter, 'input');
  bind('copy-log', () => navigator.clipboard.writeText($('log').textContent));
}

render();
guard(async () => {
  const runs = (await api('runs')).runs;
  if (location.hash === '#websites' && !runs.length) { go('websites'); return; }
  if (runs.length && !r) {
    const deep = location.hash.startsWith('#records?');
    const id = new URLSearchParams(location.hash.slice(9)).get('run');
    await openRun(deep && runs.some((x) => x.run_id === id) ? id : runs[0].run_id);
    if (deep) go('explorer');
    else if (location.hash === '#websites') go('websites');
    else if (location.hash === '#email') go('connections');
  }
})();

window.addEventListener('hashchange', () => { if (r && location.hash.startsWith('#records?')) go('explorer'); });
window.addEventListener('popstate', () => { if (r && route === 'explorer') go('explorer'); });
