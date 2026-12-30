/**
 * AEROTEST OPS — Centralized Reactive State Store (V4 Final Audit Edition)
 * Features:
 * - Non-sensitive workspace state persistence in sessionStorage (survives refresh cleanly!)
 * - Strict Security Invariant: Credentials secrets are NEVER persisted to localStorage or sessionStorage.
 * - Deterministic upstream-to-downstream invalidation helpers & revision-bound approval consistency.
 * - Attempt-specific replay frame generation & unambiguous execution metrics helpers.
 */

import { createInitialDemoState } from '../services/demoData.js';
import { redactSecrets } from './sanitize.js';

const UI_PREFS_KEY = 'aerotest_ops_ui_prefs_v4';
const WORKSPACE_SESSION_KEY = 'aerotest_ops_workspace_session_v4';

function loadUiPrefs() {
  try {
    const raw = localStorage.getItem(UI_PREFS_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveUiPrefs(ui) {
  try {
    const safePrefs = {
      theme: ui.theme,
      uxMode: ui.uxMode,
      reducedMotion: ui.reducedMotion,
      webglQuality: ui.webglQuality,
      skipLaunchGate: ui.skipLaunchGate,
      sidebarCollapsed: ui.sidebarCollapsed,
      execSplitLeftPct: ui.execSplitLeftPct,
      execSplitBottomPx: ui.execSplitBottomPx,
      copilotWidthPx: ui.copilotWidthPx,
      copilotDisplayMode: ui.copilotDisplayMode,
    };
    localStorage.setItem(UI_PREFS_KEY, JSON.stringify(safePrefs));
  } catch {
    // Ignore storage quota / privacy mode restrictions
  }
}

function loadSessionWorkspace() {
  try {
    const raw = sessionStorage.getItem(WORKSPACE_SESSION_KEY);
    const saved = raw ? JSON.parse(raw) : null;
    return saved?.serviceMode === 'demo' ? saved : null;
  } catch {
    return null;
  }
}

function saveSessionWorkspace(state) {
  try {
    // Strictly exclude credentials, live diagnostics, and transient execution flags
    const snapshot = {
      serviceMode: state.serviceMode,
      currentRun: state.currentRun,
      agents: state.agents,
      storyInput: state.storyInput,
      documents: state.documents,
      automation: state.automation,
      approvals: state.approvals,
      executionConfig: state.executionConfig,
      execution: {
        ...state.execution,
        running: false,
        currentTestId: null,
      },
      repairs: state.repairs,
      reports: state.reports,
      defects: state.defects,
      tokens: state.tokens,
      websites: state.websites,
      runHistory: state.runHistory,
      browser: {
        ...state.browser,
        loading: false,
      },
      terminal: state.terminal,
      copilot: {
        ...state.copilot,
        loading: false,
        attachments: [],
      },
      ui: {
        route: state.ui.route,
        showLaunchGate: state.ui.showLaunchGate,
        selectedGraphNode: state.ui.selectedGraphNode,
        agent01Tab: state.ui.agent01Tab,
        agent02Tab: state.ui.agent02Tab,
        agent03ActiveFileId: state.ui.agent03ActiveFileId,
        agent04SelectedAttemptIdx: state.ui.agent04SelectedAttemptIdx,
        agent04SelectedTestId: state.ui.agent04SelectedTestId,
        agent05ActiveReport: state.ui.agent05ActiveReport,
        agent06ActiveDefectId: state.ui.agent06ActiveDefectId,
        traceSelectedNodeId: state.ui.traceSelectedNodeId,
        websitesTab: state.ui.websitesTab,
      },
    };
    if (state.serviceMode === 'demo') {
      sessionStorage.setItem(WORKSPACE_SESSION_KEY, JSON.stringify(snapshot, (key, value) => {
        if (/^(password|secret|secretMasked|apiKey|cookie|accessToken|jiraToken)$/i.test(key)) return undefined;
        return typeof value === 'string' ? redactSecrets(value) : value;
      }));
    }
  } catch {
    // Ignore storage limits
  }
}

export function buildReplayFramesForAttempt(attempt, fallbackUrl = 'https://staging.shopstream.example.com/checkout') {
  if (!attempt || !attempt.results || !attempt.results.length) return [];
  const frames = [];
  attempt.results.forEach((res) => {
    if (res.steps && res.steps.length) {
      res.steps.forEach((st, idx) => {
        const isLast = idx === res.steps.length - 1;
        frames.push({
          id: `${attempt.id}-${res.testId}-s${st.step}`,
          attemptId: attempt.id,
          testId: res.testId,
          at: attempt.startedAt ? new Date(attempt.startedAt).toLocaleTimeString([], { hour12: false }) : '16:46:00',
          phase: isLast
            ? (res.status === 'failed' ? 'Failure Captured' : res.negativeExpectedPass ? 'Negative Test PASS' : 'Assertion Verified')
            : `Step ${st.step}`,
          url: fallbackUrl,
          action: st.action,
          status: st.status,
          terminalLine: `[${res.testId}] ${st.action} -> ${st.status.toUpperCase()} (${st.ms}ms)`,
          assertion: isLast
            ? (res.error || res.assertions?.[0]?.label || `${res.testId} ${res.status}`)
            : `Executing ${res.testId} step ${st.step}`,
          highlight: res.testId === 'TC-006'
            ? '[data-testid="place-order-cta"]'
            : res.testId === 'TC-004'
              ? '[role="alert"][data-field="promo"]'
              : res.testId === 'TC-005'
                ? 'input[name="card_cvv"]'
                : '[data-testid="promo-code-input"]',
          repairId: res.status === 'failed' && res.testId === 'TC-006' ? 'REP-001' : null,
        });
      });
    } else {
      frames.push({
        id: `${attempt.id}-${res.testId}-s0`,
        attemptId: attempt.id,
        testId: res.testId,
        at: '—',
        phase: res.status.toUpperCase(),
        url: fallbackUrl,
        action: res.error || `${res.testId} (${res.status})`,
        status: res.status,
        terminalLine: `[${res.testId}] ${res.error || res.status}`,
        assertion: res.error || `Test ${res.status}`,
        highlight: 'main#checkout-app',
      });
    }
  });
  return frames;
}

/**
 * Computes unambiguous execution metrics for both the active attempt and the latest full-suite attempt.
 */
export function computeExecutionMetrics(state) {
  const attempts = state.execution.attempts || [];
  const totalDesigned = state.documents.testCases.length;
  const activeIdx = Math.min(state.ui.agent04SelectedAttemptIdx || 0, Math.max(0, attempts.length - 1));
  const latest = attempts[0] || null;
  const selected = attempts[activeIdx] || latest;
  const latestFull = attempts.find((a) => (a.results || []).length >= totalDesigned) || latest;

  const summarize = (att) => {
    if (!att || !att.results) {
      return { executed: 0, passed: 0, failed: 0, skipped: 0, blocked: 0, passRate: 0, isPartial: false, scopeLabel: 'No Attempts Yet', attemptNumber: 0 };
    }
    const executed = att.results.length;
    const passed = att.results.filter((r) => r.status === 'passed').length;
    const failed = att.results.filter((r) => r.status === 'failed').length;
    const skipped = att.results.filter((r) => r.status === 'skipped').length;
    const blocked = att.results.filter((r) => r.status === 'blocked').length;
    const passRate = executed ? Math.round((passed / executed) * 100) : 0;
    return {
      executed,
      passed,
      failed,
      skipped,
      blocked,
      passRate,
      isPartial: totalDesigned > 0 && executed < totalDesigned,
      scopeLabel: att.scopeLabel || `Attempt #${att.attemptNumber} (${executed}/${totalDesigned})`,
      attemptNumber: att.attemptNumber,
      codeRevision: att.codeRevision,
      isDemo: Boolean(att.isDemo),
      durationMs: att.durationMs || 0,
    };
  };

  return {
    totalDesigned,
    latest: summarize(latest),
    selected: summarize(selected),
    latestFull: summarize(latestFull),
  };
}

/**
 * Deterministic upstream -> downstream invalidation cascade.
 * Guarantees downstream artifacts and revision-bound approvals never masquerade as current.
 */
export function invalidateDownstream(state, fromStage, reason) {
  const agents = { ...state.agents };
  const approvals = { ...state.approvals };
  const stages = ['agent01', 'agent02', 'agent03', 'agent04', 'agent05', 'agent06'];
  const startIdx = stages.indexOf(fromStage);

  if (startIdx >= 0) {
    for (let i = startIdx; i < stages.length; i++) {
      const id = stages[i];
      if (agents[id] && agents[id].status === 'completed') {
        agents[id] = { ...agents[id], status: 'outdated', lastMessage: `Outdated: ${reason}` };
      }
    }
  }

  if (fromStage === 'agent01' || fromStage === 'agent02') {
    if (approvals.documents.status === 'approved') {
      approvals.documents = {
        ...approvals.documents,
        status: 'outdated',
        reason: `Invalidated: ${reason}. Renewed Gate 1 approval required.`,
      };
    }
  }

  if (fromStage === 'agent01' || fromStage === 'agent02' || fromStage === 'agent03') {
    if (approvals.automation.status === 'approved') {
      approvals.automation = {
        ...approvals.automation,
        status: 'outdated',
        reason: `Invalidated: ${reason}. Renewed Gate 2 approval required.`,
      };
    }
  }

  return { agents, approvals };
}

function createInitialBrowserState() {
  return {
    sessionId: 'sess-demo-browser-01',
    transportStatus: 'demo_simulated',
    interactionMode: 'observe',
    viewportPreset: 'desktop',
    zoom: 100,
    loading: false,
    loadingProgress: 100,
    activeTabId: 'btab-1',
    tabs: [
      {
        id: 'btab-1',
        title: 'ShopStream Staging · Checkout',
        url: 'https://staging.shopstream.example.com/checkout',
        history: ['https://staging.shopstream.example.com', 'https://staging.shopstream.example.com/checkout'],
        historyIndex: 1,
      },
      {
        id: 'btab-2',
        title: 'Order Receipt & Promo Docs',
        url: 'https://staging.shopstream.example.com/help/promos',
        history: ['https://staging.shopstream.example.com/help/promos'],
        historyIndex: 0,
      },
    ],
    highlightedSelector: '[data-testid="place-order-cta"]',
    manualEvents: [
      { at: '16:46:14', kind: 'AUTOMATED', detail: 'Agent 04 filled [data-testid="promo-code-input"] = "SAVE20"' },
      { at: '16:46:21', kind: 'AUTOMATED', detail: 'Agent 04 waited for #checkout-submit-primary -> TIMEOUT (8000ms)' },
    ],
    screenshots: [
      { id: 'shot-01', at: '16:46:03', label: 'TC-001 · SAVE20 Discount Applied ($160.00)', testId: 'TC-001', isDemo: true },
      { id: 'shot-02', at: '16:46:21', label: 'TC-006 · Submit CTA Timeout & 503 Spike', testId: 'TC-006', isDemo: true },
    ],
    devToolsOpen: true,
    devToolsTab: 'dom',
    selectedDomNodeId: 'dom-submit',
  };
}

function createInitialTerminalState() {
  return {
    transportStatus: 'demo_simulated',
    activeWorkspaceTab: 'terminal',
    activeSessionId: 'term-1',
    autoScroll: true,
    searchQuery: '',
    logLevelFilter: 'ALL',
    sessions: [
      {
        id: 'term-1',
        title: 'pwsh · Runner Shell (DEMO)',
        shell: 'PowerShell 5.1 (DEMO)',
        status: 'idle',
        exitCode: 0,
        commandHistory: ['pytest tests/test_checkout_flow.py -v', 'playwright --version'],
        historyCursor: -1,
        lines: [
          { at: '16:45:58', ansi: '\x1b[36m[AEROTEST DEMO SHELL]\x1b[0m Read-safe demonstration terminal active. No host commands are executed in Demo mode.' },
          { at: '16:45:59', ansi: '\x1b[90mPS C:\\workspace\\aerotest-ops>\x1b[0m \x1b[33mpytest tests/test_checkout_flow.py --browser chromium -v\x1b[0m' },
          { at: '16:46:03', ansi: '\x1b[32mPASSED\x1b[0m tests/test_checkout_flow.py::test_tc001_valid_promo_code_applies_discount [3.12s]' },
          { at: '16:46:09', ansi: '\x1b[32mPASSED\x1b[0m tests/test_checkout_flow.py::test_tc004_expired_promo_code_rejected_gracefully \x1b[36m(Negative PASS)\x1b[0m [2.89s]' },
          { at: '16:46:12', ansi: '\x1b[32mPASSED\x1b[0m tests/test_checkout_flow.py::test_tc005_invalid_cvv_blocks_payment_submission \x1b[36m(Negative PASS)\x1b[0m [2.64s]' },
          { at: '16:46:21', ansi: '\x1b[31mFAILED\x1b[0m tests/test_checkout_flow.py::test_tc006_complete_order_receipt — TimeoutError: Locator "#checkout-submit-primary" not found' },
          { at: '16:46:28', ansi: '\x1b[33mSummary:\x1b[0m 6 passed, 1 failed, 1 skipped in 28.40s (exit code 1)' },
        ],
      },
      {
        id: 'term-2',
        title: 'maven · Java TestNG (DEMO)',
        shell: 'Maven 3.9 / JDK 17 (DEMO)',
        status: 'idle',
        exitCode: 0,
        commandHistory: ['mvn test -DsuiteXmlFile=testng.xml'],
        historyCursor: -1,
        lines: [
          { at: '16:41:12', ansi: '\x1b[36m[INFO]\x1b[0m Secondary Java Selenium / TestNG / Cucumber runner ready (DEMO).' },
          { at: '16:41:13', ansi: '\x1b[90mType "help" to inspect safe demonstration commands.\x1b[0m' },
        ],
      },
    ],
  };
}

function createInitialCopilotState() {
  const nowIso = new Date().toISOString();
  return {
    mode: 'run',
    autoContext: true,
    loading: false,
    streamingCancelled: false,
    error: null,
    searchQuery: '',
    activeConversationId: 'conv-run-041',
    attachments: [],
    selectedContextChips: ['workspace', 'run', 'test_case', 'browser', 'terminal', 'repairs'],
    conversations: [
      {
        id: 'conv-run-041',
        title: 'Run #041 Failure & Repair Analysis',
        mode: 'run',
        tokensUsed: 520,
        updatedAt: nowIso,
        messages: [
          {
            id: 'msg-welcome',
            role: 'assistant',
            at: nowIso,
            model: 'gpt-4.1 (DEMO)',
            content:
              'Welcome to **AEROTEST AI Copilot**. I am context-aware of your active workspace, six-agent pipeline, integrated browser, terminal logs, approvals, and BugHunter findings — while remaining strictly separate from execution gates.\n\n| Artifact | Current State | Governance |\n|---|---|---|\n| Active Run | `RUN-DEMO-041` | 6 Passed · 1 Failed · 1 Skipped |\n| Failing Test | `TC-006` | Locator drift (`REP-001`) + HTTP 503 |\n| Approval Gates | Gate 1 & Gate 2 | Enforced on every revision |\n\nSelect a quick action below or ask any project, run, or software-testing question.',
            actions: [
              { label: 'Inspect REP-001 Repair', type: 'open_repair' },
              { label: 'Open Agent 04 Studio', type: 'navigate', target: 'agent04' },
              { label: 'View Token Analyzer', type: 'navigate', target: 'tokens' },
            ],
          },
        ],
      },
      {
        id: 'conv-arch-guide',
        title: 'AEROTEST OPS 6-Agent Architecture',
        mode: 'project',
        tokensUsed: 310,
        updatedAt: '2026-12-21T16:20:00Z',
        messages: [
          {
            id: 'msg-arch-1',
            role: 'assistant',
            at: '2026-12-21T16:20:00Z',
            model: 'gpt-4.1 (DEMO)',
            content:
              '**AEROTEST OPS Architecture Overview**\n\n- **Agent 01 (Story Intelligence):** Prompt Validator + URL inference + Jira/Upload ingestion.\n- **Agent 02 (Test Design):** Requirements, Scenarios, Test Cases (`P0–P4`, `S1–S5`) locked by **Gate 1**.\n- **Agent 03 (Automation):** Python Playwright (primary) & Java Selenium/TestNG/Maven/Cucumber locked by **Gate 2**.\n- **Agent 04 (Execution Studio):** Integrated Browser, DevTools, Terminal, and Replay.\n- **Agent 05 (Reporting) & Agent 06 (BugHunter):** Log/Extent/Allure previews + human-confirmed Jira submission.',
            actions: [{ label: 'Open Orchestrator Graph', type: 'navigate', target: 'overview' }],
          },
        ],
      },
    ],
  };
}

function buildFreshState(prefs = {}) {
  const demo = createInitialDemoState();
  // Ensure every attempt carries synchronized replay frames
  demo.execution.attempts = demo.execution.attempts.map((att) => ({
    ...att,
    replayFrames: buildReplayFramesForAttempt(att, demo.currentRun.targetUrl),
  }));
  demo.storyInput.stale = false;
  demo.storyInput.staleReason = '';

  const firstFrames = demo.execution.attempts[0]?.replayFrames || [];

  return {
    ...demo,
    browser: createInitialBrowserState(),
    terminal: createInitialTerminalState(),
    replay: {
      playing: false,
      speed: 1,
      stepIndex: 0,
      attemptId: demo.execution.attempts[0]?.id || null,
      frames: firstFrames,
    },
    copilot: createInitialCopilotState(),
    serviceMode: 'demo',
    connection: {
      backendImplemented: false,
      sseStatus: 'demo_simulated',
      lastHealthCheck: null,
      hostMessage: 'Running on local Flask host in Demonstration Mode.',
    },
    ui: {
      route: 'overview',
      theme: prefs.theme || 'dark',
      uxMode: prefs.uxMode || 'advanced',
      reducedMotion: Boolean(prefs.reducedMotion),
      webglQuality: prefs.webglQuality || 'high',
      skipLaunchGate: Boolean(prefs.skipLaunchGate),
      showLaunchGate: !prefs.skipLaunchGate,
      sidebarCollapsed: Boolean(prefs.sidebarCollapsed),
      presentationMode: false,
      presentationSlide: 0,
      orchestratorFullscreen: false,
      activeDock: null,
      copilotDisplayMode: prefs.copilotDisplayMode || 'floating',
      copilotWidthPx: prefs.copilotWidthPx || 430,
      copilotShowHistory: false,
      notificationDrawerOpen: false,
      timerPopoverOpen: false,
      commandPaletteOpen: false,
      selectedGraphNode: 'agent01',
      unsavedChanges: false,
      agent01Tab: 'prompt',
      agent02Tab: 'test_cases',
      agent02Search: '',
      agent02FilterSuite: 'ALL',
      agent02FilterPriority: 'ALL',
      agent02FilterType: 'ALL',
      agent02SortBy: 'id',
      agent02SortDir: 'asc',
      agent02SelectedIds: [],
      agent02ExpandedId: null,
      agent02HiddenCols: [],
      agent03ActiveFileId: 'pw-checkout-spec',
      agent03OpenTabIds: ['pw-checkout-spec', 'pw-page-object'],
      agent03ViewMode: 'code',
      agent03CodeSearch: '',
      agent04SelectedAttemptIdx: 0,
      agent04SelectedTestId: 'TC-001',
      agent04ShowSettingsDrawer: false,
      agent04ShowReplayBar: true,
      execSplitLeftPct: prefs.execSplitLeftPct || 30,
      execSplitBottomPx: prefs.execSplitBottomPx || 225,
      execQueueCollapsed: false,
      execTerminalCollapsed: false,
      execFullscreenPanel: null,
      agent05ActiveReport: 'extent',
      agent06Search: '',
      agent06FilterClass: 'ALL',
      agent06SelectedIds: [],
      agent06ActiveDefectId: 'DEF-001',
      traceSelectedNodeId: 'US-401',
      websitesTab: 'websites',
      runHistorySearch: '',
      runHistoryCompareIds: [],
    },
  };
}

class Store {
  constructor() {
    const prefs = loadUiPrefs();
    const base = buildFreshState(prefs);
    const saved = loadSessionWorkspace();

    if (saved) {
      const mergedAttempts = (saved.execution?.attempts || base.execution.attempts).map((att) => ({
        ...att,
        replayFrames: att.replayFrames?.length ? att.replayFrames : buildReplayFramesForAttempt(att, saved.currentRun?.targetUrl || base.currentRun.targetUrl),
      }));
      const activeIdx = Math.min(saved.ui?.agent04SelectedAttemptIdx || 0, Math.max(0, mergedAttempts.length - 1));
      const activeAtt = mergedAttempts[activeIdx];
      this._state = {
        ...base,
        ...saved,
        // Always keep volatile credentials fresh (never read from sessionStorage)
        credentials: base.credentials,
        execution: { ...base.execution, ...(saved.execution || {}), attempts: mergedAttempts },
        replay: {
          playing: false,
          speed: 1,
          stepIndex: 0,
          attemptId: activeAtt?.id || null,
          frames: activeAtt?.replayFrames || [],
        },
        ui: { ...base.ui, ...(saved.ui || {}) },
      };
    } else {
      this._state = base;
    }

    this._listeners = new Set();
    this._saveTimer = null;
  }

  getState() {
    return this._state;
  }

  subscribe(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  setState(updater, options = { notify: true }) {
    const prev = this._state;
    const next = typeof updater === 'function' ? updater(prev) : { ...prev, ...updater };
    this._state = next;

    if (next.ui !== prev.ui) {
      saveUiPrefs(next.ui);
      this._applyDomAttributes(next.ui);
    }

    // Debounced session persistence so refresh preserves run/edits/approvals/attempts
    clearTimeout(this._saveTimer);
    this._saveTimer = setTimeout(() => saveSessionWorkspace(this._state), 180);

    if (options.notify !== false) {
      this._listeners.forEach((fn) => fn(this._state, prev));
    }
  }

  resetDemoWorkspace() {
    try { sessionStorage.removeItem(WORKSPACE_SESSION_KEY); } catch {}
    const currentRoute = this._state.ui.route;
    const fresh = buildFreshState(loadUiPrefs());
    fresh.ui.showLaunchGate = false;
    fresh.ui.route = currentRoute;
    this.setState(fresh);
  }

  updateUi(patch) {
    this.setState((s) => ({ ...s, ui: { ...s.ui, ...patch } }));
  }

  patchTimerSilent(nextTimer) {
    this._state = { ...this._state, timer: nextTimer };
  }

  addNotification({ title, message, level = 'info', agent = null }) {
    const item = {
      id: `notif-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      title,
      message,
      level,
      agent,
      read: false,
      timestamp: new Date().toISOString(),
    };
    this.setState((s) => ({
      ...s,
      notifications: [item, ...s.notifications].slice(0, 60),
    }));
  }

  announce(message) {
    const el = document.getElementById('sr-announcer');
    if (el) {
      el.textContent = '';
      requestAnimationFrame(() => { el.textContent = message; });
    }
  }

  _applyDomAttributes(ui) {
    const root = document.documentElement;
    root.setAttribute('data-theme', ui.theme);
    root.setAttribute('data-mode', ui.uxMode);
    root.setAttribute('data-motion', ui.reducedMotion ? 'reduced' : 'full');
  }

  initDomAttributes() {
    this._applyDomAttributes(this._state.ui);
  }
}

export const store = new Store();
