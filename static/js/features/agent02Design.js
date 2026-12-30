/**
 * AEROTEST OPS — Agent 02: Test Design Document Studio & Gate 1 Approval Checkpoint
 * Spreadsheet-grade editing for Requirements, Test Scenarios, and Test Cases,
 * full classification support (Positive, Negative, Boundary, Functional, Integration,
 * Smoke, Sanity, Regression, Equivalence Partitioning), P0-P4, S1-S5, revisions & Gate 1.
 */

import { store, invalidateDownstream } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { downloadTextFile, toCsv, uid } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

const SUITES = ['Smoke', 'Sanity', 'Regression', 'Functional', 'Integration'];
const TECHNIQUES = ['Positive', 'Negative', 'Boundary Value', 'Equivalence Partitioning', 'Functional', 'Integration'];
const PRIORITIES = ['P0', 'P1', 'P2', 'P3', 'P4'];
const SEVERITIES = ['S1', 'S2', 'S3', 'S4', 'S5'];

function bumpDocRevision(s, note) {
  const nextRev = s.documents.revision + 1;
  const wasApproved = s.approvals.documents.status === 'approved';
  const cascaded = invalidateDownstream(s, 'agent03', `Document edited (${note})`);
  return {
    agents: cascaded.agents,
    documents: {
      ...s.documents,
      revision: nextRev,
      revisionHistory: [
        { rev: nextRev, at: new Date().toISOString(), author: 'Lakshay Gupta (Edited)', summary: note },
        ...s.documents.revisionHistory,
      ],
    },
    approvals: {
      ...cascaded.approvals,
      documents: {
        ...s.approvals.documents,
        status: wasApproved ? 'outdated' : 'pending',
        revision: nextRev,
        reason: `Document edited (${note}). Re-approval required for Rev ${nextRev}.`,
      },
    },
  };
}

