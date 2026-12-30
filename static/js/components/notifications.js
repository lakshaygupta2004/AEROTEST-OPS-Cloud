/**
 * AEROTEST OPS — Notification Center Drawer & Global Timer Popover
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { formatDuration, formatTimestamp } from '../core/utils.js';

export function renderNotificationDrawer(state) {
  const root = document.getElementById('notification-drawer-root');
  if (!root) return;
  if (!state.ui.notificationDrawerOpen) {
    root.hidden = true;
    root.innerHTML = '';
    return;
  }

  root.hidden = false;
  const list = state.notifications || [];

  root.innerHTML = `
    <div class="drawer-panel" role="dialog" aria-label="Notification Center">
      <div class="modal-header">
        <div>
          <h3 style="font-size:var(--text-md);">Notification Center</h3>
          <span class="eyebrow">${list.filter((n) => !n.read).length} unread</span>
        </div>
        <div style="display:flex;gap:6px;">
          <button type="button" class="btn btn-sm" data-mark-all-read>Mark all read</button>
          <button type="button" class="btn btn-ghost btn-icon" data-close-drawer aria-label="Close notifications">${icon('x', 16)}</button>
        </div>
      </div>
      <div style="flex:1;overflow-y:auto;padding:12px;display:flex;flex-direction:column;gap:8px;">
        ${list.length ? list.map((n) => `
          <div class="callout ${n.level === 'amber' ? 'callout-amber' : n.level === 'rose' ? 'callout-rose' : n.level === 'teal' ? 'callout-teal' : ''}" style="${n.read ? 'opacity:0.74;' : ''}">
            <div style="flex:1;min-width:0;">
              <div style="display:flex;justify-content:space-between;gap:8px;margin-bottom:3px;">
                <strong>${escapeHtml(n.title)}</strong>
                <span class="mono muted" style="font-size:10px;">${formatTimestamp(n.timestamp)}</span>
              </div>
              <p class="secondary">${escapeHtml(n.message)}</p>
              ${n.agent ? `<span class="pill" style="margin-top:6px;">${escapeHtml(n.agent)}</span>` : ''}
            </div>
          </div>
        `).join('') : '<div class="empty-state">No notifications yet.</div>'}
      </div>
    </div>
  `;

  root.onclick = (e) => {
    if (e.target === root) store.updateUi({ notificationDrawerOpen: false });
  };
  root.querySelector('[data-close-drawer]')?.addEventListener('click', () => store.updateUi({ notificationDrawerOpen: false }));
  root.querySelector('[data-mark-all-read]')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      notifications: s.notifications.map((n) => ({ ...n, read: true })),
    }));
  });
}

export function renderTimerPopover(state) {
  const root = document.getElementById('timer-popover-root');
  if (!root) return;
  if (!state.ui.timerPopoverOpen) {
    root.hidden = true;
    root.innerHTML = '';
    return;
  }

  const t = state.timer;
  root.hidden = false;
  root.innerHTML = `
    <div class="popover-card" role="dialog" aria-label="Global Workflow Timing Telemetry">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;">
        <div>
          <div class="eyebrow">Global Workflow Timer</div>
          <div style="font-size:1.35rem;font-weight:700;" class="mono tabular" data-timer-total>${formatDuration(t.totalMs)}</div>
        </div>
        <button type="button" class="btn btn-ghost btn-icon" data-close-timer aria-label="Close timer">${icon('x', 15)}</button>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px;">
        <div class="panel" style="padding:8px 10px;">
          <span class="eyebrow">Active Processing</span>
          <strong class="mono tabular" data-timer-active>${formatDuration(t.activeProcessingMs)}</strong>
        </div>
        <div class="panel" style="padding:8px 10px;">
          <span class="eyebrow">Approval Wait</span>
          <strong class="mono tabular" data-timer-approval>${formatDuration(t.approvalWaitMs)}</strong>
        </div>
        <div class="panel" style="padding:8px 10px;">
          <span class="eyebrow">Browser Exec</span>
          <strong class="mono tabular" data-timer-exec>${formatDuration(t.executionMs)}</strong>
        </div>
        <div class="panel" style="padding:8px 10px;">
          <span class="eyebrow">Repair / Report</span>
          <strong class="mono tabular">${formatDuration(t.repairMs)} / ${formatDuration(t.reportGenMs)}</strong>
        </div>
      </div>
      <div class="eyebrow" style="margin-bottom:6px;">Per-Agent Breakdown</div>
      <div style="display:flex;flex-direction:column;gap:4px;font-size:var(--text-xs);">
        ${Object.values(state.agents).map((a) => `
          <div style="display:flex;justify-content:space-between;padding:3px 0;border-bottom:1px solid var(--border-hairline);">
            <span>${escapeHtml(a.code)} · ${escapeHtml(a.name)}</span>
            <span class="mono tabular">${formatDuration(t.perAgentMs[a.id] ?? a.durationMs)}</span>
          </div>
        `).join('')}
      </div>
      <div class="muted" style="font-size:10.5px;margin-top:10px;">
        ${t.reconciledAt ? `Reconciled with backend at ${formatTimestamp(t.reconciledAt)}` : 'Local 1 Hz timer (reconciles automatically with backend timestamps in Live mode).'}
      </div>
    </div>
  `;

  root.querySelector('[data-close-timer]')?.addEventListener('click', () => store.updateUi({ timerPopoverOpen: false }));
}
