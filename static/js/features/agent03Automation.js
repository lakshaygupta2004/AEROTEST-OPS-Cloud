/**
 * AEROTEST OPS — Agent 03: Automation Engineering IDE Studio & Gate 2 Approval
 * Primary engine: Python Playwright. Secondary engine: Java Selenium + TestNG + Maven + Cucumber.
 * File tree, multi-tabs, syntax highlight, inline code edit, search, diff viewer,
 * locator inspector, validation, downloads, and Gate 2 human approval checkpoint.
 */

import { store, invalidateDownstream } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { highlightCode, computeLineDiff, copyToClipboard, downloadTextFile } from '../core/utils.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';
import { askCopilotContextual } from '../components/copilot.js';

function statusPillClass(st) {
  if (st === 'approved') return 'pill-emerald';
  if (st === 'validated') return 'pill-teal';
  if (st === 'edited' || st === 'outdated') return 'pill-amber';
  return 'pill-indigo';
}

export function renderAgent03(state) {
  const auto = state.automation;
  const apr = state.approvals.automation;
  const engineFiles = auto.files.filter((f) => f.engine === auto.engine);
  const activeFile = engineFiles.find((f) => f.id === state.ui.agent03ActiveFileId) || engineFiles[0];
  const viewMode = state.ui.agent03ViewMode || 'code';
  const search = (state.ui.agent03CodeSearch || '').trim().toLowerCase();
  const isApprovedCurrent = apr.status === 'approved' && apr.approvedRevision === auto.revision;

  const lines = (activeFile?.content || '').split('\n');
  const gutterHtml = lines.map((_, idx) => `<div>${idx + 1}</div>`).join('');
  const diffRows = activeFile ? computeLineDiff(activeFile.originalContent, activeFile.content) : [];

  return `
    <div class="workspace-container view-enter">
      <div class="guided-hint">
        ${icon('sparkles', 16)}
        <div>
          <strong>Step 3 of 6 — Automation Studio &amp; Gate 2 Approval:</strong> Inspect generated Python Playwright or Java Selenium/TestNG scripts, check fragile locators, edit code if needed, and sign off <strong>Automation Revision ${auto.revision}</strong> before running real browser tests.
        </div>
      </div>

      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>03 · Automation Engineering Studio</span>
            <span class="pill mono">Code Rev ${auto.revision}</span>
            <span class="pill ${isApprovedCurrent ? 'pill-emerald' : 'pill-amber'}">Gate 2: ${escapeHtml(apr.status.toUpperCase())}</span>
          </div>
          <p class="view-subtitle">Browser-based IDE supporting primary Python Playwright and secondary Java Selenium / TestNG / Maven / Cucumber generation.</p>
        </div>
        <div class="view-actions">
          <div class="tabs" role="tablist" aria-label="Automation Engine">
            <button type="button" class="tab-btn ${auto.engine === 'playwright' ? 'is-active' : ''}" data-a03-engine="playwright">Python Playwright (Primary)</button>
            <button type="button" class="tab-btn ${auto.engine === 'selenium_java' ? 'is-active' : ''}" data-a03-engine="selenium_java">Java Selenium / TestNG</button>
          </div>
          <button type="button" class="btn" id="a03-generate">${icon('refresh', 14)} ${auto.streaming ? 'Streaming...' : 'Regenerate'}</button>
          <button type="button" class="btn" id="a03-download-bundle">${icon('download', 14)} Project Bundle</button>
        </div>
      </div>

      <!-- Gate 2 Human Approval Banner -->
      <div class="callout ${isApprovedCurrent ? 'callout-teal' : 'callout-amber'}" style="align-items:center;justify-content:space-between;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:12px;">
          ${icon(isApprovedCurrent ? 'shieldCheck' : 'shieldAlert', 20)}
          <div>
            <strong>Human Approval Checkpoint · Gate 2 — Automation Revision ${auto.revision}</strong>
            <div class="secondary" style="margin-top:2px;">
              ${isApprovedCurrent
                ? `Approved by ${escapeHtml(apr.decidedBy)} for Code Rev ${apr.approvedRevision}. Ready for Agent 04 execution.`
                : escapeHtml(apr.reason || 'Review generated or modified automation scripts and approve before execution.')}
            </div>
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          ${!isApprovedCurrent
            ? `<button type="button" class="btn btn-primary" id="a03-approve-btn">${icon('check', 14)} Approve Code Rev ${auto.revision}</button>
               <button type="button" class="btn btn-danger" id="a03-reject-btn">${icon('x', 14)} Reject</button>`
            : `<button type="button" class="btn btn-primary" id="a03-go-a04">Proceed to Agent 04 &rarr;</button>`}
        </div>
      </div>

      <!-- Validation & AI Repair Status Strip -->
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:9px 14px;border-radius:var(--radius-md);background:var(--bg-surface);border:1px solid var(--border-hairline);font-size:var(--text-xs);">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span class="pill ${auto.validationSummary.valid ? 'pill-emerald' : 'pill-rose'}">${auto.validationSummary.valid ? 'SYNTAX VALID' : 'ERRORS DETECTED'}</span>
          <span class="secondary">${escapeHtml(auto.validationSummary.message)}</span>
        </div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn btn-sm" id="a03-validate-btn">${icon('shieldCheck', 12)} Validate Scripts</button>
          <button type="button" class="btn btn-sm btn-amber" id="a03-open-repair">${icon('wrench', 12)} AI Repair (${state.repairs.filter((r) => r.status === 'proposed').length})</button>
          <button type="button" class="btn btn-sm btn-indigo" id="a03-ask-copilot">${icon('sparkles', 12)} Explain in Copilot</button>
        </div>
      </div>

      <!-- IDE Shell -->
      <div class="ide-shell">
        <aside class="ide-explorer" aria-label="Automation File Explorer">
          <div style="padding:10px 12px;border-bottom:1px solid var(--border-hairline);display:flex;justify-content:space-between;align-items:center;">
            <span class="eyebrow">Explorer (${engineFiles.length})</span>
            <span class="mono muted" style="font-size:10px;">${auto.engine === 'playwright' ? 'pytest' : 'maven-17'}</span>
          </div>
          <div style="flex:1;overflow-y:auto;padding:4px 0;">
            ${engineFiles.map((f) => `
              <button type="button" class="ide-file-item ${f.id === activeFile?.id ? 'is-active' : ''}" data-a03-file="${f.id}" title="${escapeHtml(f.path)}">
                <span style="min-width:0;display:flex;flex-direction:column;">
                  <span class="truncate mono" style="font-size:11.5px;">${escapeHtml(f.path.split('/').pop())}</span>
                  <span class="truncate muted" style="font-size:9.5px;">${escapeHtml(f.path.includes('/') ? f.path.slice(0, f.path.lastIndexOf('/')) : 'root')}</span>
                </span>
                <span class="pill ${statusPillClass(f.status)}" style="font-size:9px;padding:1px 6px;flex-shrink:0;">${escapeHtml(f.status)}</span>
              </button>
            `).join('')}
          </div>
          ${activeFile ? `
            <div style="padding:10px 12px;border-top:1px solid var(--border-hairline);font-size:11px;">
              <div class="eyebrow" style="margin-bottom:5px;">Linked Test Cases</div>
              <div style="display:flex;gap:4px;flex-wrap:wrap;">
                ${activeFile.linkedTestCases.length
                  ? activeFile.linkedTestCases.map((tc) => `<span class="pill mono">${escapeHtml(tc)}</span>`).join('')
                  : '<span class="muted">Project config</span>'}
              </div>
            </div>
          ` : ''}
        </aside>

        <section class="ide-editor-pane">
          <!-- Open File Tabs + Mode Controls -->
          <div style="display:flex;align-items:center;justify-content:space-between;background:var(--bg-subtle);border-bottom:1px solid var(--border-hairline);padding-right:10px;flex-wrap:wrap;gap:6px;">
            <div class="ide-tabs" style="border-bottom:none;">
              ${engineFiles.map((f) => `
                <button type="button" class="ide-tab ${f.id === activeFile?.id ? 'is-active' : ''}" data-a03-file="${f.id}">
                  <span>${escapeHtml(f.path.split('/').pop())}</span>
                  <span class="pill ${statusPillClass(f.status)}" style="font-size:9px;padding:0 5px;">${escapeHtml(f.status)}</span>
                </button>
              `).join('')}
            </div>

            <div style="display:flex;align-items:center;gap:5px;padding:4px 0;">
              <input id="a03-code-search" class="input" type="search" style="width:140px;height:26px;font-size:11px;" value="${escapeHtml(state.ui.agent03CodeSearch || '')}" placeholder="Find in file..." />
              <div class="tabs" style="padding:2px;">
                <button type="button" class="tab-btn ${viewMode === 'code' ? 'is-active' : ''}" data-a03-mode="code" style="padding:3px 8px;font-size:11px;">View</button>
                <button type="button" class="tab-btn ${viewMode === 'edit' ? 'is-active' : ''}" data-a03-mode="edit" style="padding:3px 8px;font-size:11px;">Edit</button>
                <button type="button" class="tab-btn ${viewMode === 'diff' ? 'is-active' : ''}" data-a03-mode="diff" style="padding:3px 8px;font-size:11px;">Diff</button>
                <button type="button" class="tab-btn ${viewMode === 'locators' ? 'is-active' : ''}" data-a03-mode="locators" style="padding:3px 8px;font-size:11px;">Locators (${activeFile?.locators.length || 0})</button>
              </div>
              <button type="button" class="btn btn-sm" id="a03-copy-file" title="Copy file">${icon('copy', 12)}</button>
              <button type="button" class="btn btn-sm" id="a03-dl-file" title="Download file">${icon('download', 12)}</button>
            </div>
          </div>

          <!-- Editor Body -->
          ${activeFile ? (
            viewMode === 'edit' ? `
              <div style="display:flex;flex-direction:column;flex:1;">
                <textarea id="a03-code-editor" class="code-textarea" spellcheck="false">${escapeHtml(activeFile.content)}</textarea>
                <div style="display:flex;justify-content:space-between;align-items:center;padding:8px 14px;border-top:1px solid var(--border-hairline);background:var(--bg-subtle);font-size:var(--text-xs);">
                  <span class="muted">Saving edits bumps Automation Revision and invalidates prior Gate 2 approval.</span>
                  <div style="display:flex;gap:8px;">
                    <button type="button" class="btn btn-sm" data-a03-mode="code">Cancel</button>
                    <button type="button" class="btn btn-sm btn-primary" id="a03-save-code">${icon('check', 13)} Save Script</button>
                  </div>
                </div>
              </div>
            ` : viewMode === 'diff' ? `
              <div style="padding:12px;overflow:auto;max-height:460px;font-family:var(--font-mono);font-size:12px;">
                <div class="eyebrow" style="margin-bottom:8px;">Revision Comparison — Baseline vs Current (${escapeHtml(activeFile.path)})</div>
                ${diffRows.map((row) => `
                  <span class="diff-${row.type}">${row.type === 'add' ? '+ ' : row.type === 'del' ? '- ' : '  '}${escapeHtml(row.text)}</span>
                `).join('')}
              </div>
            ` : viewMode === 'locators' ? `
              <div style="padding:14px;">
                <div class="eyebrow" style="margin-bottom:10px;">Locator Stability Inspector — ${escapeHtml(activeFile.path)}</div>
                ${activeFile.locators.length ? `
                  <table class="data-table">
                    <thead><tr><th>Symbol</th><th>Selector</th><th>Stability</th><th>Used In</th></tr></thead>
                    <tbody>
                      ${activeFile.locators.map((loc) => `
                        <tr>
                          <td class="mono">${escapeHtml(loc.name)}</td>
                          <td class="mono">${escapeHtml(loc.selector)}</td>
                          <td><span class="pill ${loc.stability === 'high' ? 'pill-emerald' : loc.stability === 'medium' ? 'pill-amber' : 'pill-rose'}">${escapeHtml(loc.stability.toUpperCase())}</span></td>
                          <td class="mono muted">${escapeHtml(loc.usedIn)}</td>
                        </tr>
                      `).join('')}
                    </tbody>
                  </table>
                ` : '<div class="empty-state">No UI locators declared in this configuration file.</div>'}
              </div>
            ` : `
              <div class="code-surface">
                <div class="code-gutter">${gutterHtml}</div>
                <pre class="code-pre">${highlightCode(activeFile.content, activeFile.language, search)}</pre>
              </div>
            `
          ) : '<div class="empty-state">No scripts generated for this engine yet.</div>'}
        </section>
      </div>
    </div>
  `;
}