export function renderAgent02(state) {
  const docs = state.documents;
  const apr = state.approvals.documents;
  const tab = state.ui.agent02Tab || 'test_cases';
  const q = (state.ui.agent02Search || '').toLowerCase();
  const fSuite = state.ui.agent02FilterSuite || 'ALL';
  const fPrio = state.ui.agent02FilterPriority || 'ALL';
  const fType = state.ui.agent02FilterType || 'ALL';
  const selectedIds = new Set(state.ui.agent02SelectedIds || []);
  const expandedId = state.ui.agent02ExpandedId;
  const hiddenCols = new Set(state.ui.agent02HiddenCols || []);

  const filteredTCs = docs.testCases
    .filter((tc) => {
      if (fSuite !== 'ALL' && tc.suite !== fSuite) return false;
      if (fPrio !== 'ALL' && tc.priority !== fPrio) return false;
      if (fType !== 'ALL' && tc.technique !== fType) return false;
      if (q && !`${tc.id} ${tc.title} ${tc.reqId} ${tc.scenarioId} ${tc.expected}`.toLowerCase().includes(q)) return false;
      return true;
    })
    .sort((a, b) => {
      const k = state.ui.agent02SortBy || 'id';
      const dir = state.ui.agent02SortDir === 'desc' ? -1 : 1;
      return String(a[k] || '').localeCompare(String(b[k] || '')) * dir;
    });

  const coveredReqs = new Set(docs.testCases.map((t) => t.reqId)).size;
  const reqCovPct = docs.requirements.length ? Math.round((coveredReqs / docs.requirements.length) * 100) : 0;
  const isApprovedCurrent = apr.status === 'approved' && apr.approvedRevision === docs.revision;

  return `
    <div class="workspace-container view-enter">
      <div class="guided-hint">
        ${icon('sparkles', 16)}
        <div>
          <strong>Step 2 of 6 — Test Design &amp; Gate 1 Approval:</strong> Review and inline-edit Requirements, Scenarios, and Test Cases. Click any title to edit directly. Once satisfied, approve <strong>Document Revision ${docs.revision}</strong> to unlock Agent 03 Automation Engineering.
        </div>
      </div>

      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>02 · Test Design Studio</span>
            <span class="pill mono">Doc Rev ${docs.revision}</span>
            <span class="pill ${isApprovedCurrent ? 'pill-emerald' : 'pill-amber'}">Gate 1: ${escapeHtml(apr.status.toUpperCase())}</span>
          </div>
          <p class="view-subtitle">Traceable Requirements, Scenarios, and Test Cases across Positive, Negative, Boundary Value, Equivalence Partitioning, Smoke, Sanity, Functional, Integration, and Regression suites.</p>
        </div>
        <div class="view-actions">
          <button type="button" class="btn" id="a02-regenerate">${icon('refresh', 14)} Regenerate (A02)</button>
          <button type="button" class="btn" id="a02-add-record">${icon('plus', 14)} Add Test Case</button>
          <button type="button" class="btn" id="a02-export-csv">${icon('download', 14)} Export CSV</button>
          <button type="button" class="btn" id="a02-export-json">${icon('download', 14)} JSON</button>
        </div>
      </div>

      <!-- Prominent Human Approval Gate 1 Checkpoint -->
      <div class="callout ${isApprovedCurrent ? 'callout-teal' : 'callout-amber'}" style="align-items:center;justify-content:space-between;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:12px;">
          ${icon(isApprovedCurrent ? 'shieldCheck' : 'shieldAlert', 20)}
          <div>
            <strong>Human Approval Checkpoint · Gate 1 — Reviewing Document Revision ${docs.revision}</strong>
            <div class="secondary" style="margin-top:2px;">
              ${isApprovedCurrent
                ? `Approved by ${escapeHtml(apr.decidedBy)} for exact Revision ${apr.approvedRevision}. Agent 03 is unlocked.`
                : `${escapeHtml(apr.reason || 'Review generated documents and approve Revision ' + docs.revision + ' to proceed to Automation Studio.')}`}
            </div>
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${!isApprovedCurrent
            ? `<button type="button" class="btn btn-primary" id="a02-approve-btn">${icon('check', 14)} Approve Doc Rev ${docs.revision}</button>
               <button type="button" class="btn btn-danger" id="a02-reject-btn">${icon('x', 14)} Reject</button>`
            : `<button type="button" class="btn btn-primary" id="a02-go-a03">Proceed to Agent 03 &rarr;</button>`}
        </div>
      </div>

      <!-- Coverage & Classification Summary -->
      <div class="telemetry-strip">
        <div class="telemetry-cell">
          <span class="eyebrow">Requirement Coverage</span>
          <span class="telemetry-value">${reqCovPct}%</span>
          <span class="telemetry-sub">${coveredReqs} of ${docs.requirements.length} requirements mapped</span>
        </div>
        <div class="telemetry-cell">
          <span class="eyebrow">Test Cases</span>
          <span class="telemetry-value">${docs.testCases.length}</span>
          <span class="telemetry-sub">${docs.testCases.filter((t) => t.technique === 'Negative').length} Negative · ${docs.testCases.filter((t) => t.technique === 'Boundary Value').length} Boundary</span>
        </div>
        <div class="telemetry-cell">
          <span class="eyebrow">Criticality Mix</span>
          <span class="telemetry-value">${docs.testCases.filter((t) => t.priority === 'P0' || t.priority === 'P1').length} P0/P1</span>
          <span class="telemetry-sub">${docs.testCases.filter((t) => t.severity === 'S1' || t.severity === 'S2').length} S1/S2 severity cases</span>
        </div>
        <div class="telemetry-cell">
          <span class="eyebrow">Revisions</span>
          <span class="telemetry-value">Rev ${docs.revision}</span>
          <span class="telemetry-sub">${docs.revisionHistory.length} saved snapshot(s)</span>
        </div>
      </div>

      <!-- Main Document Studio Panel -->
      <div class="panel">
        <div class="panel-header">
          <div class="tabs" role="tablist">
            <button type="button" class="tab-btn ${tab === 'requirements' ? 'is-active' : ''}" data-a02-tab="requirements">Requirements (${docs.requirements.length})</button>
            <button type="button" class="tab-btn ${tab === 'scenarios' ? 'is-active' : ''}" data-a02-tab="scenarios">Scenarios (${docs.scenarios.length})</button>
            <button type="button" class="tab-btn ${tab === 'test_cases' ? 'is-active' : ''}" data-a02-tab="test_cases">Test Cases (${docs.testCases.length})</button>
            <button type="button" class="tab-btn ${tab === 'history' ? 'is-active' : ''}" data-a02-tab="history">Revision History (${docs.revisionHistory.length})</button>
            <button type="button" class="tab-btn advanced-only ${tab === 'json' ? 'is-active' : ''}" data-a02-tab="json">Raw JSON</button>
          </div>

          ${tab === 'test_cases' ? `
            <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
              <input id="a02-search" class="input" style="width:185px;height:30px;font-size:var(--text-xs);" type="search" value="${escapeHtml(state.ui.agent02Search || '')}" placeholder="Search ID, title, req..." />
              <select id="a02-filter-suite" class="select" style="width:auto;height:30px;padding:0 8px;font-size:var(--text-xs);">
                <option value="ALL">All Suites</option>
                ${SUITES.map((s) => `<option value="${s}" ${fSuite === s ? 'selected' : ''}>${s}</option>`).join('')}
              </select>
              <select id="a02-filter-type" class="select" style="width:auto;height:30px;padding:0 8px;font-size:var(--text-xs);">
                <option value="ALL">All Techniques</option>
                ${TECHNIQUES.map((t) => `<option value="${t}" ${fType === t ? 'selected' : ''}>${t}</option>`).join('')}
              </select>
              <select id="a02-filter-prio" class="select" style="width:auto;height:30px;padding:0 8px;font-size:var(--text-xs);">
                <option value="ALL">All P0–P4</option>
                ${PRIORITIES.map((p) => `<option value="${p}" ${fPrio === p ? 'selected' : ''}>${p}</option>`).join('')}
              </select>
              <button type="button" class="btn btn-sm" id="a02-col-toggle">Columns</button>
            </div>
          ` : ''}
        </div>

        ${tab === 'test_cases' && selectedIds.size > 0 ? `
          <div style="padding:8px 14px;background:var(--accent-teal-soft);border-bottom:1px solid var(--accent-teal-border);display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:var(--text-xs);">
            <strong>${selectedIds.size} test case(s) selected</strong>
            <div style="display:flex;gap:6px;">
              <button type="button" class="btn btn-sm" id="a02-bulk-p1">Set Priority P1</button>
              <button type="button" class="btn btn-sm btn-danger" id="a02-bulk-delete">${icon('trash', 12)} Delete Selected</button>
              <button type="button" class="btn btn-sm btn-ghost" id="a02-clear-sel">Clear</button>
            </div>
          </div>
        ` : ''}

        <div class="panel-body-flush">
          ${tab === 'requirements' ? renderRequirementsTable(docs.requirements) : ''}
          ${tab === 'scenarios' ? renderScenariosTable(docs.scenarios) : ''}
          ${tab === 'test_cases' ? renderTestCasesTable(filteredTCs, selectedIds, expandedId, hiddenCols, state) : ''}
          ${tab === 'history' ? renderRevisionHistory(docs.revisionHistory) : ''}
          ${tab === 'json' ? `<pre class="code-pre" style="max-height:460px;overflow:auto;font-size:11.5px;">${escapeHtml(JSON.stringify(docs, null, 2))}</pre>` : ''}
        </div>
      </div>
    </div>
  `;
}

