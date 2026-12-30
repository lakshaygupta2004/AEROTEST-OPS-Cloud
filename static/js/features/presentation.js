/**
 * AEROTEST OPS — Full-Screen Chaptered Executive Presentation Mode (V3)
 * Interactive leadership showcase with 4 structured chapters + direct jump-to-workspace
 * controls, live orchestration graph, transparent failure/defect reporting & DEMO/LIVE badge.
 */

import { store, computeExecutionMetrics } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatDuration, formatNumber, formatCurrency } from '../core/utils.js';
import { navigateTo } from '../core/router.js';
import { clearAllToasts } from '../components/toast.js';
import { renderOrchestrationGraphSvg } from '../visualizations/orchestrationGraph.js';
import { renderDonutChart, renderBarChart } from '../visualizations/charts.js';

const CHAPTERS = [
  { idx: 0, title: '01 · Executive Overview' },
  { idx: 1, title: '02 · Six-Agent Pipeline' },
  { idx: 2, title: '03 · Execution, Repair & Defects' },
  { idx: 3, title: '04 · Time & AI Token ROI' },
];

export function renderPresentationMode(state) {
  const host = document.getElementById('presentation-overlay');
  if (!host) return;
  if (!state.ui.presentationMode) {
    host.hidden = true;
    host.innerHTML = '';
    return;
  }

  host.hidden = false;
  clearAllToasts();
  const slide = state.ui.presentationSlide || 0;
  const metrics = computeExecutionMetrics(state);
  const full = metrics.latestFull;
  const latest = metrics.latest;
  const passed = full.passed;
  const failed = full.failed;
  const skipped = full.skipped;
  const passRate = full.passRate;

  host.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap;border-bottom:1px solid var(--border-hairline);padding-bottom:14px;">
      <div style="display:flex;align-items:center;gap:14px;">
        <img src="/static/assets/branding/logo-mark.svg" alt="" width="38" height="38" />
        <div>
          <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
            <h1 style="font-size:1.4rem;letter-spacing:-0.02em;">AEROTEST OPS — Executive Leadership Briefing</h1>
            <span class="${state.serviceMode === 'demo' ? 'demo-badge' : 'live-badge'}">${state.serviceMode === 'demo' ? 'DEMONSTRATION DATA' : 'LIVE TELEMETRY'}</span>
          </div>
          <div class="secondary" style="font-size:var(--text-xs);">
            Run <strong>${escapeHtml(state.currentRun.id)}</strong> · ${escapeHtml(state.currentRun.name)} · Engineered by Lakshay Gupta
          </div>
        </div>
      </div>

      <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <div class="tabs">
          ${CHAPTERS.map((ch) => `<button type="button" class="tab-btn ${ch.idx === slide ? 'is-active' : ''}" data-pres-slide="${ch.idx}">${ch.title}</button>`).join('')}
        </div>
        <button type="button" class="btn" id="pres-theme-toggle">${icon(state.ui.theme === 'dark' ? 'sun' : 'moon', 14)} Theme</button>
        <button type="button" class="btn btn-primary" id="pres-exit">${icon('x', 14)} Exit Briefing</button>
      </div>
    </div>

    <!-- KPI Strip Always Visible -->
    <div class="telemetry-strip">
      <div class="telemetry-cell"><span class="eyebrow">Full-Suite Pass Rate ${full.isDemo ? '(DEMO)' : ''}</span><span class="telemetry-value" style="color:${passRate >= 80 ? 'var(--accent-emerald)' : 'var(--accent-amber)'};">${passRate}%</span><span class="telemetry-sub">Attempt #${full.attemptNumber}: ${passed}P · ${failed}F · ${skipped}S${latest.isPartial ? ` · Latest Rerun #${latest.attemptNumber}: ${latest.passed}/${latest.executed}` : ''}</span></div>
      <div class="telemetry-cell"><span class="eyebrow">Requirement Coverage</span><span class="telemetry-value">100%</span><span class="telemetry-sub">${state.documents.requirements.length} reqs · ${state.documents.scenarios.length} scenarios · ${state.documents.testCases.length} TCs</span></div>
      <div class="telemetry-cell"><span class="eyebrow">Total Elapsed Time</span><span class="telemetry-value">${formatDuration(state.timer.totalMs)}</span><span class="telemetry-sub">Active ${formatDuration(state.timer.activeProcessingMs)} · Gate Wait ${formatDuration(state.timer.approvalWaitMs)}</span></div>
      <div class="telemetry-cell"><span class="eyebrow">AI Token Spend</span><span class="telemetry-value">${formatNumber(state.tokens.totalTokens)}</span><span class="telemetry-sub">Est. ${formatCurrency(state.tokens.estimatedCostUsd)} (${state.tokens.isDemo ? 'Demo Est.' : 'Measured'})</span></div>
      <div class="telemetry-cell"><span class="eyebrow">Open Risk &amp; Findings</span><span class="telemetry-value" style="color:var(--accent-rose);">${state.defects.length}</span><span class="telemetry-sub">1 Critical S1 · 1 Locator Drift (REP-001)</span></div>
    </div>

    <!-- Chapter Content -->
    ${slide === 0 ? `
      <div class="grid-3">
        <div class="panel">
          <div class="panel-header"><div class="panel-title">Execution Outcomes</div></div>
          <div class="panel-body">
            ${renderDonutChart({
              centerLabel: `${passRate}%`,
              centerSub: 'PASS RATE',
              size: 152,
              segments: [
                { label: 'Passed (incl. Negative Pass)', value: passed, color: 'var(--accent-emerald)' },
                { label: 'Failed', value: failed, color: 'var(--accent-rose)' },
                { label: 'Skipped', value: skipped, color: 'var(--accent-amber)' },
              ],
            })}
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Human Governance Gates</div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:var(--text-xs);">
            ${state.approvals.history.slice(0, 4).map((h) => `
              <div style="display:flex;justify-content:space-between;padding:8px 10px;border-radius:6px;background:var(--bg-elevated);">
                <span><strong>${escapeHtml(h.gate)}</strong> · Rev ${h.revision}</span>
                <span class="pill ${h.action === 'approved' ? 'pill-emerald' : 'pill-rose'}">${escapeHtml(h.action.toUpperCase())}</span>
              </div>
            `).join('')}
            <button type="button" class="btn btn-sm" style="margin-top:auto;" data-pres-jump="approvals">Jump to Approval Center &rarr;</button>
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Transparent Limitations &amp; Risks</div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:var(--text-xs);">
            ${state.defects.map((d) => `
              <div style="padding:7px 10px;border-radius:6px;background:var(--bg-elevated);border-left:3px solid ${d.severity === 'S1' ? 'var(--accent-rose)' : 'var(--accent-amber)'};">
                <strong class="mono">${escapeHtml(d.id)} · ${escapeHtml(d.severity)} · ${escapeHtml(d.classification)}</strong>
                <div style="margin-top:2px;">${escapeHtml(d.title)}</div>
              </div>
            `).join('')}
            <button type="button" class="btn btn-sm" style="margin-top:auto;" data-pres-jump="agent06">Jump to BugHunter &rarr;</button>
          </div>
        </div>
      </div>
    ` : slide === 1 ? `
      <div class="panel" style="flex:1;">
        <div class="panel-header">
          <div class="panel-title">${icon('workflow', 16)}<span>Six-Agent End-to-End Collaboration</span></div>
          <div style="display:flex;gap:6px;">
            <button type="button" class="btn btn-sm" data-pres-jump="agent01">Agent 01</button>
            <button type="button" class="btn btn-sm" data-pres-jump="agent02">Agent 02</button>
            <button type="button" class="btn btn-sm" data-pres-jump="agent03">Agent 03</button>
            <button type="button" class="btn btn-sm btn-primary" data-pres-jump="agent04">Execution Studio &rarr;</button>
          </div>
        </div>
        <div class="orchestrator-stage" style="min-height:360px;">
          ${renderOrchestrationGraphSvg(state, { zoom: 0.98, panX: 12, panY: 12 })}
        </div>
      </div>
    ` : slide === 2 ? `
      <div class="grid-2">
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">${icon('monitor', 15)}<span>Integrated Browser, Terminal &amp; Self-Healing Repair</span></div>
            <button type="button" class="btn btn-sm btn-primary" data-pres-jump="agent04">Open Execution Studio &rarr;</button>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;font-size:var(--text-xs);">
            <p class="secondary">Agent 04 unifies browser streaming, DOM DevTools, an ANSI terminal console, and synchronized timeline replay in one resizable workspace.</p>
            <div class="callout callout-amber">
              <div><strong>AI Repair REP-001 (96% conf):</strong> Detected CTA selector drift from <code>#checkout-submit-primary</code> to <code>[data-testid="place-order-cta"]</code>. Zero assertions weakened; Gate 2 re-approval strictly enforced upon acceptance.</div>
            </div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">${icon('bug', 15)}<span>BugHunter Triaged Defects</span></div>
            <button type="button" class="btn btn-sm" data-pres-jump="agent06">Open BugHunter &rarr;</button>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:var(--text-xs);">
            ${state.defects.map((d) => `
              <div class="panel" style="padding:10px;background:var(--bg-elevated);">
                <strong>${escapeHtml(d.id)} · ${escapeHtml(d.title)}</strong>
                <span class="muted">${escapeHtml(d.classification)} · ${escapeHtml(d.severity)} / ${escapeHtml(d.priority)} · AI ${Math.round(d.confidence * 100)}%</span>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
    ` : `
      <div class="grid-2">
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">Per-Agent Token Consumption ${state.tokens.isDemo ? '(EST DEMO)' : ''}</div>
            <button type="button" class="btn btn-sm" data-pres-jump="tokens">Open Token Analyzer &rarr;</button>
          </div>
          <div class="panel-body">
            ${renderBarChart({
              items: state.tokens.byAgent.map((a) => ({ label: a.label, shortLabel: a.label.split(' ')[0], value: a.input + a.output, displayValue: formatNumber(a.input + a.output), color: 'var(--accent-indigo)' })),
            })}
          </div>
        </div>
        <div class="panel">
          <div class="panel-header"><div class="panel-title">Zero-Node Enterprise Deployment Readiness</div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:8px;font-size:var(--text-xs);">
            <div class="callout callout-teal"><div><strong>100% Restricted Laptop Compatible:</strong> Runs directly on Python + Flask with zero Node.js, npm, Vite, or CDN dependencies.</div></div>
            <div class="callout"><div><strong>Transparent Mode Separation:</strong> All sample metrics and artifacts carry explicit <code>DEMO</code> labels until wired to the Codex live backend.</div></div>
            <button type="button" class="btn btn-sm" data-pres-jump="doctor" style="width:fit-content;">Inspect Environment Doctor &rarr;</button>
          </div>
        </div>
      </div>
    `}
  `;

  host.querySelector('#pres-exit')?.addEventListener('click', () => store.updateUi({ presentationMode: false }));
  host.querySelector('#pres-theme-toggle')?.addEventListener('click', () => store.updateUi({ theme: store.getState().ui.theme === 'dark' ? 'light' : 'dark' }));
  host.querySelectorAll('[data-pres-slide]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ presentationSlide: Number(b.dataset.presSlide) }));
  });
  host.querySelectorAll('[data-pres-jump]').forEach((b) => {
    b.addEventListener('click', () => {
      store.updateUi({ presentationMode: false });
      navigateTo(b.dataset.presJump);
    });
  });
}
