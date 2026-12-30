/**
 * AEROTEST OPS — Integrated Browser Developer Tools (DOM, Locators, Network, Console)
 * Connects failed locator diagnostics directly to AI Repair & AEROTEST AI Copilot.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { copyToClipboard } from '../core/utils.js';
import { DEMO_DOM_TREE } from '../services/browserTransport.js';
import { askCopilotContextual } from './copilot.js';
import { showToast } from './toast.js';

export function renderBrowserDevTools(state) {
  const br = state.browser;
  const tab = br.devToolsTab || 'dom';
  const selNode = DEMO_DOM_TREE.find((n) => n.id === br.selectedDomNodeId) || DEMO_DOM_TREE[0];
  const latestAttempt = state.execution.attempts[state.ui.agent04SelectedAttemptIdx || 0];
  const repair = state.repairs.find((r) => r.id === 'REP-001');

  return `
    <aside class="devtools-pane" aria-label="Browser Developer Tools">
      <div style="display:flex;align-items:center;justify-content:space-between;padding:6px 8px;border-bottom:1px solid var(--border-hairline);background:var(--bg-subtle);">
        <div class="tabs" style="padding:2px;">
          <button type="button" class="tab-btn ${tab === 'dom' ? 'is-active' : ''}" data-dt-tab="dom" style="padding:2px 7px;font-size:10.5px;">DOM</button>
          <button type="button" class="tab-btn ${tab === 'locators' ? 'is-active' : ''}" data-dt-tab="locators" style="padding:2px 7px;font-size:10.5px;">Locators</button>
          <button type="button" class="tab-btn ${tab === 'network' ? 'is-active' : ''}" data-dt-tab="network" style="padding:2px 7px;font-size:10.5px;">Net</button>
          <button type="button" class="tab-btn ${tab === 'console' ? 'is-active' : ''}" data-dt-tab="console" style="padding:2px 7px;font-size:10.5px;">Console</button>
        </div>
        <button type="button" class="btn btn-ghost btn-icon" style="width:22px;height:22px;" id="dt-close" aria-label="Close DevTools">${icon('x', 12)}</button>
      </div>

      <div style="flex:1;overflow-y:auto;padding:8px 10px;display:flex;flex-direction:column;gap:8px;font-size:11.5px;">
        ${tab === 'dom' ? `
          <div class="eyebrow">DOM Tree (Click to Highlight on Browser Canvas)</div>
          <div style="display:flex;flex-direction:column;gap:2px;">
            ${DEMO_DOM_TREE.map((n) => `
              <button type="button" class="dom-tree-node ${n.id === selNode.id ? 'is-selected' : ''}" data-dt-node="${n.id}" style="padding-left:${8 + n.depth * 14}px;">
                <span class="truncate">&lt;${escapeHtml(n.tag)}&gt; ${escapeHtml(n.selector)}</span>
                <span class="pill ${n.stability === 'high' ? 'pill-emerald' : n.stability === 'repaired' ? 'pill-amber' : 'pill-indigo'}" style="font-size:9px;padding:0 5px;">${escapeHtml(n.stability)}</span>
              </button>
            `).join('')}
          </div>

          <div class="panel" style="padding:9px 10px;gap:6px;background:var(--bg-elevated);">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <span class="eyebrow">Selected Element Properties</span>
              <button type="button" class="btn btn-ghost btn-sm" style="height:20px;padding:0 6px;font-size:10px;" data-dt-copy="${escapeHtml(selNode.selector)}">Copy CSS</button>
            </div>
            <div><span class="muted">CSS:</span> <code class="mono" style="word-break:break-all;">${escapeHtml(selNode.selector)}</code></div>
            <div><span class="muted">XPath:</span> <code class="mono" style="word-break:break-all;">${escapeHtml(selNode.xpath)}</code></div>
            <div><span class="muted">ARIA Role:</span> <strong>${escapeHtml(selNode.role)}</strong></div>
            <div><span class="muted">Attributes:</span> <span class="mono secondary" style="word-break:break-word;">${escapeHtml(selNode.attrs)}</span></div>
          </div>
        ` : tab === 'locators' ? `
          <div class="eyebrow">Failed Locator Diagnostic &rarr; AI Repair</div>
          ${repair ? `
            <div class="callout callout-amber" style="padding:9px 10px;">
              <div style="display:flex;flex-direction:column;gap:5px;width:100%;">
                <strong>${escapeHtml(repair.testId)} · ${escapeHtml(repair.classification)}</strong>
                <div><span class="muted">Failed:</span> <code class="mono" style="color:var(--accent-rose);">#checkout-submit-primary</code></div>
                <div><span class="muted">Observed DOM:</span> <code class="mono" style="color:var(--accent-emerald);">[data-testid="place-order-cta"]</code></div>
                <div style="display:flex;gap:5px;flex-wrap:wrap;margin-top:4px;">
                  <button type="button" class="btn btn-sm btn-primary" id="dt-open-repair">Open AI Repair</button>
                  <button type="button" class="btn btn-sm" id="dt-ask-copilot-locator">Ask Copilot</button>
                </div>
              </div>
            </div>
          ` : '<span class="muted">No failed locators detected.</span>'}

          <div class="eyebrow">Manual vs Automated Event Feed</div>
          <div style="display:flex;flex-direction:column;gap:4px;">
            ${br.manualEvents.slice(0, 6).map((ev) => `
              <div style="padding:5px 7px;border-radius:5px;background:var(--bg-elevated);font-size:10.5px;">
                <span class="pill ${ev.kind === 'MANUAL' ? 'pill-amber' : 'pill-teal'}" style="font-size:9px;padding:0 5px;">${escapeHtml(ev.kind)}</span>
                <span class="mono muted" style="margin-left:4px;">${escapeHtml(ev.at)}</span>
                <div style="margin-top:2px;">${escapeHtml(ev.detail)}</div>
              </div>
            `).join('')}
          </div>
        ` : tab === 'network' ? `
          <div class="eyebrow">Network Requests (${latestAttempt?.network?.length || 0})</div>
          ${(latestAttempt?.network || []).map((n) => `
            <div style="padding:6px 8px;border-radius:6px;background:var(--bg-elevated);display:flex;flex-direction:column;gap:3px;">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong class="mono">${escapeHtml(n.method)} ${escapeHtml(n.url)}</strong>
                <span class="pill ${n.status < 300 ? 'pill-emerald' : n.status === 422 ? 'pill-indigo' : 'pill-rose'}">${n.status}</span>
              </div>
              <div class="muted">${escapeHtml(n.testId)} · ${n.ms}ms · ${escapeHtml(n.note || 'OK')}</div>
              ${n.status >= 500 ? `<button type="button" class="btn btn-sm" style="margin-top:3px;width:fit-content;" data-dt-explain-net="${escapeHtml(n.method + ' ' + n.url + ' -> ' + n.status)}">Explain 503 in Copilot</button>` : ''}
            </div>
          `).join('') || '<span class="muted">No network traffic yet.</span>'}
        ` : `
          <div class="eyebrow">Browser Console &amp; Exceptions</div>
          <div style="padding:7px 9px;border-radius:6px;background:var(--accent-rose-soft);border:1px solid var(--accent-rose-border);font-family:var(--font-mono);font-size:10.5px;">
            [Error] POST /api/orders failed with status 503 (Service Unavailable) during TC-006
          </div>
          <div style="padding:7px 9px;border-radius:6px;background:var(--bg-elevated);font-family:var(--font-mono);font-size:10.5px;">
            [Info] Cookie consent banner dismissed by PopupGuard
          </div>
          <button type="button" class="btn btn-sm btn-indigo" id="dt-ask-copilot-console">${icon('sparkles', 12)} Analyze Browser Error in Copilot</button>
        `}
      </div>
    </aside>
  `;
}

export function bindBrowserDevToolsEvents(root) {
  root.querySelectorAll('[data-dt-tab]').forEach((b) => {
    b.addEventListener('click', () => {
      store.setState((s) => ({ ...s, browser: { ...s.browser, devToolsTab: b.dataset.dtTab } }));
    });
  });

  root.querySelector('#dt-close')?.addEventListener('click', () => {
    store.setState((s) => ({ ...s, browser: { ...s.browser, devToolsOpen: false } }));
  });

  root.querySelectorAll('[data-dt-node]').forEach((b) => {
    b.addEventListener('click', () => {
      const node = DEMO_DOM_TREE.find((n) => n.id === b.dataset.dtNode);
      if (!node) return;
      store.setState((s) => ({ ...s, browser: { ...s.browser, selectedDomNodeId: node.id, highlightedSelector: node.selector } }));
    });
  });

  root.querySelectorAll('[data-dt-copy]').forEach((b) => {
    b.addEventListener('click', async () => {
      await copyToClipboard(b.dataset.dtCopy);
      showToast('Copied selector to clipboard.', 'teal');
    });
  });

  root.querySelector('#dt-open-repair')?.addEventListener('click', () => store.updateUi({ activeDock: 'repair' }));

  root.querySelector('#dt-ask-copilot-locator')?.addEventListener('click', () => {
    askCopilotContextual('Inspect the failed locator `#checkout-submit-primary` on TC-006 and explain the AI Repair proposal REP-001.', 'run');
  });

  root.querySelector('#dt-ask-copilot-console')?.addEventListener('click', () => {
    askCopilotContextual('Analyze the browser console error: POST /api/orders returned HTTP 503 during TC-006.', 'run');
  });

  root.querySelectorAll('[data-dt-explain-net]').forEach((b) => {
    b.addEventListener('click', () => {
      askCopilotContextual(`Explain network failure: ${b.dataset.dtExplainNet}`, 'run');
    });
  });
}
