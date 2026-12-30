/**
 * AEROTEST OPS — Agent 06: BugHunter Defect Triage & Human-Confirmed Jira Submission
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { copyToClipboard } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

const CLASSIFICATIONS = [
  'Product Defect',
  'Automation Failure',
  'Locator Failure',
  'Environmental Failure',
  'Exception',
  'Validation Error',
  'False Positive',
];

export function renderAgent06(state) {
  const q = (state.ui.agent06Search || '').toLowerCase();
  const fClass = state.ui.agent06FilterClass || 'ALL';
  const selectedIds = new Set(state.ui.agent06SelectedIds || []);

  const filtered = state.defects.filter((d) => {
    if (fClass !== 'ALL' && d.classification !== fClass) return false;
    if (q && !`${d.id} ${d.title} ${d.testId} ${d.classification} ${d.observed}`.toLowerCase().includes(q)) return false;
    return true;
  });

  const selectableFiltered = filtered.filter((d) => !d.jiraKey);
  const activeDefect = filtered.find((d) => d.id === state.ui.agent06ActiveDefectId) || filtered[0] || null;

  return `
    <div class="workspace-container view-enter">
      <div class="guided-hint">
        ${icon('sparkles', 16)}
        <div>
          <strong>Step 6 of 6 — BugHunter Defect Investigation:</strong> Inspect AI-classified findings, adjust classifications if needed, select valid product defects, and confirm Jira upload explicitly. No Jira ticket is ever created automatically without human approval.
        </div>
      </div>

      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>06 · BugHunter Defect Triage</span>
            <span class="pill pill-rose">${state.defects.length} Findings</span>
            <span class="demo-badge">DEMO FINDINGS</span>
          </div>
          <p class="view-subtitle">AI-assisted failure classification, duplicate detection, evidence inspection, and human-confirmed Jira submission.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="btn" id="a06-refresh">${icon('refresh', 14)} Re-Triage (A06)</button>
          <button type="button" class="btn btn-amber" id="a06-jira-upload" ${selectedIds.size === 0 ? 'disabled' : ''}>
            ${icon('upload', 14)} Upload Selected to Jira (${selectedIds.size})
          </button>
        </div>
      </div>

      <div class="split-inspector">
        <!-- Left: Searchable & Selectable Defect List -->
        <div class="panel">
          <div class="panel-header">
            <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;flex:1;">
              <input id="a06-search" class="input" style="max-width:240px;height:30px;font-size:var(--text-xs);" type="search" value="${escapeHtml(state.ui.agent06Search || '')}" placeholder="Search defects, test IDs..." />
              <select id="a06-filter-class" class="select" style="width:auto;height:30px;padding:0 8px;font-size:var(--text-xs);">
                <option value="ALL">All Classifications</option>
                ${CLASSIFICATIONS.map((c) => `<option value="${c}" ${fClass === c ? 'selected' : ''}>${c}</option>`).join('')}
              </select>
            </div>
            <label class="checkbox-row"><input type="checkbox" id="a06-select-all" ${selectableFiltered.length && selectedIds.size === selectableFiltered.length ? 'checked' : ''} ${selectableFiltered.length === 0 ? 'disabled' : ''}/> Select unlinked (${selectableFiltered.length})</label>
          </div>
          <div class="panel-body-flush">
            ${filtered.length ? `
              <table class="data-table">
                <thead><tr><th style="width:32px;"></th><th>Defect</th><th>Classification</th><th>Sev/Prio</th><th>Jira Status</th></tr></thead>
                <tbody>
                  ${filtered.map((d) => `
                    <tr class="${d.id === activeDefect?.id ? 'is-selected' : ''}" style="cursor:pointer;" data-open-defect="${d.id}">
                      <td><input type="checkbox" data-defect-chk="${d.id}" ${selectedIds.has(d.id) ? 'checked' : ''} ${d.jiraKey ? 'disabled title="Already linked to Jira issue ' + escapeHtml(d.jiraKey) + '"' : ''} aria-label="Select ${d.id}"/></td>
                      <td>
                        <div style="display:flex;align-items:center;gap:6px;">
                          <span class="mono" style="font-weight:700;">${escapeHtml(d.id)}</span>
                          <span class="pill mono">${escapeHtml(d.testId)}</span>
                        </div>
                        <div style="margin-top:3px;">${escapeHtml(d.title)}</div>
                        ${d.duplicateWarning ? `<span class="pill pill-amber" style="margin-top:4px;font-size:10px;">Duplicate Alert</span>` : ''}
                      </td>
                      <td>
                        <span class="pill ${d.classification === 'Product Defect' ? 'pill-rose' : d.classification === 'Locator Failure' ? 'pill-amber' : 'pill-indigo'}">${escapeHtml(d.classification)}</span>
                        <div class="mono muted" style="font-size:10px;margin-top:3px;">AI ${Math.round(d.confidence * 100)}%</div>
                      </td>
                      <td class="mono">${escapeHtml(d.severity)} / ${escapeHtml(d.priority)}</td>
                      <td>
                        ${d.jiraKey
                          ? `<span class="pill pill-amber mono">${escapeHtml(d.jiraKey)} (DEMO)</span>`
                          : `<span class="muted">Not submitted</span>`}
                      </td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            ` : '<div class="empty-state">No findings match the current filter.</div>'}
          </div>
        </div>

        <!-- Right: Detailed Defect Inspector -->
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">${icon('bug', 15)}<span>Defect Inspector ${activeDefect ? `· ${escapeHtml(activeDefect.id)}` : ''}</span></div>
            ${activeDefect?.jiraKey ? `<span class="pill pill-amber mono">${escapeHtml(activeDefect.jiraKey)}</span>` : ''}
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;font-size:var(--text-xs);">
            ${activeDefect ? `
              <div>
                <strong style="font-size:var(--text-sm);">${escapeHtml(activeDefect.title)}</strong>
                <div class="muted" style="margin-top:3px;">Source: ${escapeHtml(activeDefect.sourceAgent)} · Linked Test: <span class="mono">${escapeHtml(activeDefect.testId)}</span> · Req: <span class="mono">${escapeHtml(activeDefect.reqId)}</span></div>
              </div>

              ${activeDefect.duplicateWarning ? `
                <div class="callout callout-amber">
                  ${icon('alert', 15)}
                  <div><strong>Duplicate Warning:</strong> ${escapeHtml(activeDefect.duplicateWarning)}</div>
                </div>
              ` : ''}

              <div class="grid-2">
                <div class="field">
                  <label class="field-label" for="def-class-select">Editable Classification (AI: ${escapeHtml(activeDefect.aiSuggestion)})</label>
                  <select id="def-class-select" class="select" data-edit-def-id="${activeDefect.id}">
                    ${CLASSIFICATIONS.map((c) => `<option value="${c}" ${activeDefect.classification === c ? 'selected' : ''}>${c}</option>`).join('')}
                  </select>
                </div>
                <div class="field">
                  <label class="field-label">AI Confidence</label>
                  <div style="display:flex;align-items:center;gap:8px;height:36px;">
                    <div class="progress-track" style="flex:1;"><div class="progress-fill indigo" style="width:${Math.round(activeDefect.confidence * 100)}%;"></div></div>
                    <strong class="mono">${Math.round(activeDefect.confidence * 100)}%</strong>
                  </div>
                </div>
              </div>

              <div>
                <span class="eyebrow">Reproduction Steps</span>
                <pre style="margin:4px 0 0;padding:8px 10px;border-radius:6px;background:var(--bg-code);white-space:pre-wrap;font-size:11.5px;">${escapeHtml(activeDefect.reproSteps)}</pre>
              </div>

              <div class="grid-2">
                <div class="panel" style="padding:9px 11px;">
                  <span class="eyebrow">Expected Result</span>
                  <p style="margin-top:4px;">${escapeHtml(activeDefect.expected)}</p>
                </div>
                <div class="panel" style="padding:9px 11px;border-color:var(--accent-rose-border);">
                  <span class="eyebrow" style="color:var(--accent-rose);">Observed Result</span>
                  <p style="margin-top:4px;">${escapeHtml(activeDefect.observed)}</p>
                </div>
              </div>

              <div>
                <span class="eyebrow">Captured Log Evidence (${escapeHtml(activeDefect.evidenceLabel)})</span>
                <pre style="margin:4px 0 0;padding:8px 10px;border-radius:6px;background:var(--bg-code);white-space:pre-wrap;word-break:break-word;font-size:11px;">${escapeHtml(activeDefect.logsSnippet)}</pre>
              </div>

              <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
                ${activeDefect.jiraKey ? `
                  <span class="pill pill-emerald mono">${icon('check', 12)} Linked: ${escapeHtml(activeDefect.jiraKey)} (DEMO)</span>
                  <button type="button" class="btn btn-sm" id="a06-copy-jira" data-jira-key="${escapeHtml(activeDefect.jiraKey)}">${icon('copy', 12)} Copy Issue Key</button>
                ` : `
                  <button type="button" class="btn btn-amber" id="a06-submit-single" data-single-def="${activeDefect.id}">
                    ${icon('upload', 13)} Upload to Jira (Human Confirm)
                  </button>
                `}
              </div>
            ` : '<div class="empty-state">Select a defect from the list to inspect evidence.</div>'}
          </div>
        </div>
      </div>
    </div>
  `;
}

export function bindAgent06Events(root, state) {
  root.querySelector('#a06-search')?.addEventListener('input', (e) => store.updateUi({ agent06Search: e.target.value }));
  root.querySelector('#a06-filter-class')?.addEventListener('change', (e) => store.updateUi({ agent06FilterClass: e.target.value }));

  root.querySelectorAll('[data-open-defect]').forEach((row) => {
    row.addEventListener('click', (e) => {
      if (e.target.closest('input[type="checkbox"]')) return;
      store.updateUi({ agent06ActiveDefectId: row.dataset.openDefect });
    });
  });

  root.querySelectorAll('[data-defect-chk]').forEach((chk) => {
    chk.addEventListener('change', () => {
      const id = chk.dataset.defectChk;
      const cur = new Set(store.getState().ui.agent06SelectedIds || []);
      if (chk.checked) cur.add(id); else cur.delete(id);
      store.updateUi({ agent06SelectedIds: [...cur] });
    });
  });

  root.querySelector('#a06-select-all')?.addEventListener('change', (e) => {
    const ids = e.target.checked ? store.getState().defects.filter((d) => !d.jiraKey).map((d) => d.id) : [];
    store.updateUi({ agent06SelectedIds: ids });
  });

  root.querySelector('#a06-copy-jira')?.addEventListener('click', async (e) => {
    const key = e.currentTarget.dataset.jiraKey;
    await copyToClipboard(key);
    showToast(`Copied ${key} to clipboard.`, 'teal');
  });

  root.querySelector('#def-class-select')?.addEventListener('change', (e) => {
    const id = e.target.dataset.editDefId;
    store.setState((s) => ({
      ...s,
      defects: s.defects.map((d) => (d.id === id ? { ...d, classification: e.target.value } : d)),
    }));
    showToast(`Updated ${id} classification to ${e.target.value}.`, 'teal');
  });

  const confirmJiraUpload = (ids) => {
    const st = store.getState();
    const chosen = st.defects.filter((d) => ids.includes(d.id));
    if (!chosen.length) return;
    const isDemo = st.serviceMode === 'demo';
    openModal({
      title: `Confirm Jira Defect Submission (${chosen.length} issue${chosen.length > 1 ? 's' : ''})`,
      variant: 'amber',
      confirmLabel: isDemo ? 'Simulate Demo Jira Upload' : 'Submit to Live Jira',
      bodyHtml: `
        <div class="callout ${isDemo ? 'callout-amber' : 'callout-teal'}">
          <div>
            ${isDemo
              ? '<strong>Demonstration Mode:</strong> This confirms the Jira submission workflow and assigns clearly labeled <code>DEMO-SHOP-XXXX</code> keys. No external Jira server is modified.'
              : '<strong>Live API Mode:</strong> Submitting sends confirmed defect payloads to <code>POST /api/runs/{id}/defects/jira-submit</code>.'}
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;font-size:var(--text-xs);">
          ${chosen.map((d) => `
            <div class="panel" style="padding:8px 10px;">
              <strong>${escapeHtml(d.id)} · ${escapeHtml(d.title)}</strong>
              <span class="muted">${escapeHtml(d.classification)} · ${escapeHtml(d.severity)} / ${escapeHtml(d.priority)}</span>
            </div>
          `).join('')}
        </div>
      `,
      onConfirm: async () => {
        const res = await apiAdapter.submitDefectsToJira(ids);
        if (!res.ok) showToast(res.error || 'Jira submission failed.', 'rose');
        else {
          store.updateUi({ agent06SelectedIds: [] });
          showToast(isDemo ? 'Simulated Jira submission complete (DEMO keys assigned).' : 'Submitted defects to Jira.', isDemo ? 'amber' : 'teal');
        }
      },
    });
  };

  root.querySelector('#a06-jira-upload')?.addEventListener('click', () => confirmJiraUpload(store.getState().ui.agent06SelectedIds || []));
  root.querySelector('#a06-submit-single')?.addEventListener('click', (e) => confirmJiraUpload([e.currentTarget.dataset.singleDef]));

  root.querySelector('#a06-refresh')?.addEventListener('click', async () => {
    const res = await apiAdapter.runAgent('agent06');
    if (!res.ok) showToast(res.error || 'Agent 06 blocked.', 'amber');
    else showToast('BugHunter triage updated.', 'teal');
  });
}
