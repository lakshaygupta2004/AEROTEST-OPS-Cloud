/**
 * AEROTEST OPS — Global Context-Aware AEROTEST AI Copilot (V3)
 * Separate from the 6-agent pipeline; never bypasses human approvals.
 * Supports: Floating, Docked Right Sidebar (resizable), Fullscreen; Project / Run / General modes;
 * Multi-conversation history (create, search, rename, delete, export); Context chips; File attachments;
 * Streaming with Stop/Regenerate/Edit-and-Resend/Copy; Markdown tables & code; Actionable contextual buttons.
 */

import { store } from '../core/store.js';
import { escapeHtml, redactSecrets, renderSafeMarkdown } from '../core/sanitize.js';
import { uid, copyToClipboard, downloadTextFile } from '../core/utils.js';
import { icon } from '../core/icons.js';
import { navigateTo } from '../core/router.js';
import { openModal } from './modal.js';
import { showToast } from './toast.js';

const CONTEXT_CHIPS = [
  { id: 'workspace', label: 'Workspace' },
  { id: 'run', label: 'Active Run' },
  { id: 'test_case', label: 'Selected TC' },
  { id: 'code', label: 'Active Code' },
  { id: 'browser', label: 'Browser State' },
  { id: 'terminal', label: 'Terminal Logs' },
  { id: 'repairs', label: 'AI Repair' },
  { id: 'approvals', label: 'Approvals' },
];

const SUGGESTED_BY_MODE = {
  project: [
    'How do the 6 agents and 2 approval gates collaborate?',
    'Explain how Browser & Terminal streaming integrates with Codex.',
  ],
  run: [
    'Explain why TC-006 failed & summarize REP-001',
    'Why are negative tests TC-004 and TC-005 marked PASSED?',
    'Summarize current execution & token spend',
  ],
  general: [
    'Best practices for resilient Playwright data-testid locators?',
    'Boundary Value Analysis vs Equivalence Partitioning?',
  ],
};

