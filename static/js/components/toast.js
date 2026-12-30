/**
 * AEROTEST OPS — Toast Notification Presenter (Capped, Non-Blocking, Auto-Clearing)
 */

import { escapeHtml } from '../core/sanitize.js';

export function clearAllToasts() {
  const root = document.getElementById('toast-root');
  if (root) root.innerHTML = '';
}

export function showToast(message, variant = 'teal', durationMs = 2800) {
  const root = document.getElementById('toast-root');
  if (!root) return;

  // Keep at most 2 simultaneous toasts so they never pile up over controls
  while (root.children.length >= 2) {
    root.firstElementChild?.remove();
  }

  const el = document.createElement('div');
  el.className = `toast toast-${variant}`;
  el.innerHTML = `
    <span>${escapeHtml(message)}</span>
    <button type="button" class="btn btn-ghost btn-sm" aria-label="Dismiss notification">Dismiss</button>
  `;

  const close = () => {
    el.style.opacity = '0';
    el.style.transform = 'translateY(-4px)';
    setTimeout(() => el.remove(), 160);
  };

  el.querySelector('button').addEventListener('click', close);
  root.appendChild(el);
  if (durationMs > 0) setTimeout(close, durationMs);
}
