/**
 * AEROTEST OPS — Agent 04: Signature Integrated Execution Studio (V3)
 * Combines Test Queue + Integrated Live Browser + Browser DevTools + Integrated Terminal
 * + Synchronized Replay Scrubber + Resizable Split Panes + Execution Presets & Filters.
 */

import { store, buildReplayFramesForAttempt } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatDuration } from '../core/utils.js';
import { attachVerticalSplitter, attachHorizontalSplitter } from '../core/splitPane.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { navigateTo } from '../core/router.js';
import { renderIntegratedBrowser, bindIntegratedBrowserEvents } from '../components/integratedBrowser.js';
import { renderIntegratedTerminal, bindIntegratedTerminalEvents } from '../components/integratedTerminal.js';
import { askCopilotContextual } from '../components/copilot.js';
import { showToast } from '../components/toast.js';

let replayIntervalId = null;

function stopReplayTimer() {
  if (replayIntervalId) {
    clearInterval(replayIntervalId);
    replayIntervalId = null;
  }
}

function syncReplayStep(idx) {
  const st = store.getState();
  const frames = st.replay.frames;
  if (!frames.length) return;
  const clamped = Math.max(0, Math.min(frames.length - 1, idx));
  const f = frames[clamped];
  store.setState((s) => ({
    ...s,
    replay: { ...s.replay, stepIndex: clamped },
    browser: { ...s.browser, highlightedSelector: f.highlight || s.browser.highlightedSelector },
    ui: { ...s.ui, agent04SelectedTestId: f.testId || s.ui.agent04SelectedTestId },
  }));
}

