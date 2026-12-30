/**
 * AEROTEST OPS — Prompt Validator (Floating Intelligence Component)
 * CRITICAL INVARIANT: Active automatically ONLY during Agent 01.
 * Automatically deactivates when navigating beyond Agent 01.
 * NEVER exposes raw secrets in alerts, logs, previews, or AI requests.
 */

import { store } from '../core/store.js';
import { escapeHtml, redactSecrets } from '../core/sanitize.js';
import { validatePromptInput, generateRewrittenPrompt } from '../core/validators.js';
import { icon } from '../core/icons.js';
import { navigateTo } from '../core/router.js';
import { showToast } from './toast.js';

export function renderPromptValidatorBar(state) {
  const host = document.getElementById('prompt-validator-host');
  if (!host) return;

  // Strictly active ONLY on Agent 01
  if (state.ui.route !== 'agent01') {
    host.innerHTML = '';
    return;
  }

  const mode = state.ui.agent01Tab;
  if (mode === 'upload') {
    host.innerHTML = '';
    return;
  }

  const promptText = mode === 'prompt' ? state.storyInput.promptText : '';
  const explicitUrl = mode === 'prompt' ? state.storyInput.optionalUrl : state.storyInput.jira.targetUrl;
  const result = validatePromptInput({
    promptText,
    explicitUrl,
    mode,
    savedWebsites: state.websites,
  });

  if (result.status === 'idle') {
    host.innerHTML = '';
    return;
  }

  const barClass = result.status === 'critical' ? 'is-critical' : result.status === 'clean' ? 'is-clean' : '';
  const pillClass = result.status === 'critical' ? 'pill-rose' : result.status === 'clean' ? 'pill-teal' : 'pill-amber';
  const statusLabel = result.status === 'critical'
    ? 'Sensitive Data / Blocking Validation Alert'
    : result.status === 'clean'
      ? 'Prompt Validated — Zero Secrets Detected'
      : `${result.issues.length} Prompt Advisory Finding(s)`;

  host.innerHTML = `
    <div class="prompt-validator-bar ${barClass}" role="region" aria-label="Prompt Validator">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          ${icon(result.status === 'clean' ? 'shieldCheck' : 'shieldAlert', 16)}
          <strong style="font-size:var(--text-xs);">Prompt Validator</strong>
          <span class="pill ${pillClass}">${escapeHtml(statusLabel)}</span>
          <span class="pill">Active in Agent 01 only</span>
        </div>
        ${result.issues.length > 0 ? `
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            ${result.hasSecrets ? `
              <button type="button" class="btn btn-sm btn-primary" data-pv-action="redact">Redact Sensitive Info</button>
              <button type="button" class="btn btn-sm btn-amber" data-pv-action="move-creds">Move to Credentials Manager</button>
              <button type="button" class="btn btn-sm" data-pv-action="continue-sanitized">Continue Sanitized</button>
            ` : ''}
            ${mode === 'prompt' ? `<button type="button" class="btn btn-sm" data-pv-action="rewrite">Rewrite Prompt</button>` : ''}
            <button type="button" class="btn btn-sm btn-ghost" data-pv-action="cancel">Clear Prompt</button>
          </div>
        ` : ''}
      </div>

      ${result.issues.length > 0 ? `
        <div style="display:flex;flex-direction:column;gap:5px;font-size:var(--text-xs);">
          ${result.issues.map((iss) => `
            <div style="display:flex;align-items:flex-start;gap:8px;">
              <span class="pill ${iss.severity === 'critical' || iss.severity === 'error' ? 'pill-rose' : 'pill-amber'}">${escapeHtml(iss.severity.toUpperCase())}</span>
              <div>
                <strong>${escapeHtml(iss.title)}</strong> — <span class="secondary">${escapeHtml(iss.detail)}</span>
              </div>
            </div>
          `).join('')}
        </div>
      ` : ''}
    </div>
  `;

  host.querySelectorAll('[data-pv-action]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const action = btn.dataset.pvAction;
      if (action === 'redact' || action === 'continue-sanitized') {
        const clean = redactSecrets(store.getState().storyInput.promptText);
        store.setState((s) => ({
          ...s,
          storyInput: { ...s.storyInput, promptText: clean },
        }));
        showToast('Sensitive tokens redacted cleanly. Raw secrets were never logged.', 'teal');
      } else if (action === 'rewrite') {
        const rewritten = generateRewrittenPrompt(store.getState().storyInput.promptText, result.urlResolution);
        store.setState((s) => ({
          ...s,
          storyInput: { ...s.storyInput, promptText: rewritten },
        }));
        showToast('Prompt rewritten into structured, secret-safe testing instructions.', 'teal');
      } else if (action === 'move-creds') {
        // Redact from prompt immediately and guide user to Credentials Manager
        const clean = redactSecrets(store.getState().storyInput.promptText);
        store.setState((s) => ({
          ...s,
          storyInput: { ...s.storyInput, promptText: clean },
          ui: { ...s.ui, websitesTab: 'credentials' },
        }));
        navigateTo('websites');
        showToast('Secret redacted from prompt. Add a masked credential reference in Credentials Manager.', 'amber');
      } else if (action === 'cancel') {
        store.setState((s) => ({
          ...s,
          storyInput: { ...s.storyInput, promptText: '' },
        }));
        showToast('Prompt input cleared.', 'amber');
      }
    });
  });
}