function renderRequirementsTable(reqs) {
  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead><tr><th>ID</th><th>Story</th><th>Requirement Title (Click to edit)</th><th>Category</th><th>Priority</th><th>Severity</th><th>Status</th></tr></thead>
        <tbody>
          ${reqs.map((r) => `
            <tr>
              <td class="mono"><strong>${escapeHtml(r.id)}</strong></td>
              <td class="mono muted">${escapeHtml(r.storyId)}</td>
              <td><div class="cell-editable" contenteditable="true" data-edit-req-title="${r.id}">${escapeHtml(r.title)}</div><div class="muted" style="font-size:11px;">${escapeHtml(r.notes)}</div></td>
              <td><span class="pill">${escapeHtml(r.category)}</span></td>
              <td><span class="pill ${r.priority === 'P0' ? 'pill-rose' : 'pill-amber'}">${escapeHtml(r.priority)}</span></td>
              <td><span class="pill">${escapeHtml(r.severity)}</span></td>
              <td><span class="pill ${r.status === 'Verified' ? 'pill-emerald' : 'pill-rose'}">${escapeHtml(r.status)}</span></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}

function renderScenariosTable(scenarios) {
  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead><tr><th>ID</th><th>Req</th><th>Scenario Title</th><th>Technique</th><th>Suite</th><th>Priority</th><th>Coverage</th></tr></thead>
        <tbody>
          ${scenarios.map((sc) => `
            <tr>
              <td class="mono"><strong>${escapeHtml(sc.id)}</strong></td>
              <td class="mono muted">${escapeHtml(sc.reqId)}</td>
              <td>${escapeHtml(sc.title)}</td>
              <td><span class="pill ${sc.technique === 'Negative' ? 'pill-indigo' : 'pill-teal'}">${escapeHtml(sc.technique)}</span></td>
              <td><span class="pill">${escapeHtml(sc.suite)}</span></td>
              <td><span class="pill">${escapeHtml(sc.priority)}</span></td>
              <td><span class="pill pill-emerald">${escapeHtml(sc.coverage)}</span></td>
            </tr>
          `).join('')}
        </tbody>
      </table>
    </div>
  `;
}

function renderTestCasesTable(list, selectedIds, expandedId, hiddenCols, state) {
  if (!list.length) {
    return '<div class="empty-state">No test cases match your search and filter criteria.</div>';
  }
  return `
    <div class="table-wrap">
      <table class="data-table">
        <thead>
          <tr>
            <th style="width:32px;"><input type="checkbox" id="a02-select-all" aria-label="Select all visible test cases"/></th>
            <th data-sort-col="id" style="cursor:pointer;">ID ${state.ui.agent02SortBy === 'id' ? (state.ui.agent02SortDir === 'asc' ? '↑' : '↓') : ''}</th>
            ${!hiddenCols.has('trace') ? '<th>Trace</th>' : ''}
            <th data-sort-col="title" style="cursor:pointer;">Title (Inline Editable)</th>
            ${!hiddenCols.has('technique') ? '<th>Technique</th>' : ''}
            ${!hiddenCols.has('suite') ? '<th>Suite</th>' : ''}
            <th data-sort-col="priority" style="cursor:pointer;">Priority</th>
            ${!hiddenCols.has('severity') ? '<th>Severity</th>' : ''}
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          ${list.map((tc) => {
            const isSel = selectedIds.has(tc.id);
            const isExp = expandedId === tc.id;
            return `
              <tr class="${isSel ? 'is-selected' : ''}">
                <td><input type="checkbox" data-tc-check="${tc.id}" ${isSel ? 'checked' : ''} aria-label="Select ${tc.id}"/></td>
                <td class="mono" style="white-space:nowrap;"><strong>${escapeHtml(tc.id)}</strong></td>
                ${!hiddenCols.has('trace') ? `<td class="mono muted" style="font-size:11px;white-space:nowrap;">${escapeHtml(tc.reqId)} / ${escapeHtml(tc.scenarioId)}</td>` : ''}
                <td>
                  <div class="cell-editable" contenteditable="true" data-edit-tc-title="${tc.id}">${escapeHtml(tc.title)}</div>
                </td>
                ${!hiddenCols.has('technique') ? `<td><span class="pill ${tc.technique === 'Negative' ? 'pill-indigo' : tc.technique === 'Boundary Value' ? 'pill-amber' : 'pill-teal'}">${escapeHtml(tc.technique)}</span></td>` : ''}
                ${!hiddenCols.has('suite') ? `<td><span class="pill">${escapeHtml(tc.suite)}</span></td>` : ''}
                <td>
                  <select class="select" data-edit-tc-prio="${tc.id}" style="width:62px;padding:2px 6px;font-size:11px;">
                    ${PRIORITIES.map((p) => `<option value="${p}" ${tc.priority === p ? 'selected' : ''}>${p}</option>`).join('')}
                  </select>
                </td>
                ${!hiddenCols.has('severity') ? `<td><span class="pill">${escapeHtml(tc.severity)}</span></td>` : ''}
                <td style="white-space:nowrap;">
                  <button type="button" class="btn btn-sm btn-ghost" data-expand-tc="${tc.id}">${isExp ? 'Hide' : 'Details'}</button>
                  <button type="button" class="btn btn-sm btn-ghost" data-delete-tc="${tc.id}" aria-label="Delete ${tc.id}">${icon('trash', 12)}</button>
                </td>
              </tr>
              ${isExp ? `
                <tr>
                  <td colspan="9" style="background:var(--bg-elevated);padding:14px 18px;">
                    <div class="grid-3" style="font-size:var(--text-xs);">
                      <div><span class="eyebrow">Preconditions</span><p style="margin-top:4px;">${escapeHtml(tc.preconditions)}</p></div>
                      <div><span class="eyebrow">Execution Steps</span><pre style="margin-top:4px;white-space:pre-wrap;font-size:11.5px;">${escapeHtml(tc.steps)}</pre></div>
                      <div><span class="eyebrow">Expected Result</span><p style="margin-top:4px;">${escapeHtml(tc.expected)}</p>
                        <div class="mono muted" style="margin-top:6px;font-size:10.5px;word-break:break-all;">Ref: ${escapeHtml(tc.automationRef || 'Unlinked')}</div>
                      </div>
                    </div>
                  </td>
                </tr>
              ` : ''}
            `;
          }).join('')}
        </tbody>
      </table>
    </div>
  `;
}

function renderRevisionHistory(history) {
  return `
    <div style="padding:14px;display:flex;flex-direction:column;gap:8px;">
      ${history.map((h) => `
        <div class="panel" style="padding:10px 14px;flex-direction:row;justify-content:space-between;align-items:center;gap:12px;">
          <div>
            <span class="pill pill-indigo mono">Rev ${h.rev}</span>
            <strong style="margin-left:8px;font-size:var(--text-xs);">${escapeHtml(h.summary)}</strong>
            <div class="muted" style="font-size:11px;margin-top:3px;">By ${escapeHtml(h.author)}</div>
          </div>
          <span class="mono muted" style="font-size:11px;">${escapeHtml(h.at)}</span>
        </div>
      `).join('')}
    </div>
  `;
}

export function bindAgent02Events(root, state) {
  root.querySelectorAll('[data-a02-tab]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ agent02Tab: b.dataset.a02Tab }));
  });

  root.querySelector('#a02-search')?.addEventListener('input', (e) => store.updateUi({ agent02Search: e.target.value }));
  root.querySelector('#a02-filter-suite')?.addEventListener('change', (e) => store.updateUi({ agent02FilterSuite: e.target.value }));
  root.querySelector('#a02-filter-type')?.addEventListener('change', (e) => store.updateUi({ agent02FilterType: e.target.value }));
  root.querySelector('#a02-filter-prio')?.addEventListener('change', (e) => store.updateUi({ agent02FilterPriority: e.target.value }));

  root.querySelectorAll('[data-sort-col]').forEach((th) => {
    th.addEventListener('click', () => {
      const col = th.dataset.sortCol;
      const dir = state.ui.agent02SortBy === col && state.ui.agent02SortDir === 'asc' ? 'desc' : 'asc';
      store.updateUi({ agent02SortBy: col, agent02SortDir: dir });
    });
  });

  root.querySelector('#a02-col-toggle')?.addEventListener('click', () => {
    const hidden = new Set(store.getState().ui.agent02HiddenCols || []);
    openModal({
      title: 'Column Visibility',
      confirmLabel: 'Apply Columns',
      bodyHtml: `
        <label class="checkbox-row"><input type="checkbox" data-col-chk="trace" ${!hidden.has('trace') ? 'checked' : ''}/> Show Traceability (Req / Scenario)</label>
        <label class="checkbox-row"><input type="checkbox" data-col-chk="technique" ${!hidden.has('technique') ? 'checked' : ''}/> Show Technique</label>
        <label class="checkbox-row"><input type="checkbox" data-col-chk="suite" ${!hidden.has('suite') ? 'checked' : ''}/> Show Testing Suite</label>
        <label class="checkbox-row"><input type="checkbox" data-col-chk="severity" ${!hidden.has('severity') ? 'checked' : ''}/> Show Severity (S1–S5)</label>
      `,
      onConfirm: (m) => {
        const nextHidden = [];
        m.querySelectorAll('[data-col-chk]').forEach((chk) => {
          if (!chk.checked) nextHidden.push(chk.dataset.colChk);
        });
        store.updateUi({ agent02HiddenCols: nextHidden });
      },
    });
  });

  // Inline edits (bump document revision & invalidate Gate 1 approval!)
  root.querySelectorAll('[data-edit-tc-title]').forEach((el) => {
    el.addEventListener('blur', () => {
      const id = el.dataset.editTcTitle;
      const nextTitle = el.textContent.trim();
      const orig = store.getState().documents.testCases.find((t) => t.id === id);
      if (!orig || !nextTitle || orig.title === nextTitle) return;
      store.setState((s) => {
        const patch = bumpDocRevision(s, `Inline edited title of ${id}`);
        return {
          ...s,
          ...patch,
          documents: {
            ...patch.documents,
            testCases: s.documents.testCases.map((t) => (t.id === id ? { ...t, title: nextTitle } : t)),
          },
        };
      });
      showToast(`${id} updated -> Doc Rev ${store.getState().documents.revision}. Re-approval required.`, 'amber');
    });
  });

  root.querySelectorAll('[data-edit-req-title]').forEach((el) => {
    el.addEventListener('blur', () => {
      const id = el.dataset.editReqTitle;
      const nextTitle = el.textContent.trim();
      const orig = store.getState().documents.requirements.find((r) => r.id === id);
      if (!orig || !nextTitle || orig.title === nextTitle) return;
      store.setState((s) => {
        const patch = bumpDocRevision(s, `Inline edited requirement ${id}`);
        return {
          ...s,
          ...patch,
          documents: {
            ...patch.documents,
            requirements: s.documents.requirements.map((r) => (r.id === id ? { ...r, title: nextTitle } : r)),
          },
        };
      });
      showToast(`${id} updated -> Doc Rev ${store.getState().documents.revision}.`, 'amber');
    });
  });

  root.querySelectorAll('[data-edit-tc-prio]').forEach((sel) => {
    sel.addEventListener('change', () => {
      const id = sel.dataset.editTcPrio;
      store.setState((s) => {
        const patch = bumpDocRevision(s, `Changed priority of ${id} to ${sel.value}`);
        return {
          ...s,
          ...patch,
          documents: {
            ...patch.documents,
            testCases: s.documents.testCases.map((t) => (t.id === id ? { ...t, priority: sel.value } : t)),
          },
        };
      });
    });
  });

  root.querySelectorAll('[data-expand-tc]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.expandTc;
      store.updateUi({ agent02ExpandedId: state.ui.agent02ExpandedId === id ? null : id });
    });
  });

  root.querySelectorAll('[data-delete-tc]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.deleteTc;
      openModal({
        title: `Delete ${id}?`,
        variant: 'danger',
        confirmLabel: 'Delete Test Case',
        bodyHtml: `<p>Removing <strong>${escapeHtml(id)}</strong> bumps the Document Revision and invalidates prior Gate 1 approval.</p>`,
        onConfirm: () => {
          store.setState((s) => {
            const patch = bumpDocRevision(s, `Deleted ${id}`);
            return {
              ...s,
              ...patch,
              documents: { ...patch.documents, testCases: s.documents.testCases.filter((t) => t.id !== id) },
            };
          });
          showToast(`Deleted ${id}.`, 'amber');
        },
      });
    });
  });

  // Checkboxes & Bulk Actions
  root.querySelector('#a02-select-all')?.addEventListener('change', (e) => {
    const ids = e.target.checked ? store.getState().documents.testCases.map((t) => t.id) : [];
    store.updateUi({ agent02SelectedIds: ids });
  });
  root.querySelectorAll('[data-tc-check]').forEach((chk) => {
    chk.addEventListener('change', () => {
      const id = chk.dataset.tcCheck;
      const cur = new Set(store.getState().ui.agent02SelectedIds || []);
      if (chk.checked) cur.add(id); else cur.delete(id);
      store.updateUi({ agent02SelectedIds: [...cur] });
    });
  });
  root.querySelector('#a02-clear-sel')?.addEventListener('click', () => store.updateUi({ agent02SelectedIds: [] }));
  root.querySelector('#a02-bulk-p1')?.addEventListener('click', () => {
    const sel = new Set(store.getState().ui.agent02SelectedIds || []);
    store.setState((s) => {
      const patch = bumpDocRevision(s, `Bulk updated ${sel.size} test cases to P1`);
      return {
        ...s,
        ...patch,
        documents: { ...patch.documents, testCases: s.documents.testCases.map((t) => (sel.has(t.id) ? { ...t, priority: 'P1' } : t)) },
        ui: { ...s.ui, agent02SelectedIds: [] },
      };
    });
    showToast('Updated selected test cases to P1.', 'teal');
  });
  root.querySelector('#a02-bulk-delete')?.addEventListener('click', () => {
    const sel = new Set(store.getState().ui.agent02SelectedIds || []);
    openModal({
      title: `Delete ${sel.size} selected test case(s)?`,
      variant: 'danger',
      confirmLabel: 'Delete Selected',
      bodyHtml: `<p>This removes ${sel.size} test case(s) and invalidates Gate 1 approval.</p>`,
      onConfirm: () => {
        store.setState((s) => {
          const patch = bumpDocRevision(s, `Bulk deleted ${sel.size} test cases`);
          return {
            ...s,
            ...patch,
            documents: { ...patch.documents, testCases: s.documents.testCases.filter((t) => !sel.has(t.id)) },
            ui: { ...s.ui, agent02SelectedIds: [] },
          };
        });
        showToast('Selected test cases deleted.', 'amber');
      },
    });
  });

  // Add Test Case Modal
  root.querySelector('#a02-add-record')?.addEventListener('click', () => {
    openModal({
      title: 'Add New Test Case',
      confirmLabel: 'Add to Suite',
      bodyHtml: `
        <div class="field"><label class="field-label">Test Case Title</label><input id="ntc-title" class="input" placeholder="e.g., Verify empty promo input shows inline hint"/></div>
        <div class="grid-2">
          <div class="field"><label class="field-label">Technique</label><select id="ntc-tech" class="select">${TECHNIQUES.map((t) => `<option>${t}</option>`).join('')}</select></div>
          <div class="field"><label class="field-label">Suite</label><select id="ntc-suite" class="select">${SUITES.map((s) => `<option>${s}</option>`).join('')}</select></div>
          <div class="field"><label class="field-label">Priority</label><select id="ntc-prio" class="select">${PRIORITIES.map((p) => `<option>${p}</option>`).join('')}</select></div>
          <div class="field"><label class="field-label">Severity</label><select id="ntc-sev" class="select">${SEVERITIES.map((s) => `<option>${s}</option>`).join('')}</select></div>
        </div>
        <div class="field"><label class="field-label">Expected Result</label><textarea id="ntc-exp" class="textarea" style="min-height:70px;" placeholder="Expected application behavior..."></textarea></div>
      `,
      onConfirm: (m) => {
        const title = m.querySelector('#ntc-title')?.value.trim();
        if (!title) { showToast('Enter a test case title.', 'rose'); return false; }
        store.setState((s) => {
          const nextNum = s.documents.testCases.length + 1;
          const id = `TC-${String(nextNum).padStart(3, '0')}`;
          const patch = bumpDocRevision(s, `Added ${id}`);
          return {
            ...s,
            ...patch,
            documents: {
              ...patch.documents,
              testCases: [
                ...s.documents.testCases,
                {
                  id,
                  reqId: s.documents.requirements[0]?.id || 'REQ-01',
                  scenarioId: s.documents.scenarios[0]?.id || 'SCN-01',
                  title,
                  technique: m.querySelector('#ntc-tech').value,
                  suite: m.querySelector('#ntc-suite').value,
                  priority: m.querySelector('#ntc-prio').value,
                  severity: m.querySelector('#ntc-sev').value,
                  preconditions: 'Standard test environment initialized.',
                  steps: '1. Execute configured scenario steps\n2. Assert expected result',
                  expected: m.querySelector('#ntc-exp')?.value.trim() || 'Expected validation passes.',
                  automationRef: 'Pending Agent 03 generation',
                },
              ],
            },
          };
        });
        showToast('New test case added. Re-approve Gate 1 before generating scripts.', 'teal');
      },
    });
  });

  root.querySelector('#a02-regenerate')?.addEventListener('click', async () => {
    const res = await apiAdapter.runAgent('agent02');
    if (!res.ok) showToast(res.error || 'Agent 02 blocked.', 'amber');
    else showToast('Documents regenerated. Review & approve Gate 1.', 'amber');
  });

  root.querySelector('#a02-approve-btn')?.addEventListener('click', async () => {
    await apiAdapter.resolveDocumentApproval({ action: 'approved' });
    showToast(`Document Revision ${store.getState().documents.revision} approved!`, 'teal');
  });

  root.querySelector('#a02-reject-btn')?.addEventListener('click', () => {
    openModal({
      title: `Reject Document Revision ${store.getState().documents.revision}`,
      variant: 'danger',
      confirmLabel: 'Confirm Rejection',
      bodyHtml: `<div class="field"><label class="field-label">Rejection Reason</label><textarea id="rej-doc-reason" class="textarea" placeholder="Specify what needs revision..."></textarea></div>`,
      onConfirm: async (m) => {
        const reason = m.querySelector('#rej-doc-reason')?.value.trim() || 'Changes requested';
        await apiAdapter.resolveDocumentApproval({ action: 'rejected', reason });
        showToast('Document revision rejected.', 'rose');
      },
    });
  });

  root.querySelector('#a02-go-a03')?.addEventListener('click', () => navigateTo('agent03'));

  root.querySelector('#a02-export-csv')?.addEventListener('click', () => {
    const csv = toCsv(store.getState().documents.testCases, [
      { key: 'id', label: 'ID' }, { key: 'reqId', label: 'Requirement' }, { key: 'scenarioId', label: 'Scenario' },
      { key: 'title', label: 'Title' }, { key: 'technique', label: 'Technique' }, { key: 'suite', label: 'Suite' },
      { key: 'priority', label: 'Priority' }, { key: 'severity', label: 'Severity' }, { key: 'expected', label: 'Expected' },
    ]);
    downloadTextFile(`aerotest_test_cases_rev${store.getState().documents.revision}.csv`, csv, 'text/csv;charset=utf-8');
    showToast('Exported CSV test matrix.', 'teal');
  });

  root.querySelector('#a02-export-json')?.addEventListener('click', () => {
    downloadTextFile(`aerotest_documents_rev${store.getState().documents.revision}.json`, JSON.stringify(store.getState().documents, null, 2), 'application/json');
    showToast('Exported JSON documents.', 'teal');
  });
}
