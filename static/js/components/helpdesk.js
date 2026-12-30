/**
 * AEROTEST OPS — Floating OpenAI Helpdesk Conversational Assistant
 * Context-aware, sanitized Markdown rendering, copyable code blocks, streaming replies.
 */

import { store } from '../core/store.js';
import { escapeHtml, renderSafeMarkdown } from '../core/sanitize.js';
import { copyToClipboard } from '../core/utils.js';
import { icon } from '../core/icons.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { showToast } from './toast.js';

const QUICK_PROMPTS = [
  'Why did TC-006 fail?',
  'Why is negative test TC-004 marked PASSED?',
  'How do approval gates invalidate on edits?',
];

export function renderHelpdeskWindow(state) {
  const hd = state.helpdesk;
  const expanded = state.ui.helpdeskExpanded;

  return `
    <div class="dock-window ${expanded ? 'is-expanded' : ''}" role="dialog" aria-label="OpenAI Helpdesk Assistant">
      <div class="modal-header" style="padding:12px 16px;">
        <div style="display:flex;align-items:center;gap:8px;">
          ${icon('sparkles', 16)}
          <div>
            <strong style="font-size:var(--text-sm);">OpenAI Helpdesk</strong>
            <div class="eyebrow">Context: ${escapeHtml(state.currentRun.id)} · ${state.serviceMode === 'demo' ? 'DEMO' : 'LIVE'}</div>
          </div>
        </div>
        <div style="display:flex;gap:4px;">
          <button type="button" class="btn btn-ghost btn-icon" data-hd-expand aria-label="Toggle expanded view" title="Expand / Collapse">${icon('maximize', 14)}</button>
          <button type="button" class="btn btn-ghost btn-icon" data-hd-clear aria-label="Clear conversation" title="Clear history">${icon('trash', 14)}</button>
          <button type="button" class="btn btn-ghost btn-icon" data-close-dock aria-label="Close Helpdesk">${icon('x', 15)}</button>
        </div>
      </div>

      <div class="chat-messages" id="helpdesk-messages">
        ${hd.messages.map((m) => `
          <div class="chat-bubble role-${m.role}">
            <div style="font-size:10px;color:var(--text-muted);margin-bottom:4px;font-family:var(--font-mono);">
              ${m.role === 'user' ? 'YOU' : 'AEROTEST HELPDESK'}
            </div>
            <div class="chat-md">${m.role === 'assistant' ? renderSafeMarkdown(m.content || 'Thinking...') : escapeHtml(m.content)}</div>
          </div>
        `).join('')}
      </div>

      <div style="padding:8px 12px;border-top:1px solid var(--border-hairline);display:flex;gap:6px;flex-wrap:wrap;background:var(--bg-subtle);">
        ${QUICK_PROMPTS.map((q) => `
          <button type="button" class="pill" style="cursor:pointer;" data-hd-quick="${escapeHtml(q)}">${escapeHtml(q)}</button>
        `).join('')}
      </div>

      <form id="helpdesk-form" style="display:flex;gap:8px;padding:10px 12px;border-top:1px solid var(--border-hairline);background:var(--bg-surface);">
        <input id="helpdesk-input" class="input" type="text" placeholder="Ask about this run, failures, approvals, or test design..." ${hd.loading ? 'disabled' : ''} autocomplete="off"/>
        <button type="submit" class="btn btn-primary" ${hd.loading ? 'disabled' : ''}>${icon('send', 14)} Send</button>
      </form>
    </div>
  `;
}

export function bindHelpdeskEvents(root) {
  const msgContainer = root.querySelector('#helpdesk-messages');
  if (msgContainer) msgContainer.scrollTop = msgContainer.scrollHeight;

  root.querySelector('[data-hd-expand]')?.addEventListener('click', () => {
    store.updateUi({ helpdeskExpanded: !store.getState().ui.helpdeskExpanded });
  });

  root.querySelector('[data-hd-clear]')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      helpdesk: {
        loading: false,
        messages: [{ id: 'msg-reset', role: 'assistant', at: new Date().toISOString(), content: 'Conversation cleared. Ask me anything about your active run or workflow.' }],
      },
    }));
  });

  root.querySelectorAll('[data-hd-quick]').forEach((btn) => {
    btn.addEventListener('click', () => {
      apiAdapter.askHelpdesk(btn.dataset.hdQuick);
    });
  });

  root.querySelectorAll('[data-copy-code]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const idx = btn.dataset.copyCode;
      const codeEl = btn.closest('.md-code-wrap')?.querySelector(`[data-code-block="${idx}"]`);
      if (codeEl) {
        await copyToClipboard(codeEl.textContent || '');
        showToast('Code snippet copied to clipboard.', 'teal');
      }
    });
  });

  const form = root.querySelector('#helpdesk-form');
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const input = root.querySelector('#helpdesk-input');
    const text = (input?.value || '').trim();
    if (!text) return;
    input.value = '';
    const res = await apiAdapter.askHelpdesk(text);
    if (res && res.ok === false) {
      showToast(res.error || 'Live Helpdesk endpoint not yet implemented.', 'amber');
    }
  });
}
