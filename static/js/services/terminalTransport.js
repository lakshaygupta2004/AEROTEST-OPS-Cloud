/**
 * AEROTEST OPS — Modular Terminal Transport & ANSI Color Renderer
 * Prepared for Codex backend WebSocket PTY/subprocess streaming.
 * Security invariant: Never executes real commands in Demo Mode, never displays
 * passwords/tokens/secrets in terminal output, and separates read-only logs from interactive shell.
 */

import { store } from '../core/store.js';
import { escapeHtml, redactSecrets } from '../core/sanitize.js';

/**
 * Parses safe ANSI SGR color escape codes (\x1b[31m .. \x1b[0m) into XSS-safe HTML spans.
 */
export function renderAnsiLine(rawText, searchQuery = '') {
  const safeInput = redactSecrets(rawText || '');
  const parts = safeInput.split(/(\x1b\[[0-9;]*m)/g);
  let activeClass = '';
  let html = '';

  const applySearch = (escaped) => {
    const q = (searchQuery || '').trim();
    if (!q) return escaped;
    const escQ = escapeHtml(q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    return escaped.replace(new RegExp(`(${escQ})`, 'gi'), '<mark style="background:var(--accent-amber);color:#000;padding:0 2px;border-radius:2px;">$1</mark>');
  };

  for (const part of parts) {
    const m = part.match(/^\x1b\[([0-9;]*)m$/);
    if (m) {
      const code = m[1];
      if (!code || code === '0') activeClass = '';
      else if (['31', '32', '33', '34', '36', '90'].includes(code)) activeClass = `ansi-${code}`;
      continue;
    }
    if (!part) continue;
    const chunk = applySearch(escapeHtml(part));
    html += activeClass ? `<span class="${activeClass}">${chunk}</span>` : chunk;
  }
  return html;
}

class TerminalTransportAdapter {
  constructor() {
    this._wsMap = new Map();
  }

  connectLive(runId, sessionId) {
    if (store.getState().serviceMode !== 'live') {
      store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'demo_simulated' } }));
      return;
    }
    store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'reconnecting' } }));
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}/terminal/${encodeURIComponent(sessionId)}`;
    try {
      const ws = new WebSocket(url);
      this._wsMap.set(sessionId, ws);
      ws.onopen = () => store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'connected' } }));
      ws.onerror = () => store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'disconnected' } }));
      ws.onclose = () => {
        if (store.getState().serviceMode === 'live') {
          store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'disconnected' } }));
        }
      };
    } catch {
      store.setState((s) => ({ ...s, terminal: { ...s.terminal, transportStatus: 'disconnected' } }));
    }
  }

  sendResize(sessionId, cols, rows) {
    const ws = this._wsMap.get(sessionId);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'terminal.resize', cols, rows }));
    }
  }

  interrupt(sessionId) {
    const ws = this._wsMap.get(sessionId);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'terminal.interrupt' }));
      return;
    }
    this._appendLines(sessionId, ['\x1b[33m^C Process interrupt signal received (DEMO session returned exit code 130).\x1b[0m'], 'idle', 130);
  }

  executeCommand(sessionId, rawCmd) {
    const safeCmd = redactSecrets((rawCmd || '').trim());
    if (!safeCmd) return;

    const state = store.getState();
    const ws = this._wsMap.get(sessionId);
    if (state.serviceMode === 'live') {
      if (ws && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'terminal.input', data: safeCmd + '\r\n' }));
      } else {
        this._appendLines(sessionId, [
          `\x1b[90m$ ${safeCmd}\x1b[0m`,
          '\x1b[31m[LIVE SHELL UNAVAILABLE]\x1b[0m Authorized backend WebSocket terminal is not connected. Codex backend must validate local session authorization.',
        ], 'idle', 126);
      }
      return;
    }

    // Strict Demonstration Mode simulation (zero host commands executed!)
    const lower = safeCmd.toLowerCase();
    if (lower === 'clear' || lower === 'cls') {
      store.setState((s) => ({
        ...s,
        terminal: {
          ...s.terminal,
          sessions: s.terminal.sessions.map((sess) => (sess.id === sessionId ? { ...sess, lines: [], historyCursor: -1 } : sess)),
        },
      }));
      return;
    }

    let out = [];
    let exitCode = 0;

    if (lower === 'help') {
      out = [
        '\x1b[36m[DEMO SHELL — NO HOST COMMANDS EXECUTED]\x1b[0m Available sample commands:',
        '  \x1b[33mpytest\x1b[0m              — Simulate pytest Playwright summary',
        '  \x1b[33mplaywright --version\x1b[0m — Inspect simulated Playwright CLI version',
        '  \x1b[33mmvn test\x1b[0m            — Simulate Java 17 Selenium/TestNG runner',
        '  \x1b[33mallure --version\x1b[0m    — Inspect Allure reporter CLI readiness',
        '  \x1b[33menv\x1b[0m                 — Show masked environment variables (secrets redacted)',
        '  \x1b[33mclear\x1b[0m               — Clear scrollback buffer',
      ];
    } else if (lower.startsWith('pytest')) {
      out = [
        '\x1b[36m[DEMO]\x1b[0m ================= test session starts =================',
        'collected 8 items · Code Rev ' + state.automation.revision,
        '\x1b[32mPASSED\x1b[0m TC-001..TC-005 (incl. Negative PASS on TC-004 & TC-005)',
        '\x1b[31mFAILED\x1b[0m TC-006 :: TimeoutError: #checkout-submit-primary (AI Repair REP-001 ready)',
        '\x1b[33m====== 6 passed, 1 failed, 1 skipped in 28.40s ======\x1b[0m',
      ];
      exitCode = 1;
    } else if (lower.includes('playwright')) {
      out = ['\x1b[36m[DEMO]\x1b[0m Version 1.52.0 (Chromium, Firefox, WebKit drivers ready when configured on backend)'];
    } else if (lower.startsWith('mvn')) {
      out = [
        '\x1b[36m[DEMO]\x1b[0m [INFO] Scanning for projects... com.aerotest.ops:shopstream-selenium-testng:1.0.0',
        '\x1b[32m[INFO] TestNG Suite CheckoutValidationTest: 2 passed, 0 failed (DEMO simulation)\x1b[0m',
      ];
    } else if (lower.includes('allure')) {
      out = ['\x1b[36m[DEMO]\x1b[0m Allure CLI contract: `allure generate artifacts/allure-results --clean -o reports/allure`'];
    } else if (lower === 'env' || lower === 'set') {
      out = [
        'AEROTEST_MODE=DEMO_SIMULATED',
        'OPENAI_API_KEY=[REDACTED_SECRET]',
        'JIRA_API_TOKEN=[REDACTED_SECRET]',
        'AEROTEST_ENGINE=' + state.automation.engine,
      ];
    } else {
      out = [
        `\x1b[33m[DEMO SHELL]\x1b[0m Simulated echo for "${safeCmd}". Real PowerShell/CMD execution requires authorized Codex live terminal session. Type "help" for sample commands.`,
      ];
    }

    this._appendLines(
      sessionId,
      [`\x1b[90mPS C:\\aerotest-ops>\x1b[0m \x1b[33m${safeCmd}\x1b[0m`, ...out],
      'idle',
      exitCode,
      safeCmd
    );
  }

  _appendLines(sessionId, ansiLines, status = 'idle', exitCode = 0, pushedCmd = null) {
    const ts = new Date().toLocaleTimeString([], { hour12: false });
    const entries = ansiLines.map((ansi) => ({ at: ts, ansi }));
    store.setState((s) => ({
      ...s,
      terminal: {
        ...s.terminal,
        sessions: s.terminal.sessions.map((sess) => {
          if (sess.id !== sessionId) return sess;
          return {
            ...sess,
            status,
            exitCode,
            commandHistory: pushedCmd ? [pushedCmd, ...sess.commandHistory].slice(0, 40) : sess.commandHistory,
            historyCursor: -1,
            lines: [...sess.lines, ...entries].slice(-400),
          };
        }),
      },
    }));
  }
}

export const terminalTransport = new TerminalTransportAdapter();