export function renderAgent04(state) {
  const exec = state.execution;
  const cfg = state.executionConfig;
  const matchedTests = apiAdapter.getFilteredTestCases(state);
  const attempts = exec.attempts || [];
  const attemptIdx = Math.min(state.ui.agent04SelectedAttemptIdx || 0, Math.max(0, attempts.length - 1));
  const activeAttempt = attempts[attemptIdx] || null;
  const selectedTestId = state.ui.agent04SelectedTestId || activeAttempt?.results[0]?.testId || null;

  const passed = activeAttempt ? activeAttempt.results.filter((r) => r.status === 'passed').length : 0;
  const failed = activeAttempt ? activeAttempt.results.filter((r) => r.status === 'failed').length : 0;
  const skipped = activeAttempt ? activeAttempt.results.filter((r) => r.status === 'skipped').length : 0;
  const eligibility = apiAdapter.checkAgentEligibility('agent04', state);

  const isStudioFs = state.ui.execFullscreenPanel === 'studio';
  const queueCollapsed = Boolean(state.ui.execQueueCollapsed);
  const replay = state.replay;
  const curFrame = replay.frames[replay.stepIndex] || null;

  return `
    <div class="exec-studio-root view-enter ${isStudioFs ? 'is-fullscreen-studio' : ''}">
      <!-- Compact Studio Header & Runtime Controls -->
      <div class="view-header" style="gap:10px;">
        <div class="view-title-group">
          <div class="view-title">
            <span>04 · Integrated Execution Studio</span>
            <span class="pill ${exec.running ? 'pill-teal' : 'pill-emerald'}">${exec.running ? 'EXECUTING' : `${attempts.length} ATTEMPT(S)`}</span>
            <span class="pill mono">Code Rev ${state.automation.revision}</span>
            <span class="pill ${matchedTests.length > 0 ? 'pill-teal' : 'pill-rose'}">${matchedTests.length}/${state.documents.testCases.length} Matched</span>
          </div>
        </div>

        <div class="view-actions">
          ${exec.running
            ? `<button type="button" class="btn btn-danger btn-sm" id="a04-cancel-btn">${icon('stop', 13)} Cancel</button>`
            : `<button type="button" class="btn btn-primary btn-sm" id="a04-run-btn" ${!eligibility.eligible || matchedTests.length === 0 ? 'disabled' : ''}>
                 ${icon('play', 13)} Run Matched (${matchedTests.length})
               </button>`}
          ${activeAttempt ? `
            <button type="button" class="btn btn-sm" id="a04-rerun-failed" ${failed === 0 || exec.running ? 'disabled' : ''}>${icon('refresh', 12)} Rerun Failed (${failed})</button>
            <button type="button" class="btn btn-sm" id="a04-rerun-skipped" ${skipped === 0 || exec.running ? 'disabled' : ''}>Rerun Skipped (${skipped})</button>
            <button type="button" class="btn btn-sm" id="a04-rerun-all" ${exec.running ? 'disabled' : ''}>Rerun All</button>
          ` : ''}
          <button type="button" class="btn btn-sm ${state.ui.agent04ShowSettingsDrawer ? 'btn-indigo' : ''}" id="a04-toggle-settings">${icon('sliders', 12)} Settings &amp; Presets</button>
          <button type="button" class="btn btn-sm btn-indigo" id="a04-dock-copilot" title="Dock AI Copilot alongside Execution Studio">${icon('panelRight', 12)} Copilot Sidecar</button>
          <button type="button" class="btn btn-sm" id="a04-restore-layout" title="Restore default split sizes">Reset Layout</button>
          <button type="button" class="btn btn-sm ${isStudioFs ? 'btn-primary' : ''}" id="a04-fullscreen-studio">${icon(isStudioFs ? 'minimize' : 'maximize', 12)} ${isStudioFs ? 'Exit FS' : 'Studio FS'}</button>
        </div>
      </div>

      ${!eligibility.eligible ? `
        <div class="callout callout-amber" style="padding:9px 12px;">
          ${icon('alert', 15)}
          <div style="flex:1;display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span><strong>Execution Blocked:</strong> ${escapeHtml(eligibility.reason)}</span>
            <button type="button" class="btn btn-sm btn-primary" id="a04-fix-gate2">Open Gate 2 Approval</button>
          </div>
        </div>
      ` : ''}

      <!-- Collapsible Execution Settings & Presets Drawer -->
      ${state.ui.agent04ShowSettingsDrawer ? `
        <div class="panel" style="padding:12px 14px;gap:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              ${state.executionPresets.map((p) => `
                <button type="button" class="btn btn-sm ${cfg.activePresetId === p.id ? 'btn-primary' : ''}" data-exec-preset="${p.id}">${escapeHtml(p.name)}</button>
              `).join('')}
            </div>
            <span class="muted" style="font-size:11px;">Pause: ${exec.supportsPause ? 'Supported' : 'Runner does not support mid-step pause'}</span>
          </div>

          <div class="grid-4">
            <div class="field"><label class="field-label" for="cfg-browser">Browser</label><select id="cfg-browser" class="select">${['chromium', 'firefox', 'webkit', 'edge'].map((b) => `<option value="${b}" ${cfg.browser === b ? 'selected' : ''}>${b.toUpperCase()}</option>`).join('')}</select></div>
            <div class="field"><label class="field-label" for="cfg-headed">Display</label><select id="cfg-headed" class="select"><option value="false" ${!cfg.headed ? 'selected' : ''}>Headless</option><option value="true" ${cfg.headed ? 'selected' : ''}>Headed</option></select></div>
            <div class="field"><label class="field-label" for="cfg-suite">Suite</label><select id="cfg-suite" class="select">${['ALL', 'Smoke', 'Sanity', 'Regression', 'Functional', 'Integration'].map((s) => `<option value="${s}" ${cfg.suite === s ? 'selected' : ''}>${s === 'ALL' ? 'All Suites' : s}</option>`).join('')}</select></div>
            <div class="field"><label class="field-label" for="cfg-prio">Priority</label><select id="cfg-prio" class="select">${['ALL', 'P0', 'P1', 'P2', 'P3', 'P4'].map((p) => `<option value="${p}" ${cfg.priority === p ? 'selected' : ''}>${p === 'ALL' ? 'All P0–P4' : p}</option>`).join('')}</select></div>
          </div>

          ${matchedTests.length === 0 ? `
            <div class="callout callout-rose" style="padding:8px 12px;">
              ${icon('alert', 14)}
              <div><strong>Zero Test Cases Match Filters:</strong> Execution is intentionally blocked so AEROTEST OPS never silently runs the full suite.</div>
            </div>
          ` : ''}
        </div>
      ` : ''}

      <!-- Synchronized Execution Replay Bar (Browser + Terminal + Queue + Assertions + Repair) -->
      <div class="replay-bar" role="region" aria-label="Synchronized Execution Replay Controls">
        <div style="display:flex;align-items:center;gap:4px;">
          <span class="demo-badge" style="font-size:9px;">REPLAY</span>
          <button type="button" class="btn btn-sm btn-icon" style="width:26px;height:26px;" id="rep-prev" title="Previous step" ${replay.stepIndex <= 0 ? 'disabled' : ''}>${icon('skipBack', 12)}</button>
          <button type="button" class="btn btn-sm btn-primary" style="height:26px;padding:0 10px;" id="rep-play-pause">
            ${icon(replay.playing ? 'pause' : 'play', 12)} ${replay.playing ? 'Pause' : 'Play'}
          </button>
          <button type="button" class="btn btn-sm btn-icon" style="width:26px;height:26px;" id="rep-next" title="Next step" ${replay.stepIndex >= replay.frames.length - 1 ? 'disabled' : ''}>${icon('skipForward', 12)}</button>
        </div>

        <input id="rep-scrubber" class="replay-scrubber" type="range" min="0" max="${Math.max(0, replay.frames.length - 1)}" value="${replay.stepIndex}" aria-label="Execution replay timeline scrubber" />

        <div style="display:flex;align-items:center;gap:6px;font-size:11px;flex-wrap:wrap;">
          <span class="mono">Step ${replay.stepIndex + 1}/${replay.frames.length}</span>
          ${curFrame ? `
            <span class="pill ${curFrame.status === 'passed' ? 'pill-emerald' : curFrame.status === 'failed' ? 'pill-rose' : 'pill-amber'} mono">${escapeHtml(curFrame.testId)} · ${escapeHtml(curFrame.phase)}</span>
            <span class="secondary truncate" style="max-width:250px;">${escapeHtml(curFrame.assertion)}</span>
          ` : ''}
          <select id="rep-speed" class="select mono" style="width:58px;height:24px;padding:0 5px;font-size:10.5px;" aria-label="Replay speed">
            ${[0.5, 1, 2].map((sp) => `<option value="${sp}" ${replay.speed === sp ? 'selected' : ''}>${sp}x</option>`).join('')}
          </select>
        </div>
      </div>

      <!-- SIGNATURE 3-PANE RESIZABLE EXECUTION WORKSPACE -->
      <div class="exec-studio-grid" id="exec-studio-grid">
        <div class="exec-top-row" id="exec-top-row">
          <!-- Pane 1: Test Execution Queue + Attempt History -->
          <aside class="exec-queue-pane ${queueCollapsed ? 'is-collapsed' : ''}" id="exec-queue-pane" style="width:${state.ui.execSplitLeftPct}%;">
            ${queueCollapsed ? `
              <button type="button" class="btn btn-ghost btn-icon" id="a04-toggle-queue" title="Expand test queue">${icon('chevronRight', 15)}</button>
            ` : `
              <div style="display:flex;align-items:center;justify-content:space-between;padding:7px 10px;border-bottom:1px solid var(--border-hairline);background:var(--bg-surface);">
                <div style="display:flex;align-items:center;gap:6px;min-width:0;">
                  <strong style="font-size:12px;">Test Queue</strong>
                  <span class="mono muted" style="font-size:10.5px;">${passed}P/${failed}F/${skipped}S</span>
                </div>
                <div style="display:flex;align-items:center;gap:4px;">
                  ${attempts.length > 1 ? `
                    <select id="a04-attempt-select" class="select mono" style="width:auto;height:24px;padding:0 6px;font-size:10.5px;" aria-label="Select execution attempt">
                      ${attempts.map((att, idx) => `<option value="${idx}" ${idx === attemptIdx ? 'selected' : ''}>Attempt #${att.attemptNumber} (Rev ${att.codeRevision})</option>`).join('')}
                    </select>
                  ` : `<span class="pill mono" style="font-size:9.5px;">Attempt #${activeAttempt?.attemptNumber || 1}</span>`}
                  <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="a04-toggle-queue" title="Collapse queue">${icon('chevronLeft', 14)}</button>
                </div>
              </div>

              <div style="flex:1;overflow-y:auto;">
                ${activeAttempt && activeAttempt.results.length ? activeAttempt.results.map((r) => `
                  <div class="${r.testId === selectedTestId ? 'is-selected' : ''}" data-select-res="${r.testId}"
                    style="padding:8px 10px;border-bottom:1px solid var(--border-hairline);cursor:pointer;background:${r.testId === selectedTestId ? 'var(--accent-teal-soft)' : 'transparent'};">
                    <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;">
                      <span class="mono" style="font-size:11.5px;font-weight:700;white-space:nowrap;">${escapeHtml(r.testId)}</span>
                      <div style="display:flex;align-items:center;gap:5px;">
                        <span class="mono muted" style="font-size:10px;">${r.durationMs ? `${(r.durationMs / 1000).toFixed(1)}s` : '—'}</span>
                        <span class="pill ${r.status === 'passed' ? 'pill-emerald' : r.status === 'failed' ? 'pill-rose' : 'pill-amber'}" style="font-size:9px;padding:1px 6px;">${escapeHtml(r.status.toUpperCase())}</span>
                      </div>
                    </div>
                    <div style="font-size:11.5px;margin-top:3px;line-height:1.35;">${escapeHtml(r.title)}</div>
                    ${r.negativeExpectedPass ? `<span class="pill pill-indigo" style="margin-top:4px;font-size:9.5px;">Negative Test PASS (Expected Rejection)</span>` : ''}
                    ${r.error ? `
                      <div style="color:var(--accent-rose);font-size:10.5px;margin-top:4px;">${escapeHtml(r.error.slice(0, 110))}...</div>
                      <div style="display:flex;gap:5px;margin-top:5px;">
                        <button type="button" class="btn btn-sm btn-amber" style="height:22px;font-size:10px;" data-q-repair="${r.testId}">AI Repair</button>
                        <button type="button" class="btn btn-sm btn-indigo" style="height:22px;font-size:10px;" data-q-copilot="${r.testId}">Ask Copilot</button>
                      </div>
                    ` : ''}
                  </div>
                `).join('') : '<div class="empty-state" style="padding:20px;">No attempt results yet.</div>'}
              </div>
            `}
          </aside>

          <!-- Resizable Vertical Splitter -->
          <div class="splitter-v" id="exec-splitter-v" role="separator" aria-orientation="vertical" title="Drag to resize queue / browser (double-click to reset)"></div>

          <!-- Pane 2: Integrated Live Browser + Browser DevTools -->
          ${renderIntegratedBrowser(state)}
        </div>

        <!-- Resizable Horizontal Splitter -->
        <div class="splitter-h" id="exec-splitter-h" role="separator" aria-orientation="horizontal" title="Drag to resize browser / terminal (double-click to reset)"></div>

        <!-- Pane 3: Integrated Terminal Emulator & 8-Tab Console -->
        ${renderIntegratedTerminal(state)}
      </div>
    </div>
  `;
}

