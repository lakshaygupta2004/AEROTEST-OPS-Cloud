/**
 * AEROTEST OPS — Interactive Demonstration Service
 * Powers the complete 6-agent workflow, approvals, streaming codegen, simulated browser
 * execution, reruns, AI Repair, reports, Jira confirmation, and Helpdesk strictly labeled as DEMO.
 */

import { store, invalidateDownstream, buildReplayFramesForAttempt } from '../core/store.js';
import { uid } from '../core/utils.js';
import { redactSecrets } from '../core/sanitize.js';
import { DEMO_JIRA_STORIES, createPlaywrightFiles, createSeleniumJavaFiles } from './demoData.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let activeAbortController = null;

function isCancelled(signal) {
  return Boolean(signal && signal.aborted);
}

/**
 * Filter test cases deterministically according to execution settings.
 * Never silently runs the full suite if 0 tests match.
 */
export function getFilteredTestCases(state = store.getState()) {
  const cfg = state.executionConfig;
  const all = state.documents.testCases || [];
  let list = all.filter((tc) => {
    if (cfg.suite !== 'ALL' && tc.suite !== cfg.suite) return false;
    if (cfg.technique !== 'ALL' && tc.technique !== cfg.technique) return false;
    if (cfg.priority !== 'ALL' && tc.priority !== cfg.priority) return false;
    if (cfg.severity !== 'ALL' && tc.severity !== cfg.severity) return false;
    return true;
  });

  if (cfg.selectedTestIds && cfg.selectedTestIds.length > 0) {
    const picked = new Set(cfg.selectedTestIds);
    list = list.filter((tc) => picked.has(tc.id));
  }
  return list;
}

/**
 * Strict prerequisite validation for individual agent execution.
 * Never silently runs upstream agents.
 */
export function checkAgentEligibility(agentId, state = store.getState()) {
  const a = state.agents;
  const apr = state.approvals;

  if (agentId === 'agent01') {
    return { eligible: true };
  }
  if (agentId === 'agent02') {
    if (a.agent01.status !== 'completed' || state.storyInput.stale) {
      return { eligible: false, reason: state.storyInput.stale ? 'Prompt or target website changed — regenerate Agent 01 Story Intelligence first.' : 'Agent 01 (Story Intelligence) must complete first so a structured user story exists.' };
    }
    return { eligible: true };
  }
  if (agentId === 'agent03') {
    if (a.agent02.status !== 'completed') {
      return { eligible: false, reason: 'Agent 02 (Test Design) must be up-to-date and completed first.' };
    }
    if (apr.documents.status !== 'approved' || apr.documents.approvedRevision !== state.documents.revision) {
      return {
        eligible: false,
        reason: `Human Approval Gate 1 is required for Document Revision ${state.documents.revision} before generating automation code.`,
      };
    }
    return { eligible: true };
  }
  if (agentId === 'agent04') {
    if (a.agent03.status !== 'completed') {
      return { eligible: false, reason: 'Agent 03 (Automation Engineering) must be up-to-date and completed first.' };
    }
    if (apr.automation.status !== 'approved' || apr.automation.approvedRevision !== state.automation.revision) {
      return {
        eligible: false,
        reason: `Human Approval Gate 2 is required for Automation Revision ${state.automation.revision} before executing browser tests.`,
      };
    }
    const matched = getFilteredTestCases(state);
    if (matched.length === 0) {
      return {
        eligible: false,
        reason: 'Zero test cases match your current Execution Settings filters. Adjust filters or select test cases before running.',
      };
    }
    return { eligible: true };
  }
  if (agentId === 'agent05') {
    if (a.agent04.status !== 'completed' || state.execution.attempts.length === 0) {
      return { eligible: false, reason: 'Agent 04 (Test Execution) must produce at least one execution attempt before generating reports.' };
    }
    return { eligible: true };
  }
  if (agentId === 'agent06') {
    if (a.agent04.status !== 'completed') {
      return { eligible: false, reason: 'Agent 04 (Test Execution) must complete before BugHunter can triage findings.' };
    }
    return { eligible: true };
  }
  return { eligible: false, reason: 'Unknown agent identifier.' };
}

function addTokensDemo(agentId, inputDelta, outputDelta, extraCategory = null) {
  store.setState((s) => {
    const totalDelta = inputDelta + outputDelta;
    const costDelta = (inputDelta * 0.000004) + (outputDelta * 0.000012);
    const byAgent = s.tokens.byAgent.map((row) =>
      row.id === agentId
        ? { ...row, input: row.input + inputDelta, output: row.output + outputDelta }
        : row
    );
    const byCategory = { ...s.tokens.byCategory };
    if (extraCategory && byCategory[extraCategory] !== undefined) {
      byCategory[extraCategory] += totalDelta;
    }
    return {
      ...s,
      agents: agentId && s.agents[agentId]
        ? { ...s.agents, [agentId]: { ...s.agents[agentId], tokens: s.agents[agentId].tokens + totalDelta } }
        : s.agents,
      tokens: {
        ...s.tokens,
        inputTokens: s.tokens.inputTokens + inputDelta,
        outputTokens: s.tokens.outputTokens + outputDelta,
        totalTokens: s.tokens.totalTokens + totalDelta,
        estimatedCostUsd: +(s.tokens.estimatedCostUsd + costDelta).toFixed(4),
        byAgent,
        byCategory,
      },
    };
  });
}

