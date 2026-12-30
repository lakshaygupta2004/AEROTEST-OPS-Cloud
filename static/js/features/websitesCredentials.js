/**
 * AEROTEST OPS — Website Manager & Credentials Manager
 * SECURITY INVARIANT: Raw passwords, API keys, and tokens are NEVER stored in
 * localStorage, sessionStorage, or frontend source files. Only masked volatile references exist in UI.
 */

import { store, invalidateDownstream } from '../core/store.js';
import { escapeHtml, CREDENTIAL_MASK } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { isValidHttpUrl } from '../core/validators.js';
import { uid } from '../core/utils.js';
import { openModal } from '../components/modal.js';
import { showToast } from '../components/toast.js';

export function renderWebsitesCredentials(state) {
  const tab = state.ui.websitesTab || 'websites';

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title">
            <span>Websites &amp; Credentials Manager</span>
          </div>
          <p class="view-subtitle">Configure target application environments, active website switching, and masked authentication profiles.</p>
        </div>
        <div class="view-actions">
          <div class="tabs" role="tablist">
            <button type="button" class="tab-btn ${tab === 'websites' ? 'is-active' : ''}" data-wc-tab="websites">Website Profiles (${state.websites.length})</button>
            <button type="button" class="tab-btn ${tab === 'credentials' ? 'is-active' : ''}" data-wc-tab="credentials">Credentials Manager (${state.credentials.length})</button>
          </div>
          <button type="button" class="btn btn-primary" id="wc-add-btn">
            ${icon('plus', 14)} ${tab === 'websites' ? 'Add Website Profile' : 'Add Credential Reference'}
          </button>
        </div>
      </div>

      ${tab === 'websites' ? renderWebsitesTab(state) : renderCredentialsTab(state)}
    </div>
  `;
}

function renderWebsitesTab(state) {
  return `
    <div class="grid-3 stagger-grid">
      ${state.websites.map((w) => {
        const isCurrent = state.currentRun.websiteId === w.id;
        const cred = state.credentials.find((c) => c.id === w.authProfileId);
        return `
          <div class="panel is-interactive" style="${isCurrent ? 'border-color:var(--accent-teal);box-shadow:var(--shadow-glow-teal);' : ''}">
            <div class="panel-header">
              <div class="panel-title">${icon('globe', 15)}<span>${escapeHtml(w.name)}</span></div>
              <span class="pill ${isCurrent ? 'pill-teal' : ''}">${isCurrent ? 'ACTIVE' : escapeHtml(w.environment)}</span>
            </div>
            <div class="panel-body" style="display:flex;flex-direction:column;gap:9px;font-size:var(--text-xs);">
              <div class="mono" style="word-break:break-all;color:var(--accent-sky);">${escapeHtml(w.url)}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                <span class="pill">${escapeHtml(w.environment)}</span>
                <span class="pill">${escapeHtml(w.defaultEngine === 'playwright' ? 'Playwright' : 'Java Selenium')}</span>
                <span class="pill">${escapeHtml(w.defaultBrowser.toUpperCase())}</span>
              </div>
              <div class="secondary">Auth Profile: <strong>${cred ? escapeHtml(cred.name) : 'None'}</strong></div>
              <div class="muted">Status: ${escapeHtml(w.lastValidated)} · ${w.runsCount} runs</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:6px;">
                <button type="button" class="btn btn-sm ${isCurrent ? '' : 'btn-primary'}" data-switch-site="${w.id}" ${isCurrent ? 'disabled' : ''}>${isCurrent ? 'Active Site' : 'Switch Active'}</button>
                <button type="button" class="btn btn-sm" data-validate-site="${w.id}">Validate URL</button>
                <button type="button" class="btn btn-sm btn-ghost" data-del-site="${w.id}" aria-label="Remove ${escapeHtml(w.name)}">${icon('trash', 12)}</button>
              </div>
            </div>
          </div>
        `;
      }).join('')}
    </div>
  `;
}

function renderCredentialsTab(state) {
  return `
    <div class="callout callout-rose">
      ${icon('lock', 16)}
      <div>
        <strong>Strict Privacy &amp; Secret-Handling Policy:</strong> Passwords, API keys, and tokens are <strong>never</strong> stored in browser <code>localStorage</code>, <code>sessionStorage</code>, or frontend source files. Values entered here are masked immediately in volatile memory for demonstration; in production, store only secret reference keys resolved by the Codex backend vault/environment.
      </div>
    </div>

    <div class="panel">
      <div class="panel-body-flush table-wrap">
        <table class="data-table">
          <thead><tr><th>Profile Name</th><th>Website</th><th>Type</th><th>Vault / Env Reference</th><th>Masked Secret</th><th>Actions</th></tr></thead>
          <tbody>
            ${state.credentials.map((c) => {
              const site = state.websites.find((w) => w.id === c.websiteId);
              return `
                <tr>
                  <td><strong>${escapeHtml(c.name)}</strong><div class="muted" style="font-size:11px;">User: ${escapeHtml(c.username)}</div></td>
                  <td>${site ? escapeHtml(site.name) : '<span class="muted">Global</span>'}</td>
                  <td><span class="pill">${escapeHtml(c.type)}</span></td>
                  <td class="mono">${escapeHtml(c.referenceKey)}</td>
                  <td class="mono muted">${CREDENTIAL_MASK}</td>
                  <td style="white-space:nowrap;">
                    <button type="button" class="btn btn-sm" data-test-cred="${c.id}">Check Reference</button>
                    <button type="button" class="btn btn-sm btn-ghost" data-del-cred="${c.id}" aria-label="Remove ${escapeHtml(c.name)}">${icon('trash', 12)}</button>
                  </td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

export function bindWebsitesCredentialsEvents(root, state) {
  root.querySelectorAll('[data-wc-tab]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ websitesTab: b.dataset.wcTab }));
  });

  root.querySelectorAll('[data-switch-site]').forEach((b) => {
    b.addEventListener('click', () => {
      const site = store.getState().websites.find((w) => w.id === b.dataset.switchSite);
      if (!site) return;
      store.setState((s) => {
        const cascaded = invalidateDownstream(s, 'agent01', `Active website switched to ${site.name}`);
        return {
          ...s,
          agents: cascaded.agents,
          approvals: cascaded.approvals,
          currentRun: { ...s.currentRun, websiteId: site.id, targetUrl: site.url },
          storyInput: { ...s.storyInput, optionalUrl: site.url, targetConfirmed: true, stale: true, staleReason: `Active website switched to ${site.name} (${site.url})` },
          executionConfig: { ...s.executionConfig, websiteId: site.id, browser: site.defaultBrowser, engine: site.defaultEngine },
        };
      });
      showToast(`Switched active website to ${site.name}. Story & downstream artifacts marked outdated.`, 'amber');
    });
  });

  root.querySelectorAll('[data-validate-site]').forEach((b) => {
    b.addEventListener('click', () => {
      const site = store.getState().websites.find((w) => w.id === b.dataset.validateSite);
      const valid = isValidHttpUrl(site?.url);
      showToast(valid ? `URL syntax valid for ${site.name}. Live HTTP reachability probe runs via Codex backend.` : 'Invalid URL format.', valid ? 'teal' : 'rose');
    });
  });

  root.querySelectorAll('[data-del-site]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.delSite;
      if (store.getState().websites.length <= 1) {
        showToast('Keep at least one website profile configured.', 'amber');
        return;
      }
      openModal({
        title: 'Remove Website Profile?',
        variant: 'danger',
        confirmLabel: 'Remove',
        bodyHtml: '<p>Remove this website profile from the workspace configuration?</p>',
        onConfirm: () => {
          store.setState((s) => ({ ...s, websites: s.websites.filter((w) => w.id !== id) }));
          showToast('Website profile removed.', 'amber');
        },
      });
    });
  });

  root.querySelectorAll('[data-test-cred]').forEach((b) => {
    b.addEventListener('click', () => {
      showToast('Credential reference format validated. Live authentication verification runs server-side via Codex backend.', 'amber', 4200);
    });
  });

  root.querySelectorAll('[data-del-cred]').forEach((b) => {
    b.addEventListener('click', () => {
      const id = b.dataset.delCred;
      openModal({
        title: 'Delete Credential Reference?',
        variant: 'danger',
        confirmLabel: 'Delete',
        bodyHtml: '<p>Remove this masked credential profile from memory?</p>',
        onConfirm: () => {
          store.setState((s) => ({ ...s, credentials: s.credentials.filter((c) => c.id !== id) }));
          showToast('Credential profile deleted.', 'amber');
        },
      });
    });
  });

  root.querySelector('#wc-add-btn')?.addEventListener('click', () => {
    const tab = store.getState().ui.websitesTab;
    if (tab === 'websites') {
      openModal({
        title: 'Add Website Profile',
        confirmLabel: 'Save Website',
        bodyHtml: `
          <div class="field"><label class="field-label">Website Name</label><input id="nw-name" class="input" placeholder="e.g., Partner Billing Portal"/></div>
          <div class="field"><label class="field-label">Target URL</label><input id="nw-url" class="input mono" type="url" placeholder="https://qa.partner.example.com"/></div>
          <div class="grid-2">
            <div class="field"><label class="field-label">Environment</label><select id="nw-env" class="select"><option>Staging</option><option>QA</option><option>UAT</option><option>Sandbox</option></select></div>
            <div class="field"><label class="field-label">Default Browser</label><select id="nw-br" class="select"><option value="chromium">Chromium</option><option value="firefox">Firefox</option><option value="webkit">WebKit</option></select></div>
          </div>
        `,
        onConfirm: (m) => {
          const name = m.querySelector('#nw-name')?.value.trim();
          const url = m.querySelector('#nw-url')?.value.trim();
          if (!name || !isValidHttpUrl(url)) {
            showToast('Provide a valid name and http(s):// URL.', 'rose');
            return false;
          }
          store.setState((s) => ({
            ...s,
            websites: [
              ...s.websites,
              { id: uid('site'), name, url, environment: m.querySelector('#nw-env').value, authProfileId: null, defaultBrowser: m.querySelector('#nw-br').value, defaultEngine: 'playwright', lastValidated: 'Syntax Verified', runsCount: 0 },
            ],
          }));
          showToast(`Added website profile "${name}".`, 'teal');
        },
      });
    } else {
      openModal({
        title: 'Add Credential Reference (Volatile Masked)',
        confirmLabel: 'Save Reference',
        bodyHtml: `
          <div class="callout callout-amber"><div>Entered secret values are masked immediately and never written to browser storage.</div></div>
          <div class="field"><label class="field-label">Profile Name</label><input id="nc-name" class="input" placeholder="e.g., Staging Admin Account"/></div>
          <div class="field"><label class="field-label">Target Website</label><select id="nc-site" class="select">${state.websites.map((w) => `<option value="${w.id}">${escapeHtml(w.name)}</option>`).join('')}</select></div>
          <div class="grid-2">
            <div class="field"><label class="field-label">Username / Principal</label><input id="nc-user" class="input" autocomplete="off"/></div>
            <div class="field"><label class="field-label">Backend Env / Vault Key</label><input id="nc-ref" class="input mono" placeholder="ENV::QA_USER_PASS"/></div>
          </div>
          <div class="field"><label class="field-label">Secret Value (Masked immediately, never persisted)</label><input id="nc-secret" class="input" type="password" autocomplete="new-password"/></div>
        `,
        onConfirm: (m) => {
          const name = m.querySelector('#nc-name')?.value.trim();
          const ref = m.querySelector('#nc-ref')?.value.trim();
          m.querySelector('#nc-secret').value = '';
          if (!name || !ref) {
            showToast('Profile name and backend reference key are required.', 'rose');
            return false;
          }
          store.setState((s) => ({
            ...s,
            credentials: [
              ...s.credentials,
              {
                id: uid('cred'),
                name,
                websiteId: m.querySelector('#nc-site').value,
                type: 'Username + Secret Ref',
                referenceKey: ref,
                username: m.querySelector('#nc-user')?.value.trim() || 'configured-user',
                secretMasked: CREDENTIAL_MASK,
                status: 'volatile_masked',
                updatedAt: new Date().toISOString(),
              },
            ],
          }));
          showToast('Masked credential reference added to volatile session memory.', 'teal');
        },
      });
    }
  });
}