export function bindAgent04Events(root, state) {
  // Attach drag splitters
  attachVerticalSplitter(root.querySelector('#exec-splitter-v'), root.querySelector('#exec-top-row'), {
    minPct: 18,
    maxPct: 48,
    defaultPct: 31,
    onChange: (pct) => {
      const q = root.querySelector('#exec-queue-pane');
      if (q) q.style.width = `${pct}%`;
      store.setState((s) => ({ ...s, ui: { ...s.ui, execSplitLeftPct: pct } }), { notify: false });
    },
  });

  attachHorizontalSplitter(root.querySelector('#exec-splitter-h'), root.querySelector('#exec-studio-grid'), {
    minPx: 145,
    maxPx: 440,
    defaultPx: 245,
    onChange: (px) => {
      const t = root.querySelector('#exec-terminal-pane');
      if (t) t.style.height = `${px}px`;
      store.setState((s) => ({ ...s, ui: { ...s.ui, execSplitBottomPx: px } }), { notify: false });
    },
  });

  // Bind Integrated Browser + DevTools & Integrated Terminal
  bindIntegratedBrowserEvents(root, state);
  bindIntegratedTerminalEvents(root, state);

  // Studio layout toggles
  root.querySelector('#a04-toggle-settings')?.addEventListener('click', () => store.updateUi({ agent04ShowSettingsDrawer: !store.getState().ui.agent04ShowSettingsDrawer }));
  root.querySelector('#a04-toggle-queue')?.addEventListener('click', () => store.updateUi({ execQueueCollapsed: !store.getState().ui.execQueueCollapsed }));
  root.querySelector('#a04-restore-layout')?.addEventListener('click', () => {
    store.updateUi({ execSplitLeftPct: 31, execSplitBottomPx: 245, execQueueCollapsed: false, execTerminalCollapsed: false, execFullscreenPanel: null });
    showToast('Restored default Execution Studio layout.', 'teal');
  });
  root.querySelector('#a04-fullscreen-studio')?.addEventListener('click', () => {
    const cur = store.getState().ui.execFullscreenPanel;
    store.updateUi({ execFullscreenPanel: cur === 'studio' ? null : 'studio' });
  });
  root.querySelector('#a04-dock-copilot')?.addEventListener('click', () => {
    const ui = store.getState().ui;
    const isDockedOpen = ui.activeDock === 'copilot' && ui.copilotDisplayMode === 'docked';
    store.updateUi({ activeDock: isDockedOpen ? null : 'copilot', copilotDisplayMode: 'docked' });
  });

  // Replay Controls
  root.querySelector('#rep-prev')?.addEventListener('click', () => { stopReplayTimer(); syncReplayStep(store.getState().replay.stepIndex - 1); });
  root.querySelector('#rep-next')?.addEventListener('click', () => { stopReplayTimer(); syncReplayStep(store.getState().replay.stepIndex + 1); });
  root.querySelector('#rep-scrubber')?.addEventListener('input', (e) => { stopReplayTimer(); syncReplayStep(Number(e.target.value)); });
  root.querySelector('#rep-speed')?.addEventListener('change', (e) => {
    store.setState((s) => ({ ...s, replay: { ...s.replay, speed: Number(e.target.value) || 1 } }));
  });
  root.querySelector('#rep-play-pause')?.addEventListener('click', () => {
    const rep = store.getState().replay;
    if (rep.playing) {
      stopReplayTimer();
      store.setState((s) => ({ ...s, replay: { ...s.replay, playing: false } }));
    } else {
      const startIdx = rep.stepIndex >= rep.frames.length - 1 ? 0 : rep.stepIndex;
      store.setState((s) => ({ ...s, replay: { ...s.replay, playing: true, stepIndex: startIdx } }));
      stopReplayTimer();
      replayIntervalId = setInterval(() => {
        const cur = store.getState().replay;
        if (!cur.playing || store.getState().ui.route !== 'agent04') {
          stopReplayTimer();
          return;
        }
        if (cur.stepIndex >= cur.frames.length - 1) {
          stopReplayTimer();
          store.setState((s) => ({ ...s, replay: { ...s.replay, playing: false } }));
        } else {
          syncReplayStep(cur.stepIndex + 1);
        }
      }, Math.round(1150 / (rep.speed || 1)));
    }
  });

  // Queue & Attempt selection (switches synchronized replay frames to the selected attempt!)
  root.querySelector('#a04-attempt-select')?.addEventListener('change', (e) => {
    stopReplayTimer();
    const idx = Number(e.target.value);
    const st = store.getState();
    const att = st.execution.attempts[idx];
    const frames = att ? (att.replayFrames?.length ? att.replayFrames : buildReplayFramesForAttempt(att, st.currentRun.targetUrl)) : [];
    store.setState((s) => ({
      ...s,
      replay: { playing: false, speed: s.replay.speed || 1, stepIndex: 0, attemptId: att?.id || null, frames },
      ui: {
        ...s.ui,
        agent04SelectedAttemptIdx: idx,
        agent04SelectedTestId: att?.results?.[0]?.testId || s.ui.agent04SelectedTestId,
      },
    }));
  });
  root.querySelectorAll('[data-select-res]').forEach((row) => {
    row.addEventListener('click', (e) => {
      if (e.target.closest('button')) return;
      const tcId = row.dataset.selectRes;
      const matchFrameIdx = store.getState().replay.frames.findIndex((f) => f.testId === tcId);
      store.setState((s) => ({
        ...s,
        replay: matchFrameIdx >= 0 ? { ...s.replay, stepIndex: matchFrameIdx } : s.replay,
        ui: { ...s.ui, agent04SelectedTestId: tcId },
      }));
    });
  });

  root.querySelectorAll('[data-q-repair]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ activeDock: 'repair' }));
  });
  root.querySelectorAll('[data-q-copilot]').forEach((b) => {
    b.addEventListener('click', () => askCopilotContextual(`Analyze why ${b.dataset.qCopilot} failed and summarize the browser error, assertion, and AI Repair path.`, 'run'));
  });

  // Presets & Filters
  root.querySelectorAll('[data-exec-preset]').forEach((b) => {
    b.addEventListener('click', () => {
      const preset = store.getState().executionPresets.find((p) => p.id === b.dataset.execPreset);
      if (!preset) return;
      if (preset.patch.onlyFailed) {
        const latest = store.getState().execution.attempts[0];
        const failedIds = latest ? latest.results.filter((r) => r.status === 'failed').map((r) => r.testId) : [];
        store.setState((s) => ({ ...s, executionConfig: { ...s.executionConfig, suite: 'ALL', technique: 'ALL', priority: 'ALL', severity: 'ALL', selectedTestIds: failedIds, activePresetId: preset.id } }));
      } else {
        store.setState((s) => ({ ...s, executionConfig: { ...s.executionConfig, ...preset.patch, activePresetId: preset.id } }));
      }
    });
  });

  const patchCfg = (patch) => store.setState((s) => ({ ...s, executionConfig: { ...s.executionConfig, ...patch, activePresetId: null } }));
  root.querySelector('#cfg-browser')?.addEventListener('change', (e) => patchCfg({ browser: e.target.value }));
  root.querySelector('#cfg-headed')?.addEventListener('change', (e) => patchCfg({ headed: e.target.value === 'true' }));
  root.querySelector('#cfg-suite')?.addEventListener('change', (e) => patchCfg({ suite: e.target.value, selectedTestIds: [] }));
  root.querySelector('#cfg-prio')?.addEventListener('change', (e) => patchCfg({ priority: e.target.value, selectedTestIds: [] }));

  // Execution & Reruns
  root.querySelector('#a04-run-btn')?.addEventListener('click', async () => {
    const res = await apiAdapter.runAgent('agent04');
    if (!res.ok) showToast(res.error || 'Execution blocked.', 'amber', 4500);
  });
  root.querySelector('#a04-cancel-btn')?.addEventListener('click', () => apiAdapter.cancelRun());
  root.querySelector('#a04-rerun-failed')?.addEventListener('click', async () => {
    const latest = store.getState().execution.attempts[0];
    const ids = latest ? latest.results.filter((r) => r.status === 'failed').map((r) => r.testId) : [];
    const res = await apiAdapter.runAgent('agent04', { explicitTestIds: ids, scopeLabel: `Rerun Failed (${ids.length})` });
    if (!res.ok) showToast(res.error || 'Rerun blocked.', 'amber');
  });
  root.querySelector('#a04-rerun-skipped')?.addEventListener('click', async () => {
    const latest = store.getState().execution.attempts[0];
    const ids = latest ? latest.results.filter((r) => r.status === 'skipped').map((r) => r.testId) : [];
    const res = await apiAdapter.runAgent('agent04', { explicitTestIds: ids, scopeLabel: `Rerun Skipped (${ids.length})` });
    if (!res.ok) showToast(res.error || 'Rerun blocked.', 'amber');
  });
  root.querySelector('#a04-rerun-all')?.addEventListener('click', async () => {
    const allIds = store.getState().documents.testCases.map((t) => t.id);
    const res = await apiAdapter.runAgent('agent04', { explicitTestIds: allIds, scopeLabel: `Rerun All (${allIds.length})` });
    if (!res.ok) showToast(res.error || 'Rerun blocked.', 'amber');
  });
  root.querySelector('#a04-fix-gate2')?.addEventListener('click', () => navigateTo('agent03'));
}