let streamAbortFlag = false;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function buildCopilotReply(userPrompt, mode, state) {
  const q = userPrompt.toLowerCase();
  const run = state.currentRun;
  const activeTc = state.ui.agent04SelectedTestId || 'TC-006';

  if (q.includes('tc-006') || q.includes('fail') || q.includes('locator') || q.includes('503') || q.includes('terminal') || q.includes('browser')) {
    return {
      content:
        `**Observed Evidence vs AI Interpretation (${run.id} · DEMO)**\n\n` +
        `- **Observed Browser/Terminal Evidence:** \`TC-006\` timed out after \`8000ms\` waiting for \`#checkout-submit-primary\` (exit code \`1\`), and \`POST /api/orders\` returned HTTP \`503\` (1,940ms).\n` +
        `- **AI Interpretation:** DOM inspection shows the CTA was refactored to \`[data-testid="place-order-cta"]\`. Proposal \`REP-001\` patches the selector in \`pages/checkout_page.py\` without weakening any assertion.\n\n` +
        `| Finding | Classification | Recommended Action |\n|---|---|---|\n| \`REP-001\` | Locator Drift (96% conf) | Accept patch & re-approve Gate 2 |\n| \`DEF-001\` | Product Defect (S1 / P0) | Confirm Jira submission in BugHunter |\n\n` +
        `\`\`\`python\n# Proposed assertion-safe locator fix (REP-001)\nself.submit_btn = page.locator('[data-testid="place-order-cta"]')\n\`\`\``,
      actions: [
        { label: 'Inspect REP-001 Repair', type: 'open_repair' },
        { label: 'Open Gate 2 Approval', type: 'navigate', target: 'approvals' },
        { label: 'Inspect DEF-001 in BugHunter', type: 'navigate', target: 'agent06' },
        { label: 'Prepare Failed-Test Rerun', type: 'prep_failed_rerun' },
      ],
    };
  }

  if (q.includes('negative') || q.includes('tc-004') || q.includes('tc-005')) {
    return {
      content:
        `**Why Negative Tests \`TC-004\` & \`TC-005\` Passed**\n\n` +
        `A negative test verifies that the application **rejects invalid input safely**:\n` +
        `- \`TC-004\` submitted expired promo \`WINTER2024\` → observed HTTP \`422\` + *"Promo code has expired"* while total stayed \`$200.00\`.\n` +
        `- \`TC-005\` submitted 2-digit CVV \`12\` → observed inline validation error and \`0\` calls to \`POST /api/payments/charge\`.\n\n` +
        `Because observed rejection matched expected behavior, both cases are marked **PASSED**.`,
      actions: [
        { label: 'View Test Cases (Agent 02)', type: 'navigate', target: 'agent02' },
        { label: 'Open Execution Studio', type: 'navigate', target: 'agent04' },
      ],
    };
  }

  if (q.includes('6 agent') || q.includes('architect') || q.includes('codex') || q.includes('gate') || mode === 'project') {
    return {
      content:
        `**AEROTEST OPS Architecture & Governance (${mode.toUpperCase()} Mode)**\n\n` +
        `1. **Pipeline:** \`Agent 01 Story\` → \`Agent 02 Test Design\` → **Gate 1 Approval** → \`Agent 03 Automation\` → **Gate 2 Approval** → \`Agent 04 Execution Studio\` → \`Agent 05 Reporting\` → \`Agent 06 BugHunter\`.\n` +
        `2. **Approval Invalidation:** Editing approved docs/code or accepting an AI Repair patch bumps the revision and marks prior approval \`OUTDATED\`.\n` +
        `3. **Execution Studio Transports:** Modular WebSocket adapters (\`browserTransport.js\` & \`terminalTransport.js\`) are ready for Codex Playwright CDP screencasting and authorized local runner shells.`,
      actions: [
        { label: 'Open Orchestrator Graph', type: 'navigate', target: 'overview' },
        { label: 'Open Approval Center', type: 'navigate', target: 'approvals' },
        { label: 'Environment Doctor', type: 'navigate', target: 'doctor' },
      ],
    };
  }

  return {
    content:
      `**AEROTEST AI Copilot (${mode.toUpperCase()} · ${state.serviceMode.toUpperCase()})**\n\n` +
      `Context attached: \`${state.copilot.selectedContextChips.join(', ')}\` · Active Route: \`${state.ui.route}\` · Selected Test: \`${activeTc}\`.\n\n` +
      `- **Current Run:** \`${run.id}\` (${state.documents.testCases.length} TCs, Doc Rev \`${state.documents.revision}\`, Code Rev \`${state.automation.revision}\`).\n` +
      `- **Token Telemetry:** \`${state.tokens.totalTokens.toLocaleString()}\` total tokens across 6 agents + Copilot.\n` +
      `- **Governance Note:** I can navigate you to any artifact or prepare a filter preset, while execution, approvals, and Jira submissions always remain under explicit human authorization.`,
    actions: [
      { label: 'Open Token Analyzer', type: 'navigate', target: 'tokens' },
      { label: 'Open Traceability Explorer', type: 'navigate', target: 'traceability' },
      { label: 'Open Automation IDE', type: 'navigate', target: 'agent03' },
    ],
  };
}

