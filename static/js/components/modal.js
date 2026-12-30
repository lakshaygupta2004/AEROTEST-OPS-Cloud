/**
 * AEROTEST OPS — Accessible Confirmation & Form Modal Manager
 */

import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';

let closeCurrentModal;

export function openModal({ title, bodyHtml, confirmLabel = 'Confirm', cancelLabel = 'Cancel', variant = 'primary', onConfirm, showCancel = true }) {
  const root = document.getElementById('modal-root');
  if (!root) return;

  closeCurrentModal?.();
  const opener = document.activeElement;
  const listeners = new AbortController();
  const options = { signal: listeners.signal };
  root.hidden = false;
  root.innerHTML = `
    <div class="modal-card" role="dialog" aria-modal="true" aria-label="${escapeHtml(title)}">
      <div class="modal-header">
        <h3 style="font-size:var(--text-md);">${escapeHtml(title)}</h3>
        <button type="button" class="btn btn-ghost btn-icon" data-modal-close aria-label="Close modal">${icon('x', 16)}</button>
      </div>
      <div class="modal-body">${bodyHtml}</div>
      <div class="modal-footer">
        ${showCancel ? `<button type="button" class="btn" data-modal-close>${escapeHtml(cancelLabel)}</button>` : ''}
        <button type="button" class="btn btn-${variant}" data-modal-confirm>${escapeHtml(confirmLabel)}</button>
      </div>
    </div>
  `;

  const tabStops = () => Array.from(root.querySelectorAll(
    'button, input, select, textarea, a[href], [tabindex], [contenteditable="true"]',
  )).filter((el) => el.tabIndex >= 0 && !el.matches(':disabled') && !el.closest('[inert]') &&
    el.getClientRects().length && getComputedStyle(el).visibility === 'visible');

  const close = () => {
    if (listeners.signal.aborted) return;
    listeners.abort();
    closeCurrentModal = undefined;
    root.hidden = true;
    root.innerHTML = '';
    if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
  };
  closeCurrentModal = close;

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === 'Tab') {
      const stops = tabStops();
      const first = stops[0];
      const last = stops[stops.length - 1];
      const edge = e.shiftKey ? first : last;
      if (document.activeElement === edge || !root.contains(document.activeElement)) {
        e.preventDefault();
        (e.shiftKey ? last : first)?.focus();
      }
    }
  }, options);
  document.addEventListener('focusin', (e) => {
    if (!root.contains(e.target)) tabStops()[0]?.focus();
  }, options);
  root.addEventListener('click', (e) => {
    if (e.target === root) close();
  }, options);
  tabStops()[0]?.focus();
  root.querySelectorAll('[data-modal-close]').forEach((b) => b.addEventListener('click', close));
  const confirmBtn = root.querySelector('[data-modal-confirm]');
  if (confirmBtn) {
    confirmBtn.addEventListener('click', async () => {
      if (onConfirm) {
        const res = await onConfirm(root);
        if (res === false) return; // keep modal open on validation failure
      }
      close();
    });
  }
}
