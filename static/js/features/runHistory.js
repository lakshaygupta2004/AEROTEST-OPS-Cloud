/**
 * AEROTEST OPS — Run History Archive & Side-by-Side Run Comparison
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatDuration, formatNumber } from '../core/utils.js';
import { navigateTo } from '../core/router.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { showToast } from '../components/toast.js';

export function renderRunHistory(state) {
  const q = (state.ui.runHistorySearch || '').toLowerCase();
  const compareIds = new Set(state.ui.runHistoryCompareIds || []);
  const filtered = state.runHistory.filter((r) =>
    !q || `${r.id} ${r.name} ${r.websiteName} ${r.suite} ${r.status}`.toLowerCase().includes(q)
  );
  const compared = state.runHistory.filter((r) => compareIds.has(r.id)).slice(0, 2);

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Run History &amp; Comparison</span>
            <span class="demo-badge">DEMO ARCHIVE</span>
          </div>
          <p class="view-subtitle">Inspect past runs, compare pass rates and token footprints side by side, resume paused gates, or trigger reruns.</p>
        </div>
        <div class="view-actions">
          <input id="rh-search" class="input" type="search" value="${escapeHtml(state.ui.runHistorySearch || '')}" placeholder="Search run ID, site, suite..." style="width:230px;height:34px;"/>
        </div>
      </div>

      ${compared.length === 2 ? `
        <div class="panel" style="border-color:var(--accent-indigo-border);">
          <div class="panel-header">
            <div class="panel-title">${icon('layers', 15)}<span>Side-by-Side Comparison: ${escapeHtml(compared[0].id)} vs ${escapeHtml(compared[1].id)}</span></div>
            <button type="button" class="btn btn-sm" id="rh-clear-compare">Clear Comparison</button>
          </div>
          <div class="panel-body grid-2" style="font-size:var(--text-xs);">
            ${compared.map((r) => `
              <div class="panel" style="padding:12px;gap:6px;background:var(--bg-elevated);">
                <div style="display:flex;justify-content:space-between;"><strong class="mono">${escapeHtml(r.id)}</strong><span class="pill">${escapeHtml(r.status.toUpperCase())}</span></div>
                <div>${escapeHtml(r.name)}</div>
                <div class="muted">${escapeHtml(r.websiteName)} · ${escapeHtml(r.suite)}</div>
                <div style="display:flex;gap:14px;margin-top:4px;" class="mono">
                  <span>Pass: <strong>${r.passRate}%</strong> (${r.passed}P/${r.failed}F)</span>
                  <span>Time: <strong>${formatDuration(r.durationMs)}</strong></span>
                  <span>Tokens: <strong>${formatNumber(r.tokens)}</strong></span>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      ` : '<div class="muted" style="font-size:var(--text-xs);">Tip: Check any two runs below to open a side-by-side comparison.</div>'}

      <div id="rh-action-status" role="status" class="muted"></div>
      <div class="panel">
        <div class="panel-body-flush table-wrap">
          <table class="data-table">
            <thead><tr><th style="width:36px;">Cmp</th><th>Run ID</th><th>Workflow &amp; Website</th><th>Suite</th><th>Outcomes</th><th>Duration</th><th>Tokens</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody>
              ${filtered.map((r) => `
                <tr class="${compareIds.has(r.id) ? 'is-selected' : ''}">
                  <td><input type="checkbox" data-rh-cmp="${r.id}" ${compareIds.has(r.id) ? 'checked' : ''} aria-label="Compare ${r.id}"/></td>
                  <td class="mono"><strong>${escapeHtml(r.id)}</strong><div class="muted" style="font-size:10px;">${escapeHtml(r.createdAt)}</div></td>
                  <td><div>${escapeHtml(r.name)}</div><div class="muted" style="font-size:11px;">${escapeHtml(r.websiteName)}</div></td>
                  <td><span class="pill">${escapeHtml(r.suite)}</span></td>
                  <td class="mono">${r.passRate}% <span class="muted">(${r.passed}P/${r.failed}F/${r.skipped}S)</span></td>
                  <td class="mono tabular">${formatDuration(r.durationMs)}</td>
                  <td class="mono tabular">${formatNumber(r.tokens)}</td>
                  <td><span class="pill ${r.status === 'completed' ? 'pill-emerald' : r.status === 'failed' ? 'pill-rose' : 'pill-amber'}">${escapeHtml(r.status.toUpperCase())}</span></td>
                  <td style="white-space:nowrap;">
                    ${r.resumeEligible ? `<button type="button" class="btn btn-sm btn-amber" data-rh-resume="${r.id}">Resume</button>` : ''}
                    <button type="button" class="btn btn-sm" data-rh-rerun="${r.id}">Rerun</button>
                  </td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}

export function bindRunHistoryEvents(root) {
  root.querySelector('#rh-search')?.addEventListener('input', (e) => store.updateUi({ runHistorySearch: e.target.value }));
  root.querySelector('#rh-clear-compare')?.addEventListener('click', () => store.updateUi({ runHistoryCompareIds: [] }));

  root.querySelectorAll('[data-rh-cmp]').forEach((chk) => {
    chk.addEventListener('change', () => {
      const id = chk.dataset.rhCmp;
      let arr = [...(store.getState().ui.runHistoryCompareIds || [])];
      if (chk.checked) {
        arr = [...arr.filter((x) => x !== id), id].slice(-2);
      } else {
        arr = arr.filter((x) => x !== id);
      }
      store.updateUi({ runHistoryCompareIds: arr });
    });
  });

  const isActiveDemoRow = (id, state) => state.serviceMode === 'demo' && state.currentRun.isDemo &&
    state.currentRun.id === id && state.runHistory.some(row => row.id === id && row.isDemo);

  root.querySelectorAll('[data-rh-resume], [data-rh-rerun]').forEach((button) => {
    button.addEventListener('click', async () => {
      const resume = button.hasAttribute('data-rh-resume');
      const id = resume ? button.dataset.rhResume : button.dataset.rhRerun;
      const state = store.getState();
      const status = root.querySelector('#rh-action-status');
      if (!isActiveDemoRow(id, state)) {
        status.textContent = `${id}: ${resume ? 'resume' : 'rerun'} unavailable. This archive contains a summary, not a restorable execution checkpoint. Nothing was started.`;
        return;
      }
      if (resume) {
        if (state.currentRun.status !== 'awaiting_approval') {
          status.textContent = `${id}: resume unavailable. The active run is not waiting at an approval gate.`;
          return;
        }
        navigateTo('approvals');
        return;
      }
      if (!navigateTo('agent04') || !isActiveDemoRow(id, store.getState())) return;
      const res = await apiAdapter.runAgent('agent04');
      if (!res.ok) showToast(res.error || 'Rerun blocked by prerequisite.', 'amber');
    });
  });
}
