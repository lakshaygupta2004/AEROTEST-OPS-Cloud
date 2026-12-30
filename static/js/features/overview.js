/**
 * AEROTEST OPS — Main Overview & Signature Six-Agent Orchestrator Workspace (V3)
 * Orchestration graph is elevated to primary hero focus with auto fit-to-view,
 * animated artifact handoff telemetry, and dedicated Fullscreen Orchestration Mode.
 */

import { store, computeExecutionMetrics } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatDuration, formatNumber } from '../core/utils.js';
import { navigateTo } from '../core/router.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { renderOrchestrationGraphSvg } from '../visualizations/orchestrationGraph.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

let graphZoom = 1;
let graphPanX = 0;
let graphPanY = 0;

export function renderOverview(state) {
  const run = state.currentRun;
  const metrics = computeExecutionMetrics(state);
  const full = metrics.latestFull;
  const latest = metrics.latest;
  const passBadgeLabel = latest.isPartial
    ? `Full Suite ${full.passRate}% · Rerun #${latest.attemptNumber}: ${latest.passed}/${latest.executed}`
    : `Pass ${latest.executed ? `${latest.passRate}% (${latest.passed}/${latest.executed})` : '—'}`;
  const selectedId = state.ui.selectedGraphNode || 'agent01';
  const isFs = Boolean(state.ui.orchestratorFullscreen);

  const isGate = selectedId === 'gate1' || selectedId === 'gate2';
  const selectedAgent = state.agents[selectedId];
  const eligibility = !isGate ? apiAdapter.checkAgentEligibility(selectedId, state) : { eligible: true };
  const isAnyRunning = Object.values(state.agents).some((a) => a.status === 'running');

  return `
    <div class="workspace-container view-enter">
      <div class="guided-hint">
        ${icon('sparkles', 16)}
        <div>
          <strong>Guided Mode:</strong> The six-agent orchestration map below is your command center. Click any agent or approval gate to inspect its artifacts and eligibility, or launch <strong>Run Complete Pipeline</strong> to watch autonomous progress pause cleanly at Human Sign-Off Gates.
        </div>
      </div>

      <!-- Compact Architectural Header + Inline Live Telemetry Pills -->
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Agent Orchestration Studio</span>
            <span class="pill pill-teal mono">${escapeHtml(run.id)}</span>
            ${state.serviceMode === 'demo' ? '<span class="demo-badge">DEMO WORKFLOW</span>' : '<span class="live-badge">LIVE API</span>'}
          </div>
          <p class="view-subtitle">
            ${escapeHtml(run.name)} · <span class="mono">${escapeHtml(run.targetUrl)}</span>
          </p>
        </div>

        <div class="view-actions">
          <button type="button" class="btn" id="ov-new-run">${icon('plus', 14)} New Run</button>
          ${isAnyRunning
            ? `<button type="button" class="btn btn-danger" id="ov-cancel-run">${icon('stop', 14)} Stop / Cancel</button>`
            : `<button type="button" class="btn btn-primary" id="ov-run-pipeline">${icon('play', 14)} Run Complete Pipeline</button>`}
          <button type="button" class="btn" id="ov-open-exec-studio">${icon('monitor', 14)} Execution Studio</button>
          <button type="button" class="btn" id="ov-open-presentation">${icon('presentation', 14)} Presentation</button>
        </div>
      </div>

      <!-- SIGNATURE HERO: Interactive Six-Agent Orchestration Graph (Immediate Primary Focus) -->
      <div class="panel ${isFs ? 'orchestrator-fullscreen' : ''}" style="border-color:var(--border-subtle);box-shadow:var(--shadow-sm);">
        <div class="panel-header" style="background:var(--bg-subtle);">
          <div class="panel-title">
            ${icon('workflow', 16)}
            <span>Six-Agent Pipeline &amp; Human-in-the-Loop Gates</span>
            <button type="button" class="pill mono" data-nav="agent05" title="Inspect execution analytics" style="cursor:pointer;">${escapeHtml(passBadgeLabel)}</button>
            <button type="button" class="pill mono" data-nav="agent02" title="Open Test Design studio" style="cursor:pointer;">${state.documents.testCases.length} TCs · Doc Rev ${state.documents.revision}</button>
            <button type="button" class="pill mono" data-nav="tokens" title="Open Token Analyzer" style="cursor:pointer;">${formatNumber(state.tokens.totalTokens)} tok</button>
            <button type="button" class="pill ${state.defects.length ? 'pill-rose' : 'pill-emerald'}" data-nav="agent06" title="Open BugHunter defects" style="cursor:pointer;">${state.defects.length} Findings</button>
          </div>
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <button type="button" class="btn btn-sm" data-graph-zoom="in" aria-label="Zoom in" title="Zoom in">${icon('zoomIn', 13)}</button>
            <button type="button" class="btn btn-sm" data-graph-zoom="out" aria-label="Zoom out" title="Zoom out">${icon('zoomOut', 13)}</button>
            <button type="button" class="btn btn-sm" data-graph-zoom="fit">Fit to View</button>
            <button type="button" class="btn btn-sm ${isFs ? 'btn-primary' : ''}" id="ov-toggle-fs" title="Toggle Fullscreen Orchestration">
              ${icon(isFs ? 'minimize' : 'maximize', 13)} ${isFs ? 'Exit Fullscreen' : 'Fullscreen'}
            </button>
          </div>
        </div>
        <div class="orchestrator-stage" id="orchestrator-stage" style="${isFs ? 'flex:1;min-height:0;' : 'min-height:390px;'}">
          ${renderOrchestrationGraphSvg(state, { zoom: graphZoom, panX: graphPanX, panY: graphPanY })}
        </div>
      </div>

      <!-- Contextual Inspector + Artifact Launchpad -->
      <div class="split-asymmetric">
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">
              ${icon(isGate ? 'shieldCheck' : 'layers', 15)}
              <span>Node Inspector — ${escapeHtml(isGate ? (selectedId === 'gate1' ? 'Gate 1 · Document Approval' : 'Gate 2 · Automation Approval') : `${selectedAgent.code} · ${selectedAgent.name}`)}</span>
            </div>
            ${!isGate
              ? `<span class="pill ${selectedAgent.status === 'completed' ? 'pill-emerald' : selectedAgent.status === 'running' ? 'pill-teal' : 'pill-amber'}">${escapeHtml(selectedAgent.status.toUpperCase())}</span>`
              : `<span class="pill pill-amber">${escapeHtml((selectedId === 'gate1' ? state.approvals.documents.status : state.approvals.automation.status).toUpperCase())}</span>`}
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:14px;">
            ${isGate ? renderGateInspector(selectedId, state) : `
              <p class="secondary" style="font-size:var(--text-sm);">${escapeHtml(selectedAgent.lastMessage)}</p>
              <div class="grid-3">
                <div class="panel" style="padding:10px 12px;">
                  <span class="eyebrow">Duration</span>
                  <strong class="mono tabular">${formatDuration(state.timer.perAgentMs[selectedId] ?? selectedAgent.durationMs)}</strong>
                </div>
                <div class="panel" style="padding:10px 12px;">
                  <span class="eyebrow">Tokens</span>
                  <strong class="mono tabular">${formatNumber(selectedAgent.tokens)}</strong>
                </div>
                <div class="panel" style="padding:10px 12px;">
                  <span class="eyebrow">Run Eligibility</span>
                  <strong style="color:${eligibility.eligible ? 'var(--accent-emerald)' : 'var(--accent-amber)'};">${eligibility.eligible ? 'Eligible' : 'Blocked'}</strong>
                </div>
              </div>
              ${!eligibility.eligible ? `
                <div class="callout callout-amber">
                  ${icon('alert', 16)}
                  <div><strong>Dependency Check:</strong> ${escapeHtml(eligibility.reason)} Individual execution never silently executes upstream prerequisites.</div>
                </div>
              ` : ''}
              <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="button" class="btn btn-primary" data-run-single-agent="${selectedId}" ${!eligibility.eligible || isAnyRunning ? 'disabled' : ''}>
                  ${icon('play', 14)} Run ${escapeHtml(selectedAgent.code)} Individually
                </button>
                <button type="button" class="btn" data-open-agent-view="${selectedId}">
                  Open ${escapeHtml(selectedAgent.name)} &rarr;
                </button>
              </div>
            `}
          </div>
        </div>

        <!-- Integrated Quick Launchpad -->
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">${icon('activity', 15)}<span>Live Artifact &amp; Studio Readiness</span></div>
            <span class="mono muted" style="font-size:11px;">Attempt #${latest.attemptNumber}: ${latest.passed}P/${latest.failed}F</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:var(--text-xs);">
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);">
              <span>01 Story · <strong>${escapeHtml(state.storyInput.generatedStory.id)}</strong></span>
              <button type="button" class="btn btn-sm" data-nav="agent01">Open</button>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);">
              <span>02 Design · <strong>${state.documents.testCases.length} TCs (Rev ${state.documents.revision})</strong></span>
              <button type="button" class="btn btn-sm" data-nav="agent02">Studio</button>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);">
              <span>03 Code · <strong>${escapeHtml(state.automation.engine === 'playwright' ? 'Python Playwright' : 'Java Selenium')} (Rev ${state.automation.revision})</strong></span>
              <button type="button" class="btn btn-sm" data-nav="agent03">IDE</button>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);">
              <span>04 Execution · <strong>Integrated Browser + Terminal + Replay</strong></span>
              <button type="button" class="btn btn-sm btn-primary" data-nav="agent04">Launch</button>
            </div>
            <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);">
              <span>7-Stage Traceability &amp; Approval Governance</span>
              <div style="display:flex;gap:5px;">
                <button type="button" class="btn btn-sm" data-nav="traceability">Trace</button>
                <button type="button" class="btn btn-sm" data-nav="approvals">Gates</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderGateInspector(gateId, state) {
  const isG1 = gateId === 'gate1';
  const apr = isG1 ? state.approvals.documents : state.approvals.automation;
  const currentRev = isG1 ? state.documents.revision : state.automation.revision;
  return `
    <p class="secondary" style="font-size:var(--text-sm);">
      ${isG1
        ? 'Human sign-off checkpoint locking Requirements, Scenarios, and Test Cases prior to code generation.'
        : 'Human sign-off checkpoint locking Automation Scripts prior to browser execution.'}
    </p>
    <div style="display:flex;gap:10px;flex-wrap:wrap;font-size:var(--text-xs);">
      <span class="pill mono">Current: Rev ${currentRev}</span>
      <span class="pill mono">Approved: ${apr.approvedRevision ? `Rev ${apr.approvedRevision}` : 'None'}</span>
      <span class="pill">${escapeHtml(apr.decidedBy || 'Awaiting Reviewer')}</span>
    </div>
    <p class="muted" style="font-size:var(--text-xs);">${escapeHtml(apr.reason || 'No decision note recorded yet.')}</p>
    <div style="display:flex;gap:8px;flex-wrap:wrap;">
      <button type="button" class="btn btn-primary" data-quick-approve="${gateId}">${icon('check', 14)} Approve Rev ${currentRev}</button>
      <button type="button" class="btn" data-nav="approvals">Approval Center &rarr;</button>
    </div>
  `;
}

export function bindOverviewEvents(root, state) {
  root.querySelector('#ov-toggle-fs')?.addEventListener('click', () => {
    graphZoom = 1; graphPanX = 0; graphPanY = 0;
    store.updateUi({ orchestratorFullscreen: !store.getState().ui.orchestratorFullscreen });
  });

  root.querySelector('#ov-open-exec-studio')?.addEventListener('click', () => navigateTo('agent04'));
  root.querySelector('#ov-open-presentation')?.addEventListener('click', () => store.updateUi({ presentationMode: true }));

  root.querySelector('#ov-new-run')?.addEventListener('click', () => {
    openModal({
      title: 'Create New Testing Run',
      confirmLabel: 'Create Run',
      bodyHtml: `
        <div class="field">
          <label class="field-label" for="new-run-name">Run Title</label>
          <input id="new-run-name" class="input" type="text" value="Checkout & Auth Regression Sprint" />
        </div>
        <div class="field">
          <label class="field-label" for="new-run-site">Target Website Profile</label>
          <select id="new-run-site" class="select">
            ${state.websites.map((w) => `<option value="${w.id}">${escapeHtml(w.name)} (${escapeHtml(w.environment)}) — ${escapeHtml(w.url)}</option>`).join('')}
          </select>
        </div>
      `,
      onConfirm: async (modalRoot) => {
        const name = modalRoot.querySelector('#new-run-name')?.value.trim();
        const websiteId = modalRoot.querySelector('#new-run-site')?.value;
        const res = await apiAdapter.createRun({ name, websiteId });
        if (!res.ok) { showToast(res.error || 'Could not create run.', 'rose'); return; }
        showToast(`Initialized ${res.runId || 'new run'}.`, 'teal');
        navigateTo('agent01');
      },
    });
  });

  root.querySelector('#ov-run-pipeline')?.addEventListener('click', async () => {
    const res = await apiAdapter.runPipeline();
    if (!res.ok) showToast(res.error || 'Pipeline execution failed.', 'rose');
    else if (res.pausedAt) showToast(res.message, 'amber', 5000);
    else showToast('Complete 6-agent pipeline finished (DEMO).', 'teal');
  });

  root.querySelector('#ov-cancel-run')?.addEventListener('click', () => apiAdapter.cancelRun());

  root.querySelectorAll('[data-graph-node]').forEach((el) => {
    const select = () => store.updateUi({ selectedGraphNode: el.dataset.graphNode });
    el.addEventListener('click', select);
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(); }
    });
  });

  root.querySelectorAll('[data-graph-zoom]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const mode = btn.dataset.graphZoom;
      if (mode === 'in') graphZoom = Math.min(1.5, +(graphZoom + 0.12).toFixed(2));
      if (mode === 'out') graphZoom = Math.max(0.7, +(graphZoom - 0.12).toFixed(2));
      if (mode === 'fit') { graphZoom = 1; graphPanX = 0; graphPanY = 0; }
      root.querySelector('#orchestrator-stage svg > g[transform]')?.setAttribute(
        'transform', `translate(${graphPanX}, ${graphPanY}) scale(${graphZoom})`
      );
    });
  });

  const stage = root.querySelector('#orchestrator-stage');
  if (stage && !stage.dataset.panBound) {
    stage.dataset.panBound = 'true';
    let dragging = false;
    let startX = 0;
    let startY = 0;
    stage.addEventListener('mousedown', (e) => {
      if (e.target.closest('[data-graph-node]')) return;
      dragging = true;
      startX = e.clientX - graphPanX;
      startY = e.clientY - graphPanY;
    });
    window.addEventListener('mousemove', (e) => {
      if (!dragging) return;
      graphPanX = Math.max(-240, Math.min(240, e.clientX - startX));
      graphPanY = Math.max(-100, Math.min(100, e.clientY - startY));
      const g = stage.querySelector('svg > g');
      if (g) g.setAttribute('transform', `translate(${graphPanX}, ${graphPanY}) scale(${graphZoom})`);
    });
    window.addEventListener('mouseup', () => { dragging = false; });
  }

  root.querySelectorAll('[data-run-single-agent]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.runSingleAgent;
      const st = store.getState();
      const res = await apiAdapter.runAgent(id, {
        mode: st.ui.agent01Tab,
        promptText: st.storyInput.promptText,
        targetUrl: st.storyInput.optionalUrl || st.currentRun.targetUrl,
        jiraStoryKey: st.storyInput.jira.selectedStoryKey,
      });
      if (!res.ok) showToast(res.error || 'Agent execution blocked.', 'amber');
      else showToast(`${id.toUpperCase()} completed.`, 'teal');
    });
  });

  root.querySelectorAll('[data-open-agent-view], [data-nav]').forEach((btn) => {
    btn.addEventListener('click', () => navigateTo(btn.dataset.openAgentView || btn.dataset.nav));
  });

  root.querySelectorAll('[data-quick-approve]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const gate = btn.dataset.quickApprove;
      if (gate === 'gate1') await apiAdapter.resolveDocumentApproval({ action: 'approved' });
      else await apiAdapter.resolveAutomationApproval({ action: 'approved' });
      showToast('Approval checkpoint signed off.', 'teal');
    });
  });
}
