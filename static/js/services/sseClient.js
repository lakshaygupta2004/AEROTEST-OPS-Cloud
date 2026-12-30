/**
 * AEROTEST OPS — Live Server-Sent Events (SSE) Client with Polling Fallback
 * Ready for Codex backend event stream (/api/runs/{run_id}/events).
 */

import { store } from '../core/store.js';

export const SUPPORTED_EVENTS = [
  'run.created', 'run.started', 'run.completed', 'run.failed', 'run.cancelled',
  'agent.started', 'agent.progress', 'agent.completed', 'agent.failed',
  'artifact.created', 'artifact.updated',
  'approval.required', 'approval.resolved',
  'execution.started', 'execution.step', 'execution.screenshot', 'execution.test_result', 'execution.completed',
  'repair.detected', 'repair.proposed', 'repair.completed',
  'tokens.updated', 'report.generated', 'defect.detected', 'log.appended',
];

export class RunEventClient {
  constructor() {
    this._source = null;
    this._pollTimer = null;
    this._retryMs = 1500;
    this._activeRunId = null;
    this._handlers = new Set();
  }

  onEvent(fn) {
    this._handlers.add(fn);
    return () => this._handlers.delete(fn);
  }

  connect(runId) {
    this.disconnect();
    this._activeRunId = runId;

    const state = store.getState();
    if (state.serviceMode === 'demo') {
      store.setState((s) => ({
        ...s,
        connection: { ...s.connection, sseStatus: 'demo_simulated' },
      }));
      return;
    }

    if (typeof EventSource === 'undefined') {
      this._startPolling(runId);
      return;
    }

    try {
      const url = `/api/runs/${encodeURIComponent(runId)}/events`;
      this._source = new EventSource(url);

      this._source.onopen = () => {
        this._retryMs = 1500;
        store.setState((s) => ({
          ...s,
          connection: { ...s.connection, sseStatus: 'connected' },
        }));
      };

      SUPPORTED_EVENTS.forEach((evtType) => {
        this._source.addEventListener(evtType, (event) => {
          try {
            const payload = JSON.parse(event.data);
            this._emit(evtType, payload);
          } catch {
            // Ignore malformed chunk
          }
        });
      });

      this._source.onerror = () => {
        if (this._source) {
          this._source.close();
          this._source = null;
        }
        store.setState((s) => ({
          ...s,
          connection: { ...s.connection, sseStatus: 'reconnecting' },
        }));
        this._startPolling(runId);
      };
    } catch {
      this._startPolling(runId);
    }
  }

  _startPolling(runId) {
    if (this._pollTimer) clearInterval(this._pollTimer);
    this._pollTimer = setInterval(async () => {
      if (store.getState().serviceMode !== 'live') {
        this.disconnect();
        return;
      }
      try {
        const res = await fetch(`/api/runs/${encodeURIComponent(runId)}/status`);
        if (res.ok) {
          const data = await res.json();
          this._emit('run.poll', data);
          store.setState((s) => ({
            ...s,
            connection: { ...s.connection, sseStatus: 'connected' },
          }));
        } else {
          store.setState((s) => ({
            ...s,
            connection: { ...s.connection, sseStatus: 'disconnected' },
          }));
        }
      } catch {
        store.setState((s) => ({
          ...s,
          connection: { ...s.connection, sseStatus: 'disconnected' },
        }));
      }
    }, Math.min(10000, this._retryMs));
    this._retryMs = Math.min(10000, this._retryMs * 1.5);
  }

  _emit(type, payload) {
    this._handlers.forEach((fn) => fn({ type, payload }));
  }

  disconnect() {
    if (this._source) {
      this._source.close();
      this._source = null;
    }
    if (this._pollTimer) {
      clearInterval(this._pollTimer);
      this._pollTimer = null;
    }
    this._activeRunId = null;
  }
}

export const runEventClient = new RunEventClient();
