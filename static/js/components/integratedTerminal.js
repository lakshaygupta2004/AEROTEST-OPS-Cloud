/**
 * AEROTEST OPS — Integrated Terminal Emulator & 8-Tab Execution Console (Agent 04)
 * Tabs: Terminal | Execution Output | Agent Logs | Browser Console | Network | Problems | AI Repair | System Diagnostics
 * Includes ANSI colors, command input + history, search, log-level filters, copy, clear,
 * auto-scroll, multi-sessions, exit code, interrupt, download, collapse & fullscreen.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { uid, copyToClipboard, downloadTextFile } from '../core/utils.js';
import { terminalTransport, renderAnsiLine } from '../services/terminalTransport.js';
import { askCopilotContextual } from './copilot.js';
import { showToast } from './toast.js';

const WORKSPACE_TABS = [
  { id: 'terminal', label: 'Terminal' },
  { id: 'output', label: 'Execution Output' },
  { id: 'agent_logs', label: 'Agent Logs' },
  { id: 'browser_console', label: 'Browser Console' },
  { id: 'network', label: 'Network' },
  { id: 'problems', label: 'Problems' },
  { id: 'repair', label: 'AI Repair' },
  { id: 'diagnostics', label: 'System Diagnostics' },
];

export function renderIntegratedTerminal(state) {
  const term = state.terminal;
  const activeTab = term.activeWorkspaceTab || 'terminal';
  const activeSession = term.sessions.find((s) => s.id === term.activeSessionId) || term.sessions[0];
  const isCollapsed = Boolean(state.ui.execTerminalCollapsed);
  const isFs = state.ui.execFullscreenPanel === 'terminal';
  const latestAttempt = state.execution.attempts[state.ui.agent04SelectedAttemptIdx || 0];
  const problemsCount = state.defects.length;

  return `
    <section class="exec-terminal-pane ${isCollapsed ? 'is-collapsed' : ''} ${isFs ? 'is-fullscreen' : ''}" id="exec-terminal-pane" style="height:${isCollapsed ? 36 : state.ui.execSplitBottomPx}px;" aria-label="Integrated Terminal and Console">
      <div class="terminal-header-bar">
        <div class="terminal-workspace-tabs" role="tablist" aria-label="Console Workspace Tabs">
          ${WORKSPACE_TABS.map((t) => `
            <button type="button" class="term-wtab ${activeTab === t.id ? 'is-active' : ''}" data-term-wtab="${t.id}" role="tab" aria-selected="${activeTab === t.id}">
              ${t.id === 'terminal' ? icon('terminal', 12) : ''}
              <span>${escapeHtml(t.label)}</span>
              ${t.id === 'problems' && problemsCount ? `<span class="nav-badge badge-rose" style="font-size:9px;padding:0 5px;">${problemsCount}</span>` : ''}
            </button>
          `).join('')}
        </div>

        <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
          <input id="term-search-input" class="input" type="search" value="${escapeHtml(term.searchQuery || '')}" placeholder="Filter output..." style="width:128px;height:24px;font-size:11px;padding:0 7px;" />
          ${activeTab === 'output' ? `
            <select id="term-level-filter" class="select" style="width:auto;height:24px;padding:0 6px;font-size:10.5px;">
              ${['ALL', 'INFO', 'PASS', 'WARN', 'ERROR'].map((lv) => `<option value="${lv}" ${term.logLevelFilter === lv ? 'selected' : ''}>${lv}</option>`).join('')}
            </select>
          ` : ''}
          ${activeTab === 'terminal' && activeSession ? `
            <span class="pill ${activeSession.exitCode === 0 ? 'pill-emerald' : 'pill-rose'} mono" style="font-size:9.5px;">exit ${activeSession.exitCode}</span>
            <button type="button" class="btn btn-sm btn-danger" style="height:24px;" id="term-interrupt" title="Interrupt Process (Ctrl+C)">Ctrl+C</button>
          ` : ''}
          <button type="button" class="btn btn-ghost btn-sm" style="height:24px;padding:0 6px;" id="term-autoscroll" title="Toggle auto-scroll">${term.autoScroll ? 'Auto-Scroll: ON' : 'Auto-Scroll: OFF'}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="term-copy" title="Copy output">${icon('copy', 12)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="term-download" title="Download log">${icon('download', 12)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="term-clear" title="Clear terminal">${icon('trash', 12)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="term-collapse" title="${isCollapsed ? 'Expand console' : 'Collapse console'}">${icon(isCollapsed ? 'chevronDown' : 'minimize', 12)}</button>
          <button type="button" class="btn btn-ghost btn-icon ${isFs ? 'pill-teal' : ''}" style="width:24px;height:24px;" id="term-fullscreen" title="Fullscreen Terminal">${icon(isFs ? 'minimize' : 'maximize', 12)}</button>
        </div>
      </div>

      ${!isCollapsed ? renderTerminalTabBody(activeTab, state, activeSession, latestAttempt) : ''}
    </section>
  `;
}

function renderTerminalTabBody(activeTab, state, session, latestAttempt) {
  const q = (state.terminal.searchQuery || '').toLowerCase();

  if (activeTab === 'terminal') {
    return `
      <!-- Multiple Terminal Session Sub-Bar -->
      <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px 10px;background:var(--bg-canvas);border-bottom:1px solid var(--border-hairline);font-size:11px;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:4px;overflow-x:auto;">
          ${state.terminal.sessions.map((s) => `
            <div style="display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:5px;background:${s.id === session?.id ? 'var(--bg-elevated)' : 'transparent'};border:1px solid ${s.id === session?.id ? 'var(--border-subtle)' : 'transparent'};">
              <button type="button" class="mono" style="font-size:10.5px;color:${s.id === session?.id ? 'var(--accent-teal)' : 'var(--text-secondary)'};" data-term-sess="${s.id}">${escapeHtml(s.title)}</button>
              ${state.terminal.sessions.length > 1 ? `<button type="button" style="color:var(--text-muted);" data-term-sess-close="${s.id}" aria-label="Close session">${icon('x', 10)}</button>` : ''}
            </div>
          `).join('')}
          <button type="button" class="btn btn-ghost btn-sm" style="height:22px;padding:0 6px;font-size:10.5px;" id="term-new-sess">${icon('plus', 11)} New Session</button>
        </div>
        <div style="display:flex;align-items:center;gap:6px;">
          <span class="pill pill-amber" style="font-size:9.5px;">${state.serviceMode === 'demo' ? 'DEMO SHELL (READ-SAFE)' : 'LIVE AUTH REQUIRED'}</span>
          <button type="button" class="btn btn-sm btn-indigo" style="height:22px;font-size:10px;" id="term-explain-copilot">${icon('sparkles', 11)} Explain Error</button>
        </div>
      </div>

      <div class="terminal-viewport" id="terminal-scroll-viewport">
        ${(session?.lines || []).filter((l) => !q || l.ansi.toLowerCase().includes(q)).map((l) => `
          <div class="terminal-line">
            <span class="terminal-line-ts">[${escapeHtml(l.at)}]</span>
            <span>${renderAnsiLine(l.ansi, state.terminal.searchQuery)}</span>
          </div>
        `).join('') || '<div class="muted">Terminal buffer empty. Type "help" below to inspect safe demo commands.</div>'}
      </div>

      <form id="terminal-input-form" class="terminal-input-row">
        <span class="ansi-36">PS C:\aerotest-ops&gt;</span>
        <input id="terminal-cmd-input" class="terminal-cmd-input" type="text" placeholder="Type demo command (help, pytest, mvn test, playwright --version, env, clear)..." autocomplete="off" />
        <button type="submit" class="btn btn-sm btn-primary" style="height:24px;">Run</button>
      </form>
    `;
  }

  if (activeTab === 'output') {
    const lvl = state.terminal.logLevelFilter || 'ALL';
    const logs = (latestAttempt?.logs || []).filter((l) => (lvl === 'ALL' || l.level === lvl) && (!q || `${l.source} ${l.msg}`.toLowerCase().includes(q)));
    return `
      <div class="terminal-viewport" id="terminal-scroll-viewport">
        <div class="muted" style="font-size:10.5px;margin-bottom:5px;">READ-ONLY EXECUTION OUTPUT · Attempt #${latestAttempt?.attemptNumber || 1} (Separated from interactive shell)</div>
        ${logs.map((l) => `
          <div class="terminal-line">
            <span class="terminal-line-ts">[${escapeHtml(l.at)}]</span>
            <span class="${l.level === 'ERROR' ? 'ansi-31' : l.level === 'PASS' ? 'ansi-32' : l.level === 'WARN' ? 'ansi-33' : 'ansi-36'}">[${escapeHtml(l.level)}]</span>
            <span class="ansi-90">(${escapeHtml(l.source)})</span>
            <span>${escapeHtml(l.msg)}</span>
          </div>
        `).join('') || '<div class="muted">No matching execution logs.</div>'}
      </div>
    `;
  }

  if (activeTab === 'agent_logs') {
    return `
      <div class="terminal-viewport">
        ${Object.values(state.agents).map((a) => `
          <div class="terminal-line">
            <span class="ansi-36">[${escapeHtml(a.code)}]</span>
            <span class="${a.status === 'completed' ? 'ansi-32' : a.status === 'running' ? 'ansi-33' : 'ansi-90'}">${escapeHtml(a.status.toUpperCase())}</span>
            <span>${escapeHtml(a.name)}: ${escapeHtml(a.lastMessage)} (${a.tokens} tok)</span>
          </div>
        `).join('')}
      </div>
    `;
  }

  if (activeTab === 'browser_console') {
    return `
      <div class="terminal-viewport">
        <div class="terminal-line"><span class="terminal-line-ts">[16:46:14]</span><span class="ansi-33">[WARN]</span><span>PopupGuard dismissed Cookie Consent Banner on /checkout</span></div>
        <div class="terminal-line"><span class="terminal-line-ts">[16:46:21]</span><span class="ansi-31">[ERROR]</span><span>POST https://staging.shopstream.example.com/api/orders returned 503 Service Unavailable</span></div>
        <div class="terminal-line"><span class="terminal-line-ts">[16:46:21]</span><span class="ansi-31">[ERROR]</span><span>TimeoutError: Locator "#checkout-submit-primary" was not visible within 8000ms</span></div>
      </div>
    `;
  }

  if (activeTab === 'network') {
    return `
      <div class="terminal-viewport" style="padding:0;">
        <table class="data-table">
          <thead><tr><th>Test</th><th>Method</th><th>Endpoint</th><th>Status</th><th>Latency</th><th>Note</th></tr></thead>
          <tbody>
            ${(latestAttempt?.network || []).map((n) => `
              <tr>
                <td class="mono">${escapeHtml(n.testId)}</td>
                <td class="mono"><strong>${escapeHtml(n.method)}</strong></td>
                <td class="mono">${escapeHtml(n.url)}</td>
                <td><span class="pill ${n.status < 300 ? 'pill-emerald' : n.status === 422 ? 'pill-indigo' : 'pill-rose'}">${n.status}</span></td>
                <td class="mono">${n.ms}ms</td>
                <td class="secondary">${escapeHtml(n.note || 'OK')}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>
    `;
  }

  if (activeTab === 'problems') {
    return `
      <div class="terminal-viewport">
        ${state.defects.map((d) => `
          <div class="terminal-line" style="align-items:center;justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--border-hairline);">
            <div>
              <span class="${d.severity === 'S1' ? 'ansi-31' : 'ansi-33'}">[${escapeHtml(d.id)} · ${escapeHtml(d.severity)}]</span>
              <span> ${escapeHtml(d.title)} (${escapeHtml(d.testId)})</span>
            </div>
            <button type="button" class="btn btn-sm" style="height:22px;font-size:10px;" data-prob-copilot="${escapeHtml(d.title)}">Ask Copilot</button>
          </div>
        `).join('')}
      </div>
    `;
  }

  if (activeTab === 'repair') {
    return `
      <div class="terminal-viewport">
        ${state.repairs.map((r) => `
          <div class="terminal-line" style="justify-content:space-between;padding:4px 0;border-bottom:1px solid var(--border-hairline);">
            <div>
              <span class="ansi-33">[${escapeHtml(r.id)} · ${escapeHtml(r.status.toUpperCase())}]</span>
              <span> ${escapeHtml(r.filePath)} — ${escapeHtml(r.classification)} (${Math.round(r.confidence * 100)}%)</span>
            </div>
            <button type="button" class="btn btn-sm btn-amber" style="height:22px;font-size:10px;" id="term-open-repair">Inspect Diff</button>
          </div>
        `).join('')}
      </div>
    `;
  }

  // System Diagnostics
  return `
    <div class="terminal-viewport">
      ${(state.diagnostics.checks.length ? state.diagnostics.checks : [
        { label: 'Python Host', status: 'ok', detail: 'Active Flask ES module host (Open Environment Doctor for full live probe)' },
        { label: 'Zero-Node Laptop Policy', status: 'ok', detail: 'Zero Node.js / npm dependency verified' },
      ]).map((c) => `
        <div class="terminal-line">
          <span class="${c.status === 'ok' ? 'ansi-32' : 'ansi-33'}">[${escapeHtml(c.status.toUpperCase())}]</span>
          <span><strong>${escapeHtml(c.label)}:</strong> ${escapeHtml(c.detail)}</span>
        </div>
      `).join('')}
    </div>
  `;
}

export function bindIntegratedTerminalEvents(root, state) {
  const vp = root.querySelector('#terminal-scroll-viewport');
  if (vp && state.terminal.autoScroll) vp.scrollTop = vp.scrollHeight;

  root.querySelectorAll('[data-term-wtab]').forEach((b) => {
    b.addEventListener('click', () => {
      store.setState((s) => ({
        ...s,
        terminal: { ...s.terminal, activeWorkspaceTab: b.dataset.termWtab },
        ui: { ...s.ui, execTerminalCollapsed: false },
      }));
    });
  });

  root.querySelector('#term-search-input')?.addEventListener('input', (e) => {
    store.setState((s) => ({ ...s, terminal: { ...s.terminal, searchQuery: e.target.value } }));
  });

  root.querySelector('#term-level-filter')?.addEventListener('change', (e) => {
    store.setState((s) => ({ ...s, terminal: { ...s.terminal, logLevelFilter: e.target.value } }));
  });

  root.querySelector('#term-autoscroll')?.addEventListener('click', () => {
    store.setState((s) => ({ ...s, terminal: { ...s.terminal, autoScroll: !s.terminal.autoScroll } }));
  });

  root.querySelector('#term-collapse')?.addEventListener('click', () => {
    store.updateUi({ execTerminalCollapsed: !store.getState().ui.execTerminalCollapsed });
  });

  root.querySelector('#term-fullscreen')?.addEventListener('click', () => {
    const cur = store.getState().ui.execFullscreenPanel;
    store.updateUi({ execFullscreenPanel: cur === 'terminal' ? null : 'terminal', execTerminalCollapsed: false });
  });

  root.querySelectorAll('[data-term-sess]').forEach((b) => {
    b.addEventListener('click', () => store.setState((s) => ({ ...s, terminal: { ...s.terminal, activeSessionId: b.dataset.termSess } })));
  });

  root.querySelectorAll('[data-term-sess-close]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.termSessClose;
      store.setState((s) => {
        const sessions = s.terminal.sessions.filter((x) => x.id !== id);
        if (!sessions.length) return s;
        return { ...s, terminal: { ...s.terminal, sessions, activeSessionId: s.terminal.activeSessionId === id ? sessions[0].id : s.terminal.activeSessionId } };
      });
    });
  });

  root.querySelector('#term-new-sess')?.addEventListener('click', () => {
    const id = uid('term');
    store.setState((s) => ({
      ...s,
      terminal: {
        ...s.terminal,
        activeSessionId: id,
        sessions: [
          ...s.terminal.sessions,
          {
            id,
            title: `shell-${s.terminal.sessions.length + 1} (DEMO)`,
            shell: 'PowerShell (DEMO)',
            status: 'idle',
            exitCode: 0,
            commandHistory: [],
            historyCursor: -1,
            lines: [{ at: new Date().toLocaleTimeString([], { hour12: false }), ansi: '\x1b[36m[DEMO SHELL]\x1b[0m New demonstration terminal session initialized. Type "help".' }],
          },
        ],
      },
    }));
  });

  const getActiveSess = () => {
    const st = store.getState().terminal;
    return st.sessions.find((s) => s.id === st.activeSessionId) || st.sessions[0];
  };

  root.querySelector('#term-interrupt')?.addEventListener('click', () => {
    const sess = getActiveSess();
    if (sess) terminalTransport.interrupt(sess.id);
  });

  root.querySelector('#term-clear')?.addEventListener('click', () => {
    const sess = getActiveSess();
    if (sess) terminalTransport.executeCommand(sess.id, 'clear');
  });

  root.querySelector('#term-copy')?.addEventListener('click', async () => {
    const sess = getActiveSess();
    const text = (sess?.lines || []).map((l) => `[${l.at}] ${l.ansi.replace(/\x1b\[[0-9;]*m/g, '')}`).join('\n');
    await copyToClipboard(text);
    showToast('Copied terminal scrollback to clipboard.', 'teal');
  });

  root.querySelector('#term-download')?.addEventListener('click', () => {
    const sess = getActiveSess();
    const text = (sess?.lines || []).map((l) => `[${l.at}] ${l.ansi.replace(/\x1b\[[0-9;]*m/g, '')}`).join('\n');
    downloadTextFile(`aerotest_terminal_${sess?.id || 'session'}.log`, text || 'Empty terminal');
    showToast('Downloaded terminal output log.', 'teal');
  });

  root.querySelector('#term-explain-copilot')?.addEventListener('click', () => {
    askCopilotContextual('Explain the terminal error from TC-006: TimeoutError on #checkout-submit-primary and exit code 1.', 'run');
  });

  root.querySelectorAll('[data-prob-copilot]').forEach((b) => {
    b.addEventListener('click', () => askCopilotContextual(`Analyze execution problem: ${b.dataset.probCopilot}`, 'run'));
  });

  root.querySelector('#term-open-repair')?.addEventListener('click', () => store.updateUi({ activeDock: 'repair' }));

  const cmdInput = root.querySelector('#terminal-cmd-input');
  root.querySelector('#terminal-input-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const sess = getActiveSess();
    if (!sess || !cmdInput) return;
    const cmd = cmdInput.value.trim();
    if (!cmd) return;
    cmdInput.value = '';
    terminalTransport.executeCommand(sess.id, cmd);
  });

  cmdInput?.addEventListener('keydown', (e) => {
    const sess = getActiveSess();
    if (!sess || !sess.commandHistory.length) return;
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      const nextCur = Math.min(sess.commandHistory.length - 1, (sess.historyCursor ?? -1) + 1);
      cmdInput.value = sess.commandHistory[nextCur] || '';
      sess.historyCursor = nextCur;
    } else if (e.key === 'ArrowDown') {
      e.preventDefault();
      const nextCur = Math.max(-1, (sess.historyCursor ?? -1) - 1);
      cmdInput.value = nextCur === -1 ? '' : (sess.commandHistory[nextCur] || '');
      sess.historyCursor = nextCur;
    }
  });
}
