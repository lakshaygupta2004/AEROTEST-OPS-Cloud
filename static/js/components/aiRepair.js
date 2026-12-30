/**
 * AEROTEST OPS — Floating AI Repair Diagnostic Assistant
 * Active across the workflow. Never weakens assertions. Accepting repairs on approved
 * scripts automatically invalidates Gate 2 approval and prompts renewed sign-off.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { showToast } from './toast.js';

export function renderAiRepairWindow(state) {
  const repairs = state.repairs || [];
  const pendingCount = repairs.filter((r) => r.status === 'proposed').length;

  return `
    <div class="dock-window" role="dialog" aria-label="AI Repair Assistant">
      <div class="modal-header" style="padding:12px 16px;">
        <div style="display:flex;align-items:center;gap:8px;">
          ${icon('wrench', 16)}
          <div>
            <strong style="font-size:var(--text-sm);">AI Repair Diagnostics</strong>
            <div class="eyebrow">${pendingCount} proposed · Assertion-safe</div>
          </div>
        </div>
        <button type="button" class="btn btn-ghost btn-icon" data-close-dock aria-label="Close AI Repair">${icon('x', 15)}</button>
      </div>
      <div style="flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:12px;">
        <div class="callout callout-indigo" style="padding:9px 11px;">
          <div>
            <strong>Integrity Policy:</strong> AI Repair updates broken locators/waits only and never weakens test assertions. Accepting a patch on an approved script invalidates Gate 2 approval.
          </div>
        </div>

        ${repairs.map((rep) => `
          <div class="panel" style="padding:12px;gap:9px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
              <div style="display:flex;align-items:center;gap:6px;">
                <span class="mono" style="font-weight:700;font-size:11px;">${escapeHtml(rep.id)}</span>
                <span class="pill ${rep.status === 'proposed' ? 'pill-amber' : rep.status === 'accepted' ? 'pill-emerald' : 'pill-rose'}">${escapeHtml(rep.status.toUpperCase())}</span>
                <span class="demo-badge">DEMO</span>
              </div>
              <span class="mono muted" style="font-size:10.5px;">${Math.round(rep.confidence * 100)}% conf · ${escapeHtml(rep.testId)}</span>
            </div>

            <div style="font-size:var(--text-xs);">
              <strong>${escapeHtml(rep.classification)}</strong> · <span class="secondary">${escapeHtml(rep.agent)}</span>
              <p class="secondary" style="margin-top:4px;">${escapeHtml(rep.problem)}</p>
            </div>

            <div style="font-size:11px;">
              <div class="eyebrow" style="margin-bottom:3px;">DOM Evidence</div>
              <pre style="margin:0;padding:7px 9px;border-radius:6px;background:var(--bg-code);border:1px solid var(--border-hairline);white-space:pre-wrap;word-break:break-word;font-size:10.5px;"><code>${escapeHtml(rep.domEvidence)}</code></pre>
            </div>

            <div style="font-size:11px;">
              <div class="eyebrow" style="margin-bottom:3px;">Proposed Diff · ${escapeHtml(rep.filePath)}</div>
              <div style="border-radius:6px;overflow:hidden;border:1px solid var(--border-hairline);font-family:var(--font-mono);font-size:10.5px;">
                <span class="diff-del">- ${escapeHtml(rep.beforeSnippet.trim())}</span>
                <span class="diff-add">+ ${escapeHtml(rep.afterSnippet.trim())}</span>
              </div>
            </div>

            <div class="muted" style="font-size:10.5px;">${escapeHtml(rep.assertionIntegrityNote)}</div>

            ${rep.status === 'proposed' ? `
              <div style="display:flex;gap:8px;flex-wrap:wrap;padding-top:4px;">
                <button type="button" class="btn btn-sm btn-primary" data-repair-accept="${escapeHtml(rep.id)}">${icon('check', 13)} Accept & Re-Approve</button>
                <button type="button" class="btn btn-sm btn-danger" data-repair-reject="${escapeHtml(rep.id)}">${icon('x', 13)} Reject</button>
                <button type="button" class="btn btn-sm" data-repair-inspect="${escapeHtml(rep.fileId)}">Inspect File</button>
              </div>
            ` : ''}
          </div>
        `).join('')}
      </div>
    </div>
  `;
}

export function bindAiRepairEvents(root) {
  root.querySelectorAll('[data-repair-accept]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const id = btn.dataset.repairAccept;
      await apiAdapter.resolveRepair(id, 'accepted');
      showToast('Repair applied. Gate 2 approval invalidated — re-approve in Automation Studio or Approval Center.', 'amber', 5000);
    });
  });

  root.querySelectorAll('[data-repair-reject]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      await apiAdapter.resolveRepair(btn.dataset.repairReject, 'rejected');
      showToast('Repair proposal rejected.', 'teal');
    });
  });

  root.querySelectorAll('[data-repair-inspect]').forEach((btn) => {
    btn.addEventListener('click', () => {
      store.updateUi({ agent03ActiveFileId: btn.dataset.repairInspect, agent03ViewMode: 'diff', activeDock: null });
      navigateTo('agent03');
    });
  });
}
