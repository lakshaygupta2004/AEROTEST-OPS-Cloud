/**
 * AEROTEST OPS — Unified Approval Center
 * Manages Gate 1 (Documents), Gate 2 (Automation), AI Repair patches, and Approval Audit History.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatTimestamp } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

export function renderApprovals(state) {
  const docApr = state.approvals.documents;
  const autoApr = state.approvals.automation;
  const pendingRepairs = state.repairs.filter((r) => r.status === 'proposed');

  const docCurrent = docApr.status === 'approved' && docApr.approvedRevision === state.documents.revision;
  const autoCurrent = autoApr.status === 'approved' && autoApr.approvedRevision === state.automation.revision;

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Approval Center</span>
            <span class="pill ${docCurrent && autoCurrent && !pendingRepairs.length ? 'pill-emerald' : 'pill-amber'}">
              ${(!docCurrent ? 1 : 0) + (!autoCurrent ? 1 : 0) + pendingRepairs.length} Action(s) Needed
            </span>
          </div>
          <p class="view-subtitle">Human-in-the-loop governance for Test Design Documents, Automation Scripts, and AI Repair code patches.</p>
        </div>
      </div>

      <div class="grid-2">
        <!-- Gate 1 Card -->
        <div class="panel" style="border-color:${docCurrent ? 'var(--accent-teal-border)' : 'var(--accent-amber-border)'};">
          <div class="panel-header">
            <div class="panel-title">${icon('shieldCheck', 16)}<span>Gate 1 · Test Design Documents</span></div>
            <span class="pill ${docCurrent ? 'pill-emerald' : 'pill-amber'}">${escapeHtml(docApr.status.toUpperCase())}</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;font-size:var(--text-xs);">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <span class="pill mono">Current: Doc Rev ${state.documents.revision}</span>
              <span class="pill mono">Approved: ${docApr.approvedRevision ? `Rev ${docApr.approvedRevision}` : 'None'}</span>
              <span class="pill">${state.documents.testCases.length} Test Cases</span>
            </div>
            <p class="secondary">${escapeHtml(docApr.reason || 'Awaiting reviewer sign-off.')}</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" data-apr-approve="gate1" ${docCurrent ? 'disabled' : ''}>${icon('check', 13)} Approve Rev ${state.documents.revision}</button>
              <button type="button" class="btn btn-danger" data-apr-reject="gate1">${icon('x', 13)} Reject</button>
              <button type="button" class="btn" data-nav="agent02">Inspect Documents</button>
            </div>
          </div>
        </div>

        <!-- Gate 2 Card -->
        <div class="panel" style="border-color:${autoCurrent ? 'var(--accent-teal-border)' : 'var(--accent-amber-border)'};">
          <div class="panel-header">
            <div class="panel-title">${icon('code', 16)}<span>Gate 2 · Automation Scripts</span></div>
            <span class="pill ${autoCurrent ? 'pill-emerald' : 'pill-amber'}">${escapeHtml(autoApr.status.toUpperCase())}</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;font-size:var(--text-xs);">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <span class="pill mono">Current: Code Rev ${state.automation.revision}</span>
              <span class="pill mono">Approved: ${autoApr.approvedRevision ? `Rev ${autoApr.approvedRevision}` : 'None'}</span>
              <span class="pill">${escapeHtml(state.automation.engine === 'playwright' ? 'Python Playwright' : 'Java Selenium')}</span>
            </div>
            <p class="secondary">${escapeHtml(autoApr.reason || 'Awaiting code sign-off prior to browser execution.')}</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-primary" data-apr-approve="gate2" ${autoCurrent ? 'disabled' : ''}>${icon('check', 13)} Approve Rev ${state.automation.revision}</button>
              <button type="button" class="btn btn-danger" data-apr-reject="gate2">${icon('x', 13)} Reject</button>
              <button type="button" class="btn" data-nav="agent03">Inspect Code IDE</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Pending AI Repair Approvals -->
      <div class="panel">
        <div class="panel-header">
          <div class="panel-title">${icon('wrench', 15)}<span>Pending AI Repair Patch Approvals (${pendingRepairs.length})</span></div>
        </div>
        <div class="panel-body" style="display:flex;flex-direction:column;gap:10px;">
          ${pendingRepairs.length ? pendingRepairs.map((r) => `
            <div class="panel" style="padding:12px;gap:8px;background:var(--bg-elevated);">
              <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
                <div><strong>${escapeHtml(r.id)} · ${escapeHtml(r.classification)}</strong> <span class="mono muted">(${escapeHtml(r.filePath)})</span></div>
                <span class="pill pill-amber">Invalidates Gate 2 upon acceptance</span>
              </div>
              <p class="secondary" style="font-size:var(--text-xs);">${escapeHtml(r.problem)}</p>
              <div style="border-radius:6px;overflow:hidden;border:1px solid var(--border-hairline);font-family:var(--font-mono);font-size:11px;">
                <span class="diff-del">- ${escapeHtml(r.beforeSnippet.trim())}</span>
                <span class="diff-add">+ ${escapeHtml(r.afterSnippet.trim())}</span>
              </div>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn btn-sm btn-primary" data-apr-repair-accept="${r.id}">Accept Patch</button>
                <button type="button" class="btn btn-sm btn-danger" data-apr-repair-reject="${r.id}">Reject Patch</button>
              </div>
            </div>
          `).join('') : '<div class="muted" style="font-size:var(--text-xs);">No pending AI Repair patches awaiting review.</div>'}
        </div>
      </div>

      <!-- Audit Log -->
      <div class="panel">
        <div class="panel-header"><div class="panel-title">${icon('history', 15)}<span>Approval Audit History</span></div></div>
        <div class="panel-body-flush">
          <table class="data-table">
            <thead><tr><th>Checkpoint</th><th>Revision</th><th>Decision</th><th>Reviewer</th><th>Note</th><th>Time</th></tr></thead>
            <tbody>
              ${state.approvals.history.map((h) => `
                <tr>
                  <td><strong>${escapeHtml(h.gate)}</strong></td>
                  <td class="mono">Rev ${h.revision}</td>
                  <td><span class="pill ${h.action === 'approved' ? 'pill-emerald' : 'pill-rose'}">${escapeHtml(h.action.toUpperCase())}</span></td>
                  <td>${escapeHtml(h.actor)}</td>
                  <td class="secondary">${escapeHtml(h.note)}</td>
                  <td class="mono muted">${formatTimestamp(h.at)}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;
}

export function bindApprovalsEvents(root) {
  root.querySelectorAll('[data-apr-approve]').forEach((b) => {
    b.addEventListener('click', async () => {
      if (b.dataset.aprApprove === 'gate1') await apiAdapter.resolveDocumentApproval({ action: 'approved' });
      else await apiAdapter.resolveAutomationApproval({ action: 'approved' });
      showToast('Approval recorded.', 'teal');
    });
  });

  root.querySelectorAll('[data-apr-reject]').forEach((b) => {
    b.addEventListener('click', () => {
      const gate = b.dataset.aprReject;
      openModal({
        title: `Reject ${gate === 'gate1' ? 'Gate 1 Documents' : 'Gate 2 Automation'}`,
        variant: 'danger',
        confirmLabel: 'Confirm Rejection',
        bodyHtml: `<div class="field"><label class="field-label">Reason for Rejection</label><textarea id="apr-rej-note" class="textarea" placeholder="Explain required changes..."></textarea></div>`,
        onConfirm: async (m) => {
          const reason = m.querySelector('#apr-rej-note')?.value.trim() || 'Rejected by reviewer';
          if (gate === 'gate1') await apiAdapter.resolveDocumentApproval({ action: 'rejected', reason });
          else await apiAdapter.resolveAutomationApproval({ action: 'rejected', reason });
          showToast('Rejection recorded.', 'rose');
        },
      });
    });
  });

  root.querySelectorAll('[data-apr-repair-accept]').forEach((b) => {
    b.addEventListener('click', async () => {
      await apiAdapter.resolveRepair(b.dataset.aprRepairAccept, 'accepted');
      showToast('Patch accepted. Re-approve Gate 2 above before running execution.', 'amber', 5000);
    });
  });

  root.querySelectorAll('[data-apr-repair-reject]').forEach((b) => {
    b.addEventListener('click', async () => {
      await apiAdapter.resolveRepair(b.dataset.aprRepairReject, 'rejected');
      showToast('Patch rejected.', 'teal');
    });
  });

  root.querySelectorAll('[data-nav]').forEach((b) => {
    b.addEventListener('click', () => navigateTo(b.dataset.nav));
  });
}
