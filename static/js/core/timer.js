/**
 * AEROTEST OPS — Global Workflow Timer
 * Updates at 1 Hz (no high-frequency DOM thrashing) and reconciles cleanly with backend timestamps.
 */

import { store } from './store.js';

class GlobalTimer {
  constructor() {
    this._interval = null;
    this._listeners = new Set();
  }

  start() {
    if (this._interval) return;
    this._interval = setInterval(() => this._tick(), 1000);
  }

  stop() {
    if (this._interval) {
      clearInterval(this._interval);
      this._interval = null;
    }
  }

  subscribe(fn) {
    this._listeners.add(fn);
    return () => this._listeners.delete(fn);
  }

  _tick() {
    const state = store.getState();
    const timer = state.timer;
    if (!timer.running) return;

    const now = Date.now();
    const delta = Math.min(2000, Math.max(0, now - (timer.lastTickAt || now)));

    const agents = state.agents;
    const runningAgent = Object.values(agents).find((a) => a.status === 'running');
    const awaitingApproval =
      state.approvals.documents.status === 'pending' ||
      state.approvals.automation.status === 'pending' ||
      state.repairs.some((r) => r.status === 'proposed');

    const nextTimer = {
      ...timer,
      lastTickAt: now,
      totalMs: timer.totalMs + delta,
      activeProcessingMs: runningAgent ? timer.activeProcessingMs + delta : timer.activeProcessingMs,
      approvalWaitMs: !runningAgent && awaitingApproval ? timer.approvalWaitMs + delta : timer.approvalWaitMs,
      executionMs: agents.agent04.status === 'running' ? timer.executionMs + delta : timer.executionMs,
      repairMs: state.repairs.some((r) => r.status === 'analyzing') ? timer.repairMs + delta : timer.repairMs,
      reportGenMs: agents.agent05.status === 'running' ? timer.reportGenMs + delta : timer.reportGenMs,
      perAgentMs: {
        ...timer.perAgentMs,
        ...(runningAgent ? { [runningAgent.id]: (timer.perAgentMs[runningAgent.id] || 0) + delta } : {}),
      },
    };

    // Mutate timer quietly without triggering full workspace re-render; notify lightweight timer displays
    store.patchTimerSilent(nextTimer);
    this._listeners.forEach((fn) => fn(nextTimer));
  }

  reconcileFromBackend(serverTimingPayload) {
    if (!serverTimingPayload) return;
    const current = store.getState().timer;
    const merged = {
      ...current,
      ...serverTimingPayload,
      lastTickAt: Date.now(),
      reconciledAt: new Date().toISOString(),
    };
    store.patchTimerSilent(merged);
    this._listeners.forEach((fn) => fn(merged));
  }
}

export const globalTimer = new GlobalTimer();