export const demoService = {
  cancelActiveOperations() {
    if (activeAbortController) {
      activeAbortController.abort();
      activeAbortController = null;
    }
    store.setState((s) => {
      const nextAgents = { ...s.agents };
      Object.keys(nextAgents).forEach((k) => {
        if (nextAgents[k].status === 'running') {
          nextAgents[k] = { ...nextAgents[k], status: 'cancelled', lastMessage: 'Cancelled by user.' };
        }
      });
      return {
        ...s,
        currentRun: { ...s.currentRun, status: 'cancelled' },
        agents: nextAgents,
        execution: { ...s.execution, running: false, currentTestId: null },
        automation: { ...s.automation, streaming: false },
      };
    });
    store.addNotification({ title: 'Run Cancelled', message: 'Active demonstration execution stopped cleanly.', level: 'amber' });
  },

  createNewRun({ name, websiteId, sourceMode = 'prompt' }) {
    const state = store.getState();
    const site = state.websites.find((w) => w.id === websiteId) || state.websites[0];
    const nextNum = 42 + state.runHistory.length;
    const runId = `RUN-DEMO-0${nextNum}`;

    store.setState((s) => ({
      ...s,
      currentRun: {
        id: runId,
        name: name || `${site.name} Automated Validation`,
        isDemo: true,
        status: 'idle',
        websiteId: site.id,
        targetUrl: site.url,
        sourceMode,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        activeAgentId: 'agent01',
      },
      agents: {
        agent01: { id: 'agent01', code: 'A01', name: 'Story Intelligence', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Ready for prompt, Jira story, or document upload.' },
        agent02: { id: 'agent02', code: 'A02', name: 'Test Design', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Waiting for Agent 01 Story.' },
        agent03: { id: 'agent03', code: 'A03', name: 'Automation Engineering', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Waiting for Gate 1 Document Approval.' },
        agent04: { id: 'agent04', code: 'A04', name: 'Test Execution', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Waiting for Gate 2 Automation Approval.' },
        agent05: { id: 'agent05', code: 'A05', name: 'Reporting & Analytics', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Waiting for Execution Results.' },
        agent06: { id: 'agent06', code: 'A06', name: 'BugHunter', status: 'idle', progress: 0, tokens: 0, durationMs: 0, lastMessage: 'Waiting for Execution Findings.' },
      },
      approvals: {
        ...s.approvals,
        documents: { gate: 'Gate 1 · Test Design Documents', status: 'pending', revision: 1, approvedRevision: null, decidedBy: null, decidedAt: null, reason: '' },
        automation: { gate: 'Gate 2 · Automation Scripts', status: 'pending', revision: 1, approvedRevision: null, decidedBy: null, decidedAt: null, reason: '' },
      },
      storyInput: {
        ...s.storyInput,
        optionalUrl: site.url,
        targetConfirmed: false,
      },
      execution: {
        ...s.execution,
        running: false,
        progressPct: 0,
        attempts: [],
      },
      timer: {
        running: true,
        startedAt: Date.now(),
        lastTickAt: Date.now(),
        reconciledAt: null,
        totalMs: 0,
        activeProcessingMs: 0,
        approvalWaitMs: 0,
        executionMs: 0,
        repairMs: 0,
        reportGenMs: 0,
        perAgentMs: { agent01: 0, agent02: 0, agent03: 0, agent04: 0, agent05: 0, agent06: 0 },
      },
      runHistory: [
        {
          id: runId,
          name: name || `${site.name} Automated Validation`,
          websiteName: `${site.name} (${site.environment})`,
          suite: s.executionConfig.suite === 'ALL' ? 'Full Regression' : s.executionConfig.suite,
          status: 'idle',
          passRate: 0,
          passed: 0,
          failed: 0,
          skipped: 0,
          durationMs: 0,
          tokens: 0,
          createdAt: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          resumeEligible: true,
          isDemo: true,
        },
        ...s.runHistory,
      ],
    }));

    store.addNotification({
      title: `Created ${runId} (DEMO)`,
      message: 'New demonstration run initialized. Start at Agent 01 Story Intelligence.',
      level: 'teal',
      agent: 'System',
    });
    return runId;
  },

  async runAgent01({ mode, promptText, targetUrl, jiraStoryKey }) {
    activeAbortController = new AbortController();
    const signal = activeAbortController.signal;

    const sanitizedPrompt = redactSecrets(promptText || '');
    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent01', targetUrl: targetUrl || s.currentRun.targetUrl },
      agents: {
        ...s.agents,
        agent01: { ...s.agents.agent01, status: 'running', progress: 25, lastMessage: 'Analyzing testing intent & target application...' },
      },
    }));

    await sleep(550);
    if (isCancelled(signal)) return { ok: false, cancelled: true };

    store.setState((s) => ({
      ...s,
      agents: {
        ...s.agents,
        agent01: { ...s.agents.agent01, progress: 70, lastMessage: 'Synthesizing structured user story & acceptance criteria...' },
      },
    }));
    await sleep(550);
    if (isCancelled(signal)) return { ok: false, cancelled: true };

    let generatedStory;
    if (mode === 'jira') {
      const found = DEMO_JIRA_STORIES.find((j) => j.key === jiraStoryKey) || DEMO_JIRA_STORIES[0];
      generatedStory = {
        id: `US-${found.key.split('-')[1] || '402'}`,
        key: found.key,
        title: found.summary,
        persona: 'Target Enterprise User',
        narrative: found.description,
        targetUrl: targetUrl || found.suggestedUrl,
        acceptanceCriteria: found.acceptanceCriteria.map((ac, i) => `AC-0${i + 1}: ${ac}`),
        isDemo: true,
      };
    } else {
      const headline = sanitizedPrompt.split(/[.!\n]/)[0].trim().slice(0, 74) || 'Automated Web Workflow Verification';
      generatedStory = {
        id: 'US-402',
        key: 'PROMPT-GEN',
        title: headline,
        persona: 'Authenticated End User',
        narrative: `Derived from sanitized natural-language prompt: ${sanitizedPrompt.slice(0, 260)}`,
        targetUrl: targetUrl || store.getState().currentRun.targetUrl,
        acceptanceCriteria: [
          'AC-01: Primary positive workflow completes cleanly with deterministic UI confirmation.',
          'AC-02: Negative/invalid inputs are rejected with explicit validation errors (negative tests pass on expected rejection).',
          'AC-03: Boundary values at min/max edges are enforced client-side and server-side.',
          'AC-04: Zero sensitive credentials appear in execution traces or AI logs.',
        ],
        isDemo: true,
      };
    }

    addTokensDemo('agent01', 940, 620);

    store.setState((s) => {
      const cascaded = invalidateDownstream(s, 'agent02', `User Story regenerated (${generatedStory.id})`);
      return {
        ...s,
        storyInput: {
          ...s.storyInput,
          targetConfirmed: true,
          stale: false,
          staleReason: '',
          generatedStory,
        },
        currentRun: { ...s.currentRun, status: 'idle', activeAgentId: 'agent02', targetUrl: generatedStory.targetUrl },
        approvals: cascaded.approvals,
        agents: {
          ...cascaded.agents,
          agent01: { ...s.agents.agent01, status: 'completed', progress: 100, durationMs: 1100, lastMessage: `Generated ${generatedStory.id} (${generatedStory.acceptanceCriteria.length} ACs) [DEMO].` },
        },
      };
    });

    store.addNotification({
      title: 'Agent 01 Completed (DEMO)',
      message: `Story ${generatedStory.id} ready. Prompt Validator deactivated beyond Agent 01.`,
      level: 'teal',
      agent: 'Agent 01',
    });
    return { ok: true, story: generatedStory };
  },

  async runAgent02() {
    const check = checkAgentEligibility('agent02');
    if (!check.eligible) return { ok: false, error: check.reason };

    activeAbortController = new AbortController();
    const signal = activeAbortController.signal;

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent02' },
      agents: {
        ...s.agents,
        agent02: { ...s.agents.agent02, status: 'running', progress: 30, lastMessage: 'Deriving requirements & testing classifications...' },
      },
    }));
    await sleep(650);
    if (isCancelled(signal)) return { ok: false, cancelled: true };

    store.setState((s) => ({
      ...s,
      agents: {
        ...s.agents,
        agent02: { ...s.agents.agent02, progress: 78, lastMessage: 'Generating positive, negative, boundary & equivalence test cases...' },
      },
    }));
    await sleep(650);
    if (isCancelled(signal)) return { ok: false, cancelled: true };

    addTokensDemo('agent02', 2140, 1890);

    store.setState((s) => {
      const nextRev = s.documents.revision + 1;
      return {
        ...s,
        documents: {
          ...s.documents,
          revision: nextRev,
          revisionHistory: [
            ...s.documents.revisionHistory,
            { rev: nextRev, at: new Date().toISOString(), author: 'Agent 02 · Test Design (DEMO)', summary: `Regenerated suite for ${s.storyInput.generatedStory.id}` },
          ],
        },
        approvals: {
          ...s.approvals,
          documents: {
            gate: 'Gate 1 · Test Design Documents',
            status: 'pending',
            revision: nextRev,
            approvedRevision: s.approvals.documents.approvedRevision,
            decidedBy: null,
            decidedAt: null,
            reason: 'Awaiting human review of newly generated Document Revision ' + nextRev,
          },
        },
        currentRun: { ...s.currentRun, status: 'awaiting_approval', activeAgentId: 'agent02' },
        agents: {
          ...s.agents,
          agent02: { ...s.agents.agent02, status: 'completed', progress: 100, durationMs: 1300, lastMessage: `Generated Doc Rev ${nextRev}. Gate 1 approval required.` },
          agent03: s.agents.agent03.status === 'completed' ? { ...s.agents.agent03, status: 'outdated', lastMessage: 'Outdated: Upstream documents changed.' } : s.agents.agent03,
        },
      };
    });

    store.addNotification({
      title: 'Gate 1 Human Approval Required',
      message: `Review and approve Document Revision ${store.getState().documents.revision} before running Agent 03.`,
      level: 'amber',
      agent: 'Agent 02',
    });
    return { ok: true };
  },

  resolveDocumentApproval({ action, reason = '' }) {
    store.setState((s) => {
      const rev = s.documents.revision;
      const isApprove = action === 'approved';
      return {
        ...s,
        documents: {
          ...s.documents,
          approvedRevision: isApprove ? rev : s.documents.approvedRevision,
        },
        approvals: {
          ...s.approvals,
          documents: {
            gate: 'Gate 1 · Test Design Documents',
            status: isApprove ? 'approved' : 'rejected',
            revision: rev,
            approvedRevision: isApprove ? rev : null,
            decidedBy: 'Lakshay Gupta',
            decidedAt: new Date().toISOString(),
            reason: reason || (isApprove ? `Approved Document Revision ${rev}` : 'Changes requested by reviewer'),
          },
          history: [
            {
              id: uid('APR'),
              gate: 'Gate 1 · Test Design',
              revision: rev,
              action: isApprove ? 'approved' : 'rejected',
              actor: 'Lakshay Gupta',
              at: new Date().toISOString(),
              note: reason || (isApprove ? `Approved Doc Rev ${rev}` : 'Rejected for revision'),
            },
            ...s.approvals.history,
          ],
        },
        currentRun: { ...s.currentRun, status: isApprove ? 'idle' : 'awaiting_approval', activeAgentId: isApprove ? 'agent03' : 'agent02' },
      };
    });

    store.addNotification({
      title: action === 'approved' ? 'Gate 1 Approved' : 'Gate 1 Rejected',
      message: action === 'approved'
        ? `Document Revision ${store.getState().documents.revision} approved. Agent 03 is now eligible.`
        : `Document Revision ${store.getState().documents.revision} rejected. Edit documents and re-submit.`,
      level: action === 'approved' ? 'teal' : 'rose',
      agent: 'Approval Gate 1',
    });
  },

  async runAgent03() {
    const check = checkAgentEligibility('agent03');
    if (!check.eligible) return { ok: false, error: check.reason };

    activeAbortController = new AbortController();
    const signal = activeAbortController.signal;

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent03' },
      automation: { ...s.automation, streaming: true },
      agents: {
        ...s.agents,
        agent03: { ...s.agents.agent03, status: 'running', progress: 22, lastMessage: `Streaming ${s.automation.engine === 'playwright' ? 'Python Playwright' : 'Java Selenium/TestNG'} code...` },
      },
    }));

    await sleep(600);
    if (isCancelled(signal)) return { ok: false, cancelled: true };
    store.setState((s) => ({
      ...s,
      agents: { ...s.agents, agent03: { ...s.agents.agent03, progress: 68, lastMessage: 'Mapping page objects, locators, and traceability tags...' } },
    }));
    await sleep(650);
    if (isCancelled(signal)) return { ok: false, cancelled: true };

    addTokensDemo('agent03', 2950, 2680);

    store.setState((s) => {
      const nextRev = s.automation.revision + 1;
      const refreshedFiles = (s.automation.files.length ? s.automation.files : [...createPlaywrightFiles(), ...createSeleniumJavaFiles()]).map((f) => ({
        ...f,
        revision: nextRev,
        status: 'generated',
      }));
      return {
        ...s,
        automation: {
          ...s.automation,
          revision: nextRev,
          streaming: false,
          files: refreshedFiles,
          validationSummary: { valid: true, errors: 0, warnings: 1, message: 'Static syntax check passed. 1 fragile locator noted for monitoring.' },
        },
        approvals: {
          ...s.approvals,
          automation: {
            gate: 'Gate 2 · Automation Scripts',
            status: 'pending',
            revision: nextRev,
            approvedRevision: s.approvals.automation.approvedRevision,
            decidedBy: null,
            decidedAt: null,
            reason: `Awaiting human code approval for Automation Revision ${nextRev}`,
          },
        },
        currentRun: { ...s.currentRun, status: 'awaiting_approval', activeAgentId: 'agent03' },
        agents: {
          ...s.agents,
          agent03: { ...s.agents.agent03, status: 'completed', progress: 100, durationMs: 1250, lastMessage: `Generated Code Rev ${nextRev}. Gate 2 approval required.` },
        },
      };
    });

    store.addNotification({
      title: 'Gate 2 Human Approval Required',
      message: `Inspect and approve Automation Revision ${store.getState().automation.revision} before execution.`,
      level: 'amber',
      agent: 'Agent 03',
    });
    return { ok: true };
  },

  resolveAutomationApproval({ action, reason = '' }) {
    store.setState((s) => {
      const rev = s.automation.revision;
      const isApprove = action === 'approved';
      return {
        ...s,
        automation: {
          ...s.automation,
          approvedRevision: isApprove ? rev : s.automation.approvedRevision,
          files: s.automation.files.map((f) => ({
            ...f,
            status: isApprove ? 'approved' : f.status,
          })),
        },
        approvals: {
          ...s.approvals,
          automation: {
            gate: 'Gate 2 · Automation Scripts',
            status: isApprove ? 'approved' : 'rejected',
            revision: rev,
            approvedRevision: isApprove ? rev : null,
            decidedBy: 'Lakshay Gupta',
            decidedAt: new Date().toISOString(),
            reason: reason || (isApprove ? `Approved Automation Revision ${rev}` : 'Revision required'),
          },
          history: [
            {
              id: uid('APR'),
              gate: 'Gate 2 · Automation',
              revision: rev,
              action: isApprove ? 'approved' : 'rejected',
              actor: 'Lakshay Gupta',
              at: new Date().toISOString(),
              note: reason || (isApprove ? `Approved Code Rev ${rev}` : 'Rejected scripts'),
            },
            ...s.approvals.history,
          ],
        },
        currentRun: { ...s.currentRun, status: isApprove ? 'idle' : 'awaiting_approval', activeAgentId: isApprove ? 'agent04' : 'agent03' },
      };
    });

    store.addNotification({
      title: action === 'approved' ? 'Gate 2 Approved' : 'Gate 2 Rejected',
      message: action === 'approved'
        ? `Automation Revision ${store.getState().automation.revision} approved. Ready for Agent 04 execution.`
        : 'Automation approval rejected. Update scripts before execution.',
      level: action === 'approved' ? 'teal' : 'rose',
      agent: 'Approval Gate 2',
    });
  },

  /**
   * Executes filtered or explicitly specified test cases in a NEW Attempt object
   * without mutating historical attempts or regenerating scripts.
   */
  async runAgent04({ explicitTestIds = null, scopeLabel = null } = {}) {
    const state = store.getState();
    const check = checkAgentEligibility('agent04', state);
    if (!check.eligible && !explicitTestIds) return { ok: false, error: check.reason };

    const targetTests = explicitTestIds
      ? state.documents.testCases.filter((tc) => explicitTestIds.includes(tc.id))
      : getFilteredTestCases(state);

    if (targetTests.length === 0) {
      return { ok: false, error: 'No test cases matched for execution. Execution aborted cleanly.' };
    }

    activeAbortController = new AbortController();
    const signal = activeAbortController.signal;
    const cfg = state.executionConfig;
    const attemptNumber = state.execution.attempts.length + 1;
    const repairApplied = state.repairs.some((r) => r.id === 'REP-001' && r.status === 'accepted');

    const newAttempt = {
      attemptNumber,
      id: `ATT-00${attemptNumber}`,
      startedAt: new Date().toISOString(),
      completedAt: null,
      durationMs: 0,
      engine: cfg.engine,
      browser: cfg.browser,
      headed: cfg.headed,
      codeRevision: state.automation.revision,
      isDemo: true,
      scopeLabel: scopeLabel || `${cfg.suite === 'ALL' ? 'Filtered Suite' : cfg.suite} (${targetTests.length} tests)`,
      results: [],
      logs: [
        {
          at: new Date().toLocaleTimeString([], { hour12: false }),
          level: 'INFO',
          source: 'Agent 04',
          msg: `[DEMO] Starting Attempt #${attemptNumber} (${cfg.engine} / ${cfg.browser} / ${cfg.headed ? 'headed' : 'headless'}) reusing approved Code Rev ${state.automation.revision}.`,
        },
      ],
      network: [],
      popupEvents: [],
    };

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent04' },
      agents: {
        ...s.agents,
        agent04: { ...s.agents.agent04, status: 'running', progress: 5, lastMessage: `Executing Attempt #${attemptNumber} (0/${targetTests.length})...` },
      },
      execution: {
        ...s.execution,
        running: true,
        progressPct: 5,
        currentTestId: targetTests[0].id,
        attempts: [newAttempt, ...s.execution.attempts],
      },
      ui: { ...s.ui, agent04SelectedAttemptIdx: 0, agent04SelectedTestId: targetTests[0].id },
    }));

    const startTime = Date.now();

    for (let i = 0; i < targetTests.length; i++) {
      if (isCancelled(signal)) return { ok: false, cancelled: true };
      const tc = targetTests[i];
      const pct = Math.round(((i + 0.4) / targetTests.length) * 100);

      store.setState((s) => ({
        ...s,
        agents: {
          ...s.agents,
          agent04: { ...s.agents.agent04, progress: pct, lastMessage: `Running ${tc.id}: ${tc.title.slice(0, 42)}...` },
        },
        execution: { ...s.execution, currentTestId: tc.id, progressPct: pct },
        ui: { ...s.ui, agent04SelectedTestId: tc.id },
      }));

      await sleep(420);
      if (isCancelled(signal)) return { ok: false, cancelled: true };

      // Deterministic realistic outcomes: Negative tests PASS on expected rejection;
      // TC-006 fails until REP-001 locator repair is accepted & re-approved!
      let status = 'passed';
      let error = null;
      if (tc.id === 'TC-006' && !repairApplied) {
        status = 'failed';
        error = 'TimeoutError: Locator "#checkout-submit-primary" not found within 8000ms (DOM refactored to [data-testid="place-order-cta"]).';
      } else if (tc.id === 'TC-008' && !cfg.headed && attemptNumber === 1) {
        status = 'skipped';
        error = 'Skipped under desktop viewport preset.';
      }

      const dur = status === 'skipped' ? 0 : 1200 + (i * 310);
      const isNeg = tc.technique === 'Negative';
      const resultObj = {
        testId: tc.id,
        title: tc.title,
        status,
        durationMs: dur,
        technique: tc.technique,
        priority: tc.priority,
        severity: tc.severity,
        negativeExpectedPass: isNeg && status === 'passed',
        error,
        assertions: status === 'passed'
          ? [{ label: isNeg ? 'Application rejected invalid input as expected (Negative Test PASS)' : 'Expected UI state and values verified', passed: true }]
          : status === 'failed'
            ? [{ label: 'Submit CTA interaction & confirmation receipt', passed: false }]
            : [],
        evidenceTitle: status === 'passed'
          ? `${isNeg ? 'Negative Test PASS' : 'Verified'} — ${tc.id}`
          : status === 'failed'
            ? `Failure Snapshot — ${tc.id}`
            : `Skipped — ${tc.id}`,
        evidenceType: 'demonstration',
        steps: [
          { step: 1, action: `navigate ${state.currentRun.targetUrl}`, ms: 420, status: 'passed' },
          { step: 2, action: `execute ${tc.id} steps`, ms: Math.max(200, dur - 520), status: status === 'failed' ? 'failed' : 'passed' },
          { step: 3, action: isNeg ? 'assert expected rejection error' : 'assert expected outcome', ms: 100, status },
        ],
      };

      store.setState((s) => {
        const attempts = [...s.execution.attempts];
        const cur = { ...attempts[0] };
        cur.results = [...cur.results, resultObj];
        cur.logs = [
          ...cur.logs,
          {
            at: new Date().toLocaleTimeString([], { hour12: false }),
            level: status === 'passed' ? 'PASS' : status === 'failed' ? 'ERROR' : 'WARN',
            source: tc.id,
            msg: status === 'passed'
              ? `${isNeg ? 'Negative test PASSED (expected rejection confirmed)' : 'Passed'} in ${(dur / 1000).toFixed(2)}s.`
              : error || `Marked ${status}.`,
          },
        ];
        cur.network = [
          ...cur.network,
          {
            method: isNeg ? 'POST' : 'GET',
            url: isNeg ? '/api/validate' : '/checkout',
            status: status === 'failed' ? 503 : isNeg ? 422 : 200,
            ms: 140 + i * 35,
            testId: tc.id,
            note: isNeg ? 'Expected rejection (Negative Test Pass)' : status === 'failed' ? 'Gateway spike' : 'OK',
          },
        ];
        attempts[0] = cur;
        return { ...s, execution: { ...s.execution, attempts } };
      });
    }

    const totalDur = Date.now() - startTime;
    addTokensDemo('agent04', 420, 260, attemptNumber > 1 ? 'retryTokens' : null);

    store.setState((s) => {
      const attempts = [...s.execution.attempts];
      const cur = {
        ...attempts[0],
        completedAt: new Date().toISOString(),
        durationMs: totalDur,
      };
      cur.replayFrames = buildReplayFramesForAttempt(cur, s.currentRun.targetUrl);
      attempts[0] = cur;
      const passed = cur.results.filter((r) => r.status === 'passed').length;
      const failed = cur.results.filter((r) => r.status === 'failed').length;
      const skipped = cur.results.filter((r) => r.status === 'skipped').length;
      const passRate = cur.results.length ? Math.round((passed / cur.results.length) * 100) : 0;

      return {
        ...s,
        execution: { ...s.execution, running: false, currentTestId: null, progressPct: 100, attempts },
        replay: {
          playing: false,
          speed: s.replay.speed || 1,
          stepIndex: 0,
          attemptId: cur.id,
          frames: cur.replayFrames,
        },
        currentRun: { ...s.currentRun, status: 'idle', activeAgentId: 'agent05' },
        agents: {
          ...s.agents,
          agent04: { ...s.agents.agent04, status: 'completed', progress: 100, durationMs: totalDur, lastMessage: `Attempt #${attemptNumber}: ${passed} passed, ${failed} failed, ${skipped} skipped (${passRate}%).` },
        },
        runHistory: s.runHistory.map((h) =>
          h.id === s.currentRun.id ? { ...h, status: 'completed', passed, failed, skipped, passRate } : h
        ),
      };
    });

    store.addNotification({
      title: `Attempt #${attemptNumber} Completed (DEMO)`,
      message: 'Historical attempts preserved. Proceed to Agent 05 Reporting or inspect evidence.',
      level: 'teal',
      agent: 'Agent 04',
    });
    return { ok: true };
  },

  async runAgent05() {
    const check = checkAgentEligibility('agent05');
    if (!check.eligible) return { ok: false, error: check.reason };

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent05' },
      agents: { ...s.agents, agent05: { ...s.agents.agent05, status: 'running', progress: 45, lastMessage: 'Aggregating metrics & compiling report previews...' } },
    }));
    await sleep(750);
    addTokensDemo('agent05', 680, 410);

    store.setState((s) => ({
      ...s,
      reports: { ...s.reports, generatedAt: new Date().toISOString() },
      currentRun: { ...s.currentRun, status: 'idle', activeAgentId: 'agent06' },
      agents: { ...s.agents, agent05: { ...s.agents.agent05, status: 'completed', progress: 100, durationMs: 750, lastMessage: 'Compiled Log, ExtentReports & Allure demonstration previews.' } },
    }));
    store.addNotification({ title: 'Agent 05 Reports Ready (DEMO)', message: 'Updated analytics & labeled demonstration report previews.', level: 'teal', agent: 'Agent 05' });
    return { ok: true };
  },

  async runAgent06() {
    const check = checkAgentEligibility('agent06');
    if (!check.eligible) return { ok: false, error: check.reason };

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'running', activeAgentId: 'agent06' },
      agents: { ...s.agents, agent06: { ...s.agents.agent06, status: 'running', progress: 50, lastMessage: 'Classifying failures, duplicate signatures & root causes...' } },
    }));
    await sleep(800);
    addTokensDemo('agent06', 890, 540);

    store.setState((s) => ({
      ...s,
      currentRun: { ...s.currentRun, status: 'completed', activeAgentId: 'agent06' },
      agents: { ...s.agents, agent06: { ...s.agents.agent06, status: 'completed', progress: 100, durationMs: 800, lastMessage: `Triaged ${s.defects.length} findings ready for human Jira review.` } },
    }));
    store.addNotification({ title: 'Agent 06 BugHunter Complete (DEMO)', message: 'Defect classifications updated. Review before confirming Jira upload.', level: 'teal', agent: 'Agent 06' });
    return { ok: true };
  },

  /**
   * Complete pipeline orchestrator: runs eligible agents sequentially and stops honestly
   * at Human Approval Gates instead of bypassing them.
   */
  async runFullPipeline() {
    const state = store.getState();
    if (state.agents.agent01.status !== 'completed') {
      const r1 = await this.runAgent01({
        mode: state.ui.agent01Tab,
        promptText: state.storyInput.promptText,
        targetUrl: state.storyInput.optionalUrl || state.currentRun.targetUrl,
        jiraStoryKey: state.storyInput.jira.selectedStoryKey,
      });
      if (!r1.ok) return r1;
    }

    if (store.getState().agents.agent02.status !== 'completed') {
      const r2 = await this.runAgent02();
      if (!r2.ok) return r2;
    }

    const s2 = store.getState();
    if (s2.approvals.documents.status !== 'approved' || s2.approvals.documents.approvedRevision !== s2.documents.revision) {
      return { ok: true, pausedAt: 'gate1', message: 'Pipeline paused at Human Approval Gate 1 (Test Design Documents).' };
    }

    if (s2.agents.agent03.status !== 'completed' || s2.agents.agent03.status === 'outdated') {
      const r3 = await this.runAgent03();
      if (!r3.ok) return r3;
    }

    const s3 = store.getState();
    if (s3.approvals.automation.status !== 'approved' || s3.approvals.automation.approvedRevision !== s3.automation.revision) {
      return { ok: true, pausedAt: 'gate2', message: 'Pipeline paused at Human Approval Gate 2 (Automation Scripts).' };
    }

    const r4 = await this.runAgent04();
    if (!r4.ok) return r4;
    await this.runAgent05();
    await this.runAgent06();
    return { ok: true, completed: true };
  },

  /**
   * Accept/Reject an AI Repair proposal.
   * CRITICAL INVARIANT: Accepting a code change to an approved script invalidates Gate 2 approval!
   */
  resolveRepair(repairId, decision) {
    const state = store.getState();
    const repair = state.repairs.find((r) => r.id === repairId);
    if (!repair) return;

    if (decision === 'accepted') {
      addTokensDemo(null, 210, 140, 'repairTokens');
      store.setState((s) => {
        const nextCodeRev = s.automation.revision + 1;
        const files = s.automation.files.map((f) => {
          if (f.id !== repair.fileId) return f;
          const patched = f.content.includes(repair.beforeSnippet.trim())
            ? f.content.replace(repair.beforeSnippet.trim(), repair.afterSnippet.trim())
            : f.content;
          return {
            ...f,
            content: patched,
            revision: nextCodeRev,
            status: 'outdated',
            history: [
              { rev: nextCodeRev, at: new Date().toISOString(), author: 'AI Repair (Human Accepted)', note: `Applied ${repair.id}: ${repair.classification}` },
              ...f.history,
            ],
          };
        });

        const cascaded = invalidateDownstream(s, 'agent04', `AI Repair ${repair.id} patched ${repair.filePath}`);
        const wasApproved = s.approvals.automation.status === 'approved';
        return {
          ...s,
          agents: cascaded.agents,
          repairs: s.repairs.map((r) => (r.id === repairId ? { ...r, status: 'accepted' } : r)),
          automation: { ...s.automation, revision: nextCodeRev, files },
          approvals: {
            ...s.approvals,
            automation: {
              ...s.approvals.automation,
              status: wasApproved ? 'outdated' : 'pending',
              revision: nextCodeRev,
              reason: `Invalidated by AI Repair ${repair.id} patch to ${repair.filePath}. Renewed human approval required before re-execution.`,
            },
          },
          currentRun: { ...s.currentRun, status: 'awaiting_approval' },
        };
      });

      store.addNotification({
        title: 'AI Repair Applied — Re-Approval Required',
        message: `${repair.filePath} patched to Rev ${store.getState().automation.revision}. Prior Gate 2 approval invalidated.`,
        level: 'amber',
        agent: 'AI Repair',
      });
    } else {
      store.setState((s) => ({
        ...s,
        repairs: s.repairs.map((r) => (r.id === repairId ? { ...r, status: 'rejected' } : r)),
      }));
      store.addNotification({ title: 'AI Repair Rejected', message: `Proposal ${repair.id} dismissed without modifying scripts.`, level: 'info', agent: 'AI Repair' });
    }
  },

  async submitDefectsToJiraDemo(defectIds) {
    await sleep(650);
    store.setState((s) => {
      let counter = 1490;
      const defects = s.defects.map((d) => {
        if (!defectIds.includes(d.id)) return d;
        counter += 1;
        return {
          ...d,
          jiraStatus: 'submitted_demo',
          jiraKey: `DEMO-SHOP-${counter}`,
        };
      });
      return { ...s, defects };
    });
    store.addNotification({
      title: 'Jira Upload Simulated (DEMO)',
      message: `Created ${defectIds.length} labeled demonstration Jira issue(s). Live Jira creation requires Codex backend.`,
      level: 'amber',
      agent: 'Agent 06',
    });
    return { ok: true };
  },

  async askHelpdesk(userPrompt) {
    const safeUserText = redactSecrets(userPrompt);
    const state = store.getState();
    const userMsg = { id: uid('msg'), role: 'user', at: new Date().toISOString(), content: safeUserText };
    const assistantId = uid('msg');

    store.setState((s) => ({
      ...s,
      helpdesk: {
        loading: true,
        messages: [...s.helpdesk.messages, userMsg, { id: assistantId, role: 'assistant', at: new Date().toISOString(), content: '' }],
      },
    }));

    // Build context-aware, honest response
    const q = safeUserText.toLowerCase();
    let answer = '';
    if (q.includes('tc-006') || q.includes('fail')) {
      answer =
        `**Root Cause Analysis for \`TC-006\` (DEMO DATA)**\n\n` +
        `1. **Locator Drift**: \`pages/checkout_page.py\` queried \`#checkout-submit-primary\`, which was renamed in staging to \`[data-testid="place-order-cta"]\`.\n` +
        `2. **Gateway 503**: \`POST /api/orders\` also returned HTTP 503 during Attempt #1 (logged in BugHunter as \`DEF-001\`).\n\n` +
        `Recommended next steps:\n- Open the **AI Repair** dock and review \`REP-001\`.\n- Accepting \`REP-001\` updates the locator and requires renewed **Gate 2** approval before rerunning \`TC-006\`.`;
    } else if (q.includes('negative') || q.includes('tc-004') || q.includes('tc-005')) {
      answer =
        `**Why Negative Tests \`TC-004\` and \`TC-005\` Are Marked PASSED**\n\n` +
        `In AEROTEST OPS, a negative test verifies that the application **safely rejects invalid input**.\n` +
        `- \`TC-004\` submits expired code \`WINTER2024\` and asserts HTTP \`422\` + banner *"Promo code has expired"*.\n` +
        `- \`TC-005\` submits 2-digit CVV \`12\` and asserts zero calls to \`POST /api/payments/charge\`.\n\n` +
        `Because the system rejected both invalid inputs as specified, both negative test cases **PASS**.`;
    } else if (q.includes('approval') || q.includes('gate') || q.includes('invalid')) {
      answer =
        `**Human-in-the-Loop Approval Lifecycle**\n\n` +
        `- **Gate 1** locks Document Revision \`rev-${state.documents.revision}\` before Agent 03 generates code.\n` +
        `- **Gate 2** locks Automation Revision \`rev-${state.automation.revision}\` before Agent 04 executes browser tests.\n` +
        `- Any edit to approved scripts or accepted **AI Repair** patch bumps the revision and marks prior approval \`OUTDATED\`, requiring explicit human re-approval.`;
    } else {
      answer =
        `**AEROTEST OPS Context Summary** (\`${state.currentRun.id}\` · ${state.serviceMode.toUpperCase()} Mode)\n\n` +
        `- **Active View**: \`${state.ui.route}\`\n` +
        `- **Documents**: Rev \`${state.documents.revision}\` (${state.documents.testCases.length} test cases, Gate 1: **${state.approvals.documents.status}**)\n` +
        `- **Automation**: \`${state.automation.engine}\` Rev \`${state.automation.revision}\` (Gate 2: **${state.approvals.automation.status}**)\n` +
        `- **Token Spend**: \`${state.tokens.totalTokens.toLocaleString()}\` tokens (estimated demo)\n\n` +
        `\`\`\`python\n# Tip: Press Ctrl+K anywhere to open the Command Palette\n# or switch Guided / Advanced mode in the top telemetry bar.\n\`\`\``;
    }

    // Stream word-by-word smoothly
    const chunks = answer.split(' ');
    let acc = '';
    for (let i = 0; i < chunks.length; i += 3) {
      acc += (i > 0 ? ' ' : '') + chunks.slice(i, i + 3).join(' ');
      store.setState((s) => ({
        ...s,
        helpdesk: {
          ...s.helpdesk,
          messages: s.helpdesk.messages.map((m) => (m.id === assistantId ? { ...m, content: acc } : m)),
        },
      }));
      await sleep(35);
    }

    addTokensDemo(null, 180, 210, 'helpdeskTokens');
    store.setState((s) => ({ ...s, helpdesk: { ...s.helpdesk, loading: false } }));
  },
};
