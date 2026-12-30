/**
 * AEROTEST OPS — Centralized Frontend API Adapter
 * Single integration boundary between UI components and Demonstration vs Codex Live Backend.
 * Never fabricates live backend responses when Live API mode is selected.
 */

import { store } from '../core/store.js';
import { demoService, checkAgentEligibility, getFilteredTestCases } from './demoService.js';

async function liveFetch(endpoint, options = {}) {
  try {
    const res = await fetch(endpoint, {
      headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      return {
        ok: false,
        status: res.status,
        error: data.message || data.error || `HTTP ${res.status} from ${endpoint}`,
        notImplemented: res.status === 501,
        data,
      };
    }
    return { ok: true, status: res.status, data };
  } catch (err) {
    return {
      ok: false,
      status: 0,
      error: `Network error calling ${endpoint}: ${err.message}`,
    };
  }
}

function isDemo() {
  return store.getState().serviceMode === 'demo';
}

export const apiAdapter = {
  checkAgentEligibility,
  getFilteredTestCases,

  async checkHealth() {
    const res = await liveFetch('/api/health');
    if (res.ok) {
      store.setState((s) => ({
        ...s,
        connection: {
          ...s.connection,
          backendImplemented: Boolean(res.data.backend_implemented),
          lastHealthCheck: new Date().toISOString(),
          hostMessage: res.data.message || 'Flask host active.',
        },
      }));
    }
    return res;
  },

  async fetchHostDiagnostics() {
    store.setState((s) => ({
      ...s,
      diagnostics: { ...s.diagnostics, loading: true, error: null },
    }));
    const res = await liveFetch('/api/diagnostics/host');
    if (res.ok) {
      store.setState((s) => ({
        ...s,
        diagnostics: {
          source: res.data.source || 'live_host_probe',
          lastCheckedAt: res.data.timestamp || new Date().toISOString(),
          loading: false,
          error: null,
          checks: res.data.checks || [],
        },
      }));
    } else {
      store.setState((s) => ({
        ...s,
        diagnostics: { ...s.diagnostics, loading: false, error: res.error },
      }));
    }
    return res;
  },

  async createRun(payload) {
    if (isDemo()) return { ok: true, runId: demoService.createNewRun(payload) };
    return liveFetch('/api/runs', { method: 'POST', body: JSON.stringify(payload) });
  },

  async runAgent(agentId, payload = {}) {
    if (isDemo()) {
      if (agentId === 'agent01') return demoService.runAgent01(payload);
      if (agentId === 'agent02') return demoService.runAgent02(payload);
      if (agentId === 'agent03') return demoService.runAgent03(payload);
      if (agentId === 'agent04') return demoService.runAgent04(payload);
      if (agentId === 'agent05') return demoService.runAgent05(payload);
      if (agentId === 'agent06') return demoService.runAgent06(payload);
    }
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/agents/${encodeURIComponent(agentId)}/run`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async runPipeline() {
    if (isDemo()) return demoService.runFullPipeline();
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/pipeline/run`, { method: 'POST' });
  },

  async cancelRun() {
    if (isDemo()) {
      demoService.cancelActiveOperations();
      return { ok: true };
    }
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/cancel`, { method: 'POST' });
  },

  async resolveDocumentApproval(payload) {
    if (isDemo()) {
      demoService.resolveDocumentApproval(payload);
      return { ok: true };
    }
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/approvals/documents`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async resolveAutomationApproval(payload) {
    if (isDemo()) {
      demoService.resolveAutomationApproval(payload);
      return { ok: true };
    }
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/approvals/automation`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async resolveRepair(repairId, decision) {
    if (isDemo()) {
      demoService.resolveRepair(repairId, decision);
      return { ok: true };
    }
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/repairs/${encodeURIComponent(repairId)}`, {
      method: 'POST',
      body: JSON.stringify({ decision }),
    });
  },

  async submitDefectsToJira(defectIds) {
    if (isDemo()) return demoService.submitDefectsToJiraDemo(defectIds);
    const runId = store.getState().currentRun.id;
    return liveFetch(`/api/runs/${encodeURIComponent(runId)}/defects/jira-submit`, {
      method: 'POST',
      body: JSON.stringify({ defect_ids: defectIds, human_confirmed: true }),
    });
  },

  async askHelpdesk(prompt) {
    if (isDemo()) return demoService.askHelpdesk(prompt);
    const runId = store.getState().currentRun.id;
    return liveFetch('/api/helpdesk/chat', {
      method: 'POST',
      body: JSON.stringify({ run_id: runId, message: prompt }),
    });
  },

  async testJiraConnection(config) {
    if (isDemo()) {
      return {
        ok: false,
        demoNotice: true,
        error: 'Live Jira REST connection requires Codex backend. Demo Jira stories are clearly labeled as DEMO.',
      };
    }
    return liveFetch('/api/integrations/jira/test', { method: 'POST', body: JSON.stringify(config) });
  },
};