export async function sendCopilotMessage(rawPrompt, { modeOverride = null } = {}) {
  const safePrompt = redactSecrets((rawPrompt || '').trim());
  if (!safePrompt) return;

  const st = store.getState();
  const mode = modeOverride || st.copilot.mode;
  const convId = st.copilot.activeConversationId;
  const attachSummary = st.copilot.attachments.length
    ? `\n\n[Attached sanitized file(s): ${st.copilot.attachments.map((a) => a.name).join(', ')}]`
    : '';

  const userMsg = { id: uid('msg'), role: 'user', at: new Date().toISOString(), content: safePrompt + attachSummary };
  const assistantId = uid('msg');
  streamAbortFlag = false;

  store.setState((s) => ({
    ...s,
    copilot: {
      ...s.copilot,
      mode,
      loading: true,
      error: null,
      attachments: [],
      conversations: s.copilot.conversations.map((c) =>
        c.id === convId
          ? {
              ...c,
              updatedAt: new Date().toISOString(),
              messages: [...c.messages, userMsg, { id: assistantId, role: 'assistant', at: new Date().toISOString(), model: s.serviceMode === 'demo' ? 'gpt-4.1 (DEMO)' : 'Live Backend', content: '', actions: [] }],
            }
          : c
      ),
    },
  }));

  // Live API mode calls /api/helpdesk/chat honestly
  if (st.serviceMode === 'live') {
    try {
      const res = await fetch('/api/helpdesk/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_id: st.currentRun.id, mode, context_chips: st.copilot.selectedContextChips, message: safePrompt }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        store.setState((s) => ({
          ...s,
          copilot: {
            ...s.copilot,
            loading: false,
            error: data.message || `Live Copilot endpoint returned HTTP ${res.status}. Switch to Demo Mode or integrate Codex backend.`,
            conversations: s.copilot.conversations.map((c) =>
              c.id === convId
                ? { ...c, messages: c.messages.map((m) => (m.id === assistantId ? { ...m, content: `**Live Endpoint Unavailable (HTTP ${res.status}):** ${data.message || 'Not yet implemented by Codex backend.'}` } : m)) }
                : c
            ),
          },
        }));
        return;
      }
    } catch (err) {
      store.setState((s) => ({ ...s, copilot: { ...s.copilot, loading: false, error: err.message } }));
      return;
    }
  }

  // Demo streaming synthesis (chunked smoothly, always finalizing full formatted reply cleanly)
  const reply = buildCopilotReply(safePrompt, mode, store.getState());
  const words = reply.content.split(' ');
  let acc = '';
  for (let i = 0; i < words.length; i += 6) {
    if (streamAbortFlag) break;
    acc += (i > 0 ? ' ' : '') + words.slice(i, i + 6).join(' ');
    store.setState((s) => ({
      ...s,
      copilot: {
        ...s.copilot,
        conversations: s.copilot.conversations.map((c) =>
          c.id === convId
            ? { ...c, messages: c.messages.map((m) => (m.id === assistantId ? { ...m, content: acc } : m)) }
            : c
        ),
      },
    }));
    await sleep(20);
  }

  const finalContent = streamAbortFlag ? acc + '\n\n*(Generation stopped by user)*' : reply.content;
  const deltaTok = 290;
  store.setState((s) => ({
    ...s,
    copilot: {
      ...s.copilot,
      loading: false,
      conversations: s.copilot.conversations.map((c) =>
        c.id === convId
          ? {
              ...c,
              tokensUsed: (c.tokensUsed || 0) + deltaTok,
              messages: c.messages.map((m) =>
                m.id === assistantId ? { ...m, content: finalContent, actions: reply.actions } : m
              ),
            }
          : c
      ),
    },
    tokens: {
      ...s.tokens,
      inputTokens: s.tokens.inputTokens + 140,
      outputTokens: s.tokens.outputTokens + 150,
      totalTokens: s.tokens.totalTokens + deltaTok,
      estimatedCostUsd: +(s.tokens.estimatedCostUsd + 0.0024).toFixed(4),
      byCategory: { ...s.tokens.byCategory, helpdeskTokens: s.tokens.byCategory.helpdeskTokens + deltaTok },
    },
  }));
}

export function askCopilotContextual(promptText, mode = 'run') {
  const ui = store.getState().ui;
  store.updateUi({
    activeDock: 'copilot',
    copilotDisplayMode: ui.route === 'agent04' ? 'docked' : ui.copilotDisplayMode,
  });
  sendCopilotMessage(promptText, { modeOverride: mode });
}