export function bindAgent03Events(root, state) {
  root.querySelectorAll('[data-a03-engine]').forEach((b) => {
    b.addEventListener('click', () => {
      const eng = b.dataset.a03Engine;
      const firstFile = store.getState().automation.files.find((f) => f.engine === eng);
      store.setState((s) => ({
        ...s,
        automation: { ...s.automation, engine: eng },
        executionConfig: { ...s.executionConfig, engine: eng },
        ui: { ...s.ui, agent03ActiveFileId: firstFile?.id || null, agent03ViewMode: 'code' },
      }));
    });
  });

  root.querySelectorAll('[data-a03-file]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ agent03ActiveFileId: b.dataset.a03File, agent03ViewMode: 'code' }));
  });

  root.querySelectorAll('[data-a03-mode]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ agent03ViewMode: b.dataset.a03Mode }));
  });

  root.querySelector('#a03-code-search')?.addEventListener('input', (e) => store.updateUi({ agent03CodeSearch: e.target.value }));

  const getActiveFile = () => {
    const st = store.getState();
    return st.automation.files.find((f) => f.id === st.ui.agent03ActiveFileId) || st.automation.files.find((f) => f.engine === st.automation.engine);
  };

  root.querySelector('#a03-copy-file')?.addEventListener('click', async () => {
    const f = getActiveFile();
    if (f) {
      await copyToClipboard(f.content);
      showToast(`Copied ${f.path} to clipboard.`, 'teal');
    }
  });

  root.querySelector('#a03-dl-file')?.addEventListener('click', () => {
    const f = getActiveFile();
    if (f) {
      downloadTextFile(f.path.split('/').pop(), f.content);
      showToast(`Downloaded ${f.path.split('/').pop()}.`, 'teal');
    }
  });

  root.querySelector('#a03-download-bundle')?.addEventListener('click', () => {
    const st = store.getState();
    const files = st.automation.files.filter((f) => f.engine === st.automation.engine);
    const manifest = files.map((f) => `===== FILE: ${f.path} (Rev ${f.revision}) =====\n${f.content}\n`).join('\n');
    downloadTextFile(`aerotest_${st.automation.engine}_rev${st.automation.revision}_bundle.txt`, manifest);
    showToast('Downloaded project source bundle (ZIP archive is packaged by Flask backend in live mode).', 'teal');
  });

  root.querySelector('#a03-save-code')?.addEventListener('click', () => {
    const editor = root.querySelector('#a03-code-editor');
    const f = getActiveFile();
    if (!editor || !f) return;
    const nextCode = editor.value;
    store.setState((s) => {
      const nextRev = s.automation.revision + 1;
      const wasApproved = s.approvals.automation.status === 'approved';
      const cascaded = invalidateDownstream(s, 'agent04', `Script ${f.path} edited manually`);
      return {
        ...s,
        agents: cascaded.agents,
        automation: {
          ...s.automation,
          revision: nextRev,
          files: s.automation.files.map((item) =>
            item.id === f.id
              ? {
                  ...item,
                  content: nextCode,
                  revision: nextRev,
                  status: 'edited',
                  history: [{ rev: nextRev, at: new Date().toISOString(), author: 'Lakshay Gupta', note: 'Manual IDE edit' }, ...item.history],
                }
              : item
          ),
        },
        approvals: {
          ...s.approvals,
          automation: {
            ...s.approvals.automation,
            status: wasApproved ? 'outdated' : 'pending',
            revision: nextRev,
            reason: `Script ${f.path} edited manually. Renewed Gate 2 approval required for Rev ${nextRev}.`,
          },
        },
        ui: { ...s.ui, agent03ViewMode: 'code', unsavedChanges: false },
      };
    });
    showToast(`Saved ${f.path} -> Code Rev ${store.getState().automation.revision}. Re-approve Gate 2 before execution.`, 'amber', 4500);
  });

  root.querySelector('#a03-validate-btn')?.addEventListener('click', () => {
    const f = getActiveFile();
    const hasFragile = (f?.content || '').includes('#checkout-submit-primary');
    store.setState((s) => ({
      ...s,
      automation: {
        ...s.automation,
        validationSummary: {
          valid: true,
          errors: 0,
          warnings: hasFragile ? 1 : 0,
          message: hasFragile
            ? 'Syntax valid. Warning: Fragile ID selector #checkout-submit-primary detected (AI Repair fix available).'
            : 'All syntax and selector checks passed cleanly with 0 warnings.',
        },
      },
    }));
    showToast('Script validation completed.', 'teal');
  });

  root.querySelector('#a03-open-repair')?.addEventListener('click', () => store.updateUi({ activeDock: 'repair' }));
  root.querySelector('#a03-ask-copilot')?.addEventListener('click', () => {
    const f = getActiveFile();
    askCopilotContextual(`Explain the active automation file ${f?.path || 'test_checkout_flow.py'} and any fragile locators.`, 'run');
  });

  root.querySelector('#a03-generate')?.addEventListener('click', async () => {
    const res = await apiAdapter.runAgent('agent03');
    if (!res.ok) showToast(res.error || 'Agent 03 blocked by prerequisite.', 'amber', 4500);
    else showToast('Automation scripts regenerated. Review Gate 2 approval.', 'amber');
  });

  root.querySelector('#a03-approve-btn')?.addEventListener('click', async () => {
    await apiAdapter.resolveAutomationApproval({ action: 'approved' });
    showToast(`Automation Revision ${store.getState().automation.revision} approved!`, 'teal');
  });

  root.querySelector('#a03-reject-btn')?.addEventListener('click', () => {
    openModal({
      title: `Reject Automation Revision ${store.getState().automation.revision}`,
      variant: 'danger',
      confirmLabel: 'Confirm Rejection',
      bodyHtml: `<div class="field"><label class="field-label">Rejection Reason</label><textarea id="rej-code-reason" class="textarea" placeholder="Explain required script changes..."></textarea></div>`,
      onConfirm: async (m) => {
        const reason = m.querySelector('#rej-code-reason')?.value.trim() || 'Script revision requested';
        await apiAdapter.resolveAutomationApproval({ action: 'rejected', reason });
        showToast('Automation scripts rejected.', 'rose');
      },
    });
  });

  root.querySelector('#a03-go-a04')?.addEventListener('click', () => navigateTo('agent04'));
}
