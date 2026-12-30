/**
 * AEROTEST OPS — Agent 05: Reporting & Analytics Workspace
 * Supports Log Report, ExtentReports, and Allure Report with honest demo preview labeling,
 * interactive SVG charts, priority/severity/suite/agent analytics, and downloads.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { downloadTextFile, formatDuration } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { renderDonutChart, renderBarChart, renderTrendChart, renderHorizontalBars } from '../visualizations/charts.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

export function renderAgent05(state) {
  const latest = state.execution.attempts[0];
  const results = latest?.results || [];
  const passed = results.filter((r) => r.status === 'passed').length;
  const failed = results.filter((r) => r.status === 'failed').length;
  const skipped = results.filter((r) => r.status === 'skipped').length;
  const blocked = results.filter((r) => r.status === 'blocked').length;
  const total = results.length;
  const passRate = total ? Math.round((passed / total) * 100) : 0;

  const reports = state.reports.items;
  const activeKey = state.ui.agent05ActiveReport || 'extent';
  const activeRep = reports[activeKey] || reports.extent;

  // Distributions
  const prioCounts = ['P0', 'P1', 'P2', 'P3', 'P4'].map((p) => ({
    label: p,
    value: state.documents.testCases.filter((t) => t.priority === p).length,
    color: p === 'P0' ? 'var(--accent-rose)' : p === 'P1' ? 'var(--accent-amber)' : 'var(--accent-teal)',
  }));

  const suiteCounts = ['Smoke', 'Sanity', 'Regression', 'Functional', 'Integration'].map((s) => ({
    label: s,
    value: state.documents.testCases.filter((t) => t.suite === s).length,
    color: 'var(--accent-indigo)',
  }));

  const agentPerf = Object.values(state.agents).map((a) => ({
    label: a.code,
    value: Math.max(1, Math.round((state.timer.perAgentMs[a.id] ?? a.durationMs) / 1000)),
    displayValue: `${Math.round((state.timer.perAgentMs[a.id] ?? a.durationMs) / 1000)}s`,
    color: 'var(--accent-teal)',
  }));

  const trendPts = state.runHistory.slice().reverse().map((r) => ({
    label: r.id.replace('RUN-DEMO-', 'R'),
    value: r.passRate,
    displayValue: `${r.passRate}%`,
  }));

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>05 · Reporting &amp; Quality Analytics</span>
            <span class="demo-badge">DEMO REPORT PREVIEWS</span>
          </div>
          <p class="view-subtitle">Interactive quality telemetry alongside Log Reports, ExtentReports, and Allure report surfaces ready for live backend artifacts.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="btn btn-primary" id="a05-regenerate">${icon('refresh', 14)} Compile Reports (A05)</button>
        </div>
      </div>

      <!-- Report Artifacts Selector Cards (Log / ExtentReports / Allure) -->
      <div class="grid-3 stagger-grid">
        ${Object.values(reports).map((rep) => `
          <div class="panel is-interactive" style="${rep.id === activeKey ? 'border-color:var(--accent-teal);box-shadow:var(--shadow-glow-teal);' : ''}">
            <div class="panel-header">
              <div class="panel-title">${icon('file', 15)}<span>${escapeHtml(rep.name)}</span></div>
              <span class="pill ${rep.status === 'ready' ? 'pill-emerald' : 'pill-amber'}">${escapeHtml(rep.status.replace('_', ' ').toUpperCase())}</span>
            </div>
            <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;font-size:var(--text-xs);">
              <div class="mono muted">${escapeHtml(rep.format)} · ${escapeHtml(rep.size)}</div>
              <p class="secondary">${escapeHtml(rep.note)}</p>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:auto;">
                <button type="button" class="btn btn-sm ${rep.id === activeKey ? 'btn-primary' : ''}" data-select-rep="${rep.id}">Preview</button>
                <button type="button" class="btn btn-sm" data-open-rep="${rep.id}">${icon('external', 12)} Open</button>
                <button type="button" class="btn btn-sm" data-dl-rep="${rep.id}">${icon('download', 12)} Download</button>
              </div>
            </div>
          </div>
        `).join('')}
      </div>

      <!-- Active Report Dashboard Preview -->
      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">
            ${icon('eye', 15)}
            <span>Dashboard Preview — ${escapeHtml(activeRep.name)}</span>
            <span class="demo-badge">LABELED DEMO PREVIEW</span>
          </div>
          <span class="muted" style="font-size:11px;">Live ExtentReports / Allure HTML served directly from Codex backend when integrated</span>
        </div>
        <div class="panel-body">
          ${activeKey === 'log' ? `
            <pre class="code-pre" style="background:var(--bg-code);border-radius:8px;max-height:220px;overflow:auto;font-size:11.5px;">${escapeHtml(
              (latest?.logs || []).map((l) => `[${l.at}] [${l.level}] [${l.source}] ${l.msg}`).join('\n') || 'No execution logs available.'
            )}</pre>
          ` : `
            <div class="callout callout-indigo" style="margin-bottom:12px;">
              ${icon('alert', 15)}
              <div>
                <strong>Authentic Artifact Policy:</strong> This dashboard preview summarizes structured run telemetry for <strong>${escapeHtml(activeRep.name)}</strong>. AEROTEST OPS never labels a generic HTML page as a real ${escapeHtml(activeRep.name)} binary—genuine ${escapeHtml(activeRep.name)} bundles are generated by the backend runner.
              </div>
            </div>
            <div class="grid-4">
              <div class="panel" style="padding:10px 12px;"><span class="eyebrow">Run ID</span><strong class="mono">${escapeHtml(state.currentRun.id)}</strong></div>
              <div class="panel" style="padding:10px 12px;"><span class="eyebrow">Pass Rate</span><strong class="mono">${passRate}% (${passed}/${total})</strong></div>
              <div class="panel" style="padding:10px 12px;"><span class="eyebrow">Execution Duration</span><strong class="mono">${formatDuration(latest?.durationMs || 0)}</strong></div>
              <div class="panel" style="padding:10px 12px;"><span class="eyebrow">Environment</span><strong class="mono">${escapeHtml(latest?.engine || 'playwright')} / ${escapeHtml(latest?.browser || 'chromium')}</strong></div>
            </div>
          `}
        </div>
      </div>

      <!-- Visual Analytics Suite -->
      <div class="grid-2">
        <div class="panel">
          <div class="panel-header"><div class="panel-title">${icon('chart', 15)}<span>Test Outcome Breakdown ${latest?.isDemo ? '(DEMO)' : ''}</span></div></div>
          <div class="panel-body">
            ${renderDonutChart({
              centerLabel: `${passRate}%`,
              centerSub: `${total} TESTS`,
              segments: [
                { label: 'Passed (incl. Negative Pass)', value: passed, color: 'var(--accent-emerald)' },
                { label: 'Failed', value: failed, color: 'var(--accent-rose)' },
                { label: 'Skipped', value: skipped, color: 'var(--accent-amber)' },
                { label: 'Blocked', value: blocked, color: 'var(--text-muted)' },
              ],
            })}
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">${icon('activity', 15)}<span>Historical Pass Rate Comparison (DEMO)</span></div></div>
          <div class="panel-body">
            ${renderTrendChart({ points: trendPts, color: 'var(--accent-teal)' })}
          </div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Priority Distribution (P0–P4)</div></div>
          <div class="panel-body">${renderBarChart({ items: prioCounts })}</div>
        </div>

        <div class="panel">
          <div class="panel-header"><div class="panel-title">Testing Suite &amp; Agent Latency</div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:16px;">
            ${renderHorizontalBars(suiteCounts)}
            <div>
              <div class="eyebrow" style="margin-bottom:6px;">Per-Agent Processing Duration (sec)</div>
              ${renderBarChart({ items: agentPerf, height: 150, unit: 's' })}
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function bindAgent05Events(root, state) {
  root.querySelectorAll('[data-select-rep]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ agent05ActiveReport: b.dataset.selectRep }));
  });

  root.querySelectorAll('[data-open-rep]').forEach((b) => {
    b.addEventListener('click', () => {
      const rep = store.getState().reports.items[b.dataset.openRep];
      openModal({
        title: `${rep.name} — Demonstration Preview`,
        confirmLabel: 'Close Preview',
        showCancel: false,
        bodyHtml: `
          <div class="callout callout-amber">
            <div><strong>Demonstration Preview Only:</strong> ${escapeHtml(rep.note)}</div>
          </div>
          <div style="font-size:var(--text-xs);display:flex;flex-direction:column;gap:8px;">
            <div><strong>Run:</strong> <span class="mono">${escapeHtml(state.currentRun.id)}</span></div>
            <div><strong>Expected Backend Endpoint:</strong> <code class="mono">GET /api/runs/${escapeHtml(state.currentRun.id)}/reports/${escapeHtml(rep.id)}</code></div>
            <div><strong>Results Included:</strong> ${(state.execution.attempts[0]?.results || []).length} test cases across ${state.documents.requirements.length} requirements.</div>
          </div>
        `,
      });
    });
  });

  root.querySelectorAll('[data-dl-rep]').forEach((b) => {
    b.addEventListener('click', () => {
      const key = b.dataset.dlRep;
      const st = store.getState();
      if (key === 'log') {
        const text = (st.execution.attempts[0]?.logs || []).map((l) => `[${l.at}] [${l.level}] [${l.source}] ${l.msg}`).join('\n');
        downloadTextFile(`${st.currentRun.id}_demo_execution.log`, text || 'No logs');
        showToast('Downloaded demonstration execution log.', 'teal');
      } else {
        const manifest = {
          notice: `DEMONSTRATION MANIFEST — Not a genuine ${key} HTML bundle. Connect Codex backend for real ${key} artifacts.`,
          runId: st.currentRun.id,
          generatedAt: st.reports.generatedAt,
          results: st.execution.attempts[0]?.results || [],
        };
        downloadTextFile(`${st.currentRun.id}_${key}_demo_manifest.json`, JSON.stringify(manifest, null, 2), 'application/json');
        showToast(`Downloaded labeled ${key} demonstration JSON manifest.`, 'amber');
      }
    });
  });

  root.querySelector('#a05-regenerate')?.addEventListener('click', async () => {
    const res = await apiAdapter.runAgent('agent05');
    if (!res.ok) showToast(res.error || 'Agent 05 blocked.', 'amber');
    else showToast('Reports refreshed (DEMO).', 'teal');
  });
}