export function renderCopilotPanel(state, { variant = 'floating' } = {}) {
  const cp = state.copilot;
  const ui = state.ui;
  const activeConv = cp.conversations.find((c) => c.id === cp.activeConversationId) || cp.conversations[0];
  const filteredConvs = cp.conversations.filter((c) => !cp.searchQuery || c.title.toLowerCase().includes(cp.searchQuery.toLowerCase()));
  const suggestions = SUGGESTED_BY_MODE[cp.mode] || SUGGESTED_BY_MODE.run;

  const wrapperClass = variant === 'fullscreen'
    ? 'copilot-shell copilot-fullscreen'
    : variant === 'docked'
      ? 'copilot-shell'
      : 'dock-window';

  return `
    <div class="${wrapperClass}" role="dialog" aria-label="AEROTEST AI Copilot" style="${variant === 'floating' ? `width:min(${ui.copilotWidthPx}px, calc(100vw - 32px));` : ''}">
      <!-- Header -->
      <div class="modal-header" style="padding:10px 12px;background:var(--bg-subtle);gap:8px;">
        <div style="display:flex;align-items:center;gap:8px;min-width:0;">
          ${icon('sparkles', 16)}
          <div style="min-width:0;">
            <div style="display:flex;align-items:center;gap:6px;">
              <strong style="font-size:13px;">AEROTEST AI Copilot</strong>
              <span class="pill mono" style="font-size:9px;padding:0 5px;">${state.serviceMode === 'demo' ? 'gpt-4.1 · DEMO' : 'LIVE API'}</span>
            </div>
            <div class="truncate muted" style="font-size:10px;">${escapeHtml(activeConv?.title || 'Conversation')} · ${activeConv?.tokensUsed || 0} tok</div>
          </div>
        </div>
        <div style="display:flex;align-items:center;gap:3px;flex-shrink:0;">
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="cp-toggle-history" title="Conversation history">${icon('history', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="cp-new-conv" title="New conversation">${icon('plus', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="cp-dock-toggle" title="${ui.copilotDisplayMode === 'docked' ? 'Switch to Floating' : 'Dock as Right Sidebar'}">${icon('panelRight', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="cp-fs-toggle" title="Toggle Fullscreen Copilot">${icon(ui.copilotDisplayMode === 'fullscreen' ? 'minimize' : 'maximize', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="cp-close" aria-label="Minimize Copilot">${icon('x', 14)}</button>
        </div>
      </div>

      <!-- Mode Switcher (Project / Run / General) -->
      <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:6px 10px;border-bottom:1px solid var(--border-hairline);background:var(--bg-canvas);flex-wrap:wrap;">
        <div class="tabs" style="padding:2px;">
          <button type="button" class="tab-btn ${cp.mode === 'project' ? 'is-active' : ''}" data-cp-mode="project" style="padding:2px 8px;font-size:10.5px;">Project</button>
          <button type="button" class="tab-btn ${cp.mode === 'run' ? 'is-active' : ''}" data-cp-mode="run" style="padding:2px 8px;font-size:10.5px;">Run</button>
          <button type="button" class="tab-btn ${cp.mode === 'general' ? 'is-active' : ''}" data-cp-mode="general" style="padding:2px 8px;font-size:10.5px;">General</button>
        </div>
        <div style="display:flex;align-items:center;gap:4px;">
          <button type="button" class="btn btn-ghost btn-sm" style="height:22px;padding:0 6px;font-size:10px;" id="cp-export-md" title="Export conversation to Markdown">${icon('download', 11)} Export</button>
        </div>
      </div>

      <!-- Collapsible Conversation History Drawer -->
      ${ui.copilotShowHistory ? `
        <div style="padding:8px 10px;border-bottom:1px solid var(--border-subtle);background:var(--bg-elevated);max-height:175px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;">
          <input id="cp-conv-search" class="input" type="search" value="${escapeHtml(cp.searchQuery || '')}" placeholder="Search conversations..." style="height:26px;font-size:11px;" />
          ${filteredConvs.map((c) => `
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;padding:4px 7px;border-radius:6px;background:${c.id === activeConv?.id ? 'var(--accent-teal-soft)' : 'var(--bg-surface)'};font-size:11px;">
              <button type="button" class="truncate" style="flex:1;text-align:left;font-weight:${c.id === activeConv?.id ? 600 : 500};" data-cp-pick-conv="${c.id}">${escapeHtml(c.title)}</button>
              <span class="mono muted" style="font-size:9.5px;">${c.tokensUsed || 0}t</span>
              <button type="button" class="btn btn-ghost" style="width:20px;height:20px;" data-cp-rename-conv="${c.id}" title="Rename">${icon('edit', 11)}</button>
              ${cp.conversations.length > 1 ? `<button type="button" class="btn btn-ghost" style="width:20px;height:20px;" data-cp-del-conv="${c.id}" title="Delete">${icon('trash', 11)}</button>` : ''}
            </div>
          `).join('')}
        </div>
      ` : ''}

      <!-- User-Controlled Context Chips -->
      <div style="display:flex;align-items:center;gap:4px;padding:6px 10px;border-bottom:1px solid var(--border-hairline);overflow-x:auto;scrollbar-width:none;">
        <span class="muted" style="font-size:10px;white-space:nowrap;">Context:</span>
        ${CONTEXT_CHIPS.map((ch) => {
          const isOn = cp.selectedContextChips.includes(ch.id);
          return `<button type="button" class="copilot-chip ${isOn ? 'is-on' : ''}" data-cp-chip="${ch.id}" aria-pressed="${isOn}">${escapeHtml(ch.label)}</button>`;
        }).join('')}
      </div>

      <!-- Messages Stream -->
      <div class="chat-messages" id="copilot-messages">
        ${(activeConv?.messages || []).map((m, idx) => `
          <div class="chat-bubble role-${m.role}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:9.5px;color:var(--text-muted);margin-bottom:4px;font-family:var(--font-mono);">
              <span>${m.role === 'user' ? 'YOU' : `COPILOT · ${escapeHtml(m.model || 'DEMO')}`}</span>
              <div style="display:flex;gap:4px;">
                <button type="button" class="btn btn-ghost" style="height:18px;padding:0 4px;font-size:9.5px;" data-cp-copy-msg="${m.id}" title="Copy message">Copy</button>
                ${m.role === 'user' ? `<button type="button" class="btn btn-ghost" style="height:18px;padding:0 4px;font-size:9.5px;" data-cp-edit-msg="${m.id}">Edit</button>` : ''}
                ${m.role === 'assistant' && idx === activeConv.messages.length - 1 ? `<button type="button" class="btn btn-ghost" style="height:18px;padding:0 4px;font-size:9.5px;" id="cp-regen-last">Regenerate</button>` : ''}
              </div>
            </div>
            <div class="chat-md">${m.role === 'assistant' ? renderSafeMarkdown(m.content || 'Synthesizing...') : escapeHtml(m.content)}</div>
            ${m.actions && m.actions.length ? `
              <div class="copilot-action-bar">
                ${m.actions.map((act, aIdx) => `
                  <button type="button" class="btn btn-sm" style="height:24px;font-size:10.5px;" data-cp-act-msg="${m.id}" data-cp-act-idx="${aIdx}">
                    ${icon('external', 11)} ${escapeHtml(act.label)}
                  </button>
                `).join('')}
              </div>
            ` : ''}
          </div>
        `).join('')}
      </div>

      <!-- Suggested Prompts -->
      <div style="padding:6px 10px;border-top:1px solid var(--border-hairline);display:flex;gap:5px;flex-wrap:wrap;background:var(--bg-subtle);">
        ${suggestions.map((q) => `<button type="button" class="pill" style="cursor:pointer;font-size:10px;" data-cp-quick="${escapeHtml(q)}">${escapeHtml(q)}</button>`).join('')}
      </div>

      <!-- Attachments Preview -->
      ${cp.attachments.length ? `
        <div style="padding:5px 10px;background:var(--accent-indigo-soft);font-size:10.5px;display:flex;gap:6px;flex-wrap:wrap;align-items:center;">
          ${cp.attachments.map((a) => `<span class="pill pill-indigo">${escapeHtml(a.name)}</span>`).join('')}
          <button type="button" class="btn btn-ghost btn-sm" style="height:20px;font-size:10px;" id="cp-clear-attach">Clear</button>
        </div>
      ` : ''}

      <!-- Composer -->
      <form id="copilot-form" style="display:flex;gap:6px;padding:8px 10px;border-top:1px solid var(--border-hairline);background:var(--bg-surface);align-items:center;">
        <input id="cp-file-input" type="file" accept=".txt,.log,.json,.py,.java,.csv,.md" hidden />
        <button type="button" class="btn btn-ghost btn-icon" style="width:30px;height:30px;" id="cp-attach-btn" title="Attach sanitized log/code file">${icon('paperclip', 14)}</button>
        <input id="copilot-input" class="input" type="text" placeholder="Ask about agents, errors, locators, approvals, or testing..." ${cp.loading ? 'disabled' : ''} autocomplete="off" style="height:32px;font-size:12px;" />
        ${cp.loading
          ? `<button type="button" class="btn btn-sm btn-danger" id="cp-stop-btn" style="height:32px;">Stop</button>`
          : `<button type="submit" class="btn btn-sm btn-primary" style="height:32px;">${icon('send', 13)}</button>`}
      </form>
    </div>
  `;
}

export function bindCopilotEvents(root) {
  const msgEl = root.querySelector('#copilot-messages');
  if (msgEl) msgEl.scrollTop = msgEl.scrollHeight;

  root.querySelector('#cp-close')?.addEventListener('click', () => store.updateUi({ activeDock: null }));
  root.querySelector('#cp-toggle-history')?.addEventListener('click', () => store.updateUi({ copilotShowHistory: !store.getState().ui.copilotShowHistory }));

  root.querySelector('#cp-dock-toggle')?.addEventListener('click', () => {
    const cur = store.getState().ui.copilotDisplayMode;
    store.updateUi({ copilotDisplayMode: cur === 'docked' ? 'floating' : 'docked' });
  });

  root.querySelector('#cp-fs-toggle')?.addEventListener('click', () => {
    const cur = store.getState().ui.copilotDisplayMode;
    store.updateUi({ copilotDisplayMode: cur === 'fullscreen' ? 'docked' : 'fullscreen' });
  });

  root.querySelectorAll('[data-cp-mode]').forEach((b) => {
    b.addEventListener('click', () => store.setState((s) => ({ ...s, copilot: { ...s.copilot, mode: b.dataset.cpMode } })));
  });

  root.querySelectorAll('[data-cp-chip]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.cpChip;
      store.setState((s) => {
        const set = new Set(s.copilot.selectedContextChips);
        if (set.has(id)) set.delete(id); else set.add(id);
        return { ...s, copilot: { ...s.copilot, selectedContextChips: [...set] } };
      });
    });
  });

  root.querySelector('#cp-new-conv')?.addEventListener('click', () => {
    const id = uid('conv');
    store.setState((s) => ({
      ...s,
      copilot: {
        ...s.copilot,
        activeConversationId: id,
        conversations: [
          {
            id,
            title: `Session #${s.copilot.conversations.length + 1}`,
            mode: s.copilot.mode,
            tokensUsed: 0,
            updatedAt: new Date().toISOString(),
            messages: [{ id: uid('msg'), role: 'assistant', at: new Date().toISOString(), model: 'gpt-4.1 (DEMO)', content: 'New conversation ready. Select context chips above or ask a question.', actions: [] }],
          },
          ...s.copilot.conversations,
        ],
      },
    }));
  });

  root.querySelector('#cp-conv-search')?.addEventListener('input', (e) => {
    store.setState((s) => ({ ...s, copilot: { ...s.copilot, searchQuery: e.target.value } }));
  });

  root.querySelectorAll('[data-cp-pick-conv]').forEach((b) => {
    b.addEventListener('click', () => store.setState((s) => ({ ...s, copilot: { ...s.copilot, activeConversationId: b.dataset.cpPickConv } })));
  });

  root.querySelectorAll('[data-cp-rename-conv]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.cpRenameConv;
      const cur = store.getState().copilot.conversations.find((c) => c.id === id);
      openModal({
        title: 'Rename Conversation',
        confirmLabel: 'Save Title',
        bodyHtml: `<div class="field"><label class="field-label">Conversation Title</label><input id="cp-rename-inp" class="input" value="${escapeHtml(cur?.title || '')}"/></div>`,
        onConfirm: (m) => {
          const title = m.querySelector('#cp-rename-inp')?.value.trim();
          if (!title) return false;
          store.setState((s) => ({
            ...s,
            copilot: { ...s.copilot, conversations: s.copilot.conversations.map((c) => (c.id === id ? { ...c, title } : c)) },
          }));
        },
      });
    });
  });

  root.querySelectorAll('[data-cp-del-conv]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.cpDelConv;
      store.setState((s) => {
        const list = s.copilot.conversations.filter((c) => c.id !== id);
        if (!list.length) return s;
        return { ...s, copilot: { ...s.copilot, conversations: list, activeConversationId: s.copilot.activeConversationId === id ? list[0].id : s.copilot.activeConversationId } };
      });
    });
  });

  root.querySelector('#cp-export-md')?.addEventListener('click', () => {
    const cp = store.getState().copilot;
    const conv = cp.conversations.find((c) => c.id === cp.activeConversationId);
    if (!conv) return;
    const md = `# ${conv.title}\n\n` + conv.messages.map((m) => `### ${m.role.toUpperCase()}\n${m.content}\n`).join('\n');
    downloadTextFile(`aerotest_copilot_${conv.id}.md`, md, 'text/markdown;charset=utf-8');
    showToast('Exported Copilot conversation as Markdown.', 'teal');
  });

  root.querySelectorAll('[data-cp-copy-msg]').forEach((b) => {
    b.addEventListener('click', async () => {
      const cp = store.getState().copilot;
      const conv = cp.conversations.find((c) => c.id === cp.activeConversationId);
      const msg = conv?.messages.find((m) => m.id === b.dataset.cpCopyMsg);
      if (msg) { await copyToClipboard(msg.content); showToast('Message copied.', 'teal'); }
    });
  });

  root.querySelectorAll('[data-copy-code]').forEach((b) => {
    b.addEventListener('click', async () => {
      const codeEl = b.closest('.md-code-wrap')?.querySelector(`[data-code-block="${b.dataset.copyCode}"]`);
      if (codeEl) { await copyToClipboard(codeEl.textContent || ''); showToast('Code snippet copied.', 'teal'); }
    });
  });

  root.querySelectorAll('[data-cp-edit-msg]').forEach((b) => {
    b.addEventListener('click', () => {
      const cp = store.getState().copilot;
      const conv = cp.conversations.find((c) => c.id === cp.activeConversationId);
      const msg = conv?.messages.find((m) => m.id === b.dataset.cpEditMsg);
      const inp = root.querySelector('#copilot-input');
      if (msg && inp) { inp.value = msg.content; inp.focus(); }
    });
  });

  root.querySelector('#cp-regen-last')?.addEventListener('click', () => {
    const cp = store.getState().copilot;
    const conv = cp.conversations.find((c) => c.id === cp.activeConversationId);
    const lastUser = [...(conv?.messages || [])].reverse().find((m) => m.role === 'user');
    if (lastUser) sendCopilotMessage(lastUser.content);
  });

  root.querySelector('#cp-stop-btn')?.addEventListener('click', () => { streamAbortFlag = true; });

  root.querySelectorAll('[data-cp-quick]').forEach((b) => {
    b.addEventListener('click', () => sendCopilotMessage(b.dataset.cpQuick));
  });

  // Contextual Navigation Actions (Never bypasses approvals or auto-executes commands!)
  root.querySelectorAll('[data-cp-act-msg]').forEach((b) => {
    b.addEventListener('click', () => {
      const cp = store.getState().copilot;
      const conv = cp.conversations.find((c) => c.id === cp.activeConversationId);
      const msg = conv?.messages.find((m) => m.id === b.dataset.cpActMsg);
      const act = msg?.actions?.[Number(b.dataset.cpActIdx)];
      if (!act) return;
      if (act.type === 'navigate') {
        navigateTo(act.target);
      } else if (act.type === 'open_repair') {
        store.updateUi({ activeDock: 'repair' });
      } else if (act.type === 'prep_failed_rerun') {
        const latest = store.getState().execution.attempts[0];
        const failedIds = latest ? latest.results.filter((r) => r.status === 'failed').map((r) => r.testId) : [];
        store.setState((s) => ({
          ...s,
          executionConfig: { ...s.executionConfig, selectedTestIds: failedIds, activePresetId: 'preset-failed' },
          ui: { ...s.ui, agent04ShowSettingsDrawer: true },
        }));
        navigateTo('agent04');
        showToast(`Prepared Failed-Test Rerun filter (${failedIds.length} test). Click Run Matched when authorized.`, 'amber', 4500);
      }
    });
  });

  // File Attachment
  const fileInp = root.querySelector('#cp-file-input');
  root.querySelector('#cp-attach-btn')?.addEventListener('click', () => fileInp?.click());
  fileInp?.addEventListener('change', async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = redactSecrets((await file.text()).slice(0, 1200));
    store.setState((s) => ({ ...s, copilot: { ...s.copilot, attachments: [...s.copilot.attachments, { name: file.name, preview: text }] } }));
    showToast(`Attached ${file.name} (sanitized).`, 'teal');
  });
  root.querySelector('#cp-clear-attach')?.addEventListener('click', () => {
    store.setState((s) => ({ ...s, copilot: { ...s.copilot, attachments: [] } }));
  });

  root.querySelector('#copilot-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const inp = root.querySelector('#copilot-input');
    const val = (inp?.value || '').trim();
    if (!val) return;
    inp.value = '';
    sendCopilotMessage(val);
  });
}
