/**
 * AEROTEST OPS — Application Settings & Service Mode Switcher
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { apiAdapter } from '../services/apiAdapter.js';
import { showToast } from '../components/toast.js';

export function renderSettings(state) {
  const ui = state.ui;
  const conn = state.connection;

  return `
    <div class="workspace-container view-enter">
      <div class="view-header">
        <div class="view-title-group">
          <div class="view-title"><span>Application Settings</span></div>
          <p class="view-subtitle">Configure service backend mode, appearance, motion accessibility, 3D rendering quality, and onboarding behavior.</p>
        </div>
      </div>

      <div class="grid-2">
        <!-- Service Mode (Demo vs Live API) -->
        <div class="panel">
          <div class="panel-header">
            <div class="panel-title">${icon('workflow', 15)}<span>Backend Integration Mode</span></div>
            <span class="${state.serviceMode === 'demo' ? 'demo-badge' : 'live-badge'}">${state.serviceMode === 'demo' ? 'DEMO MODE' : 'LIVE API'}</span>
          </div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:12px;font-size:var(--text-xs);">
            <p class="secondary">Switch cleanly between the interactive Demonstration Service and the Codex Flask Live API without rewriting any UI component.</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn ${state.serviceMode === 'demo' ? 'btn-amber' : ''}" data-set-service="demo">Demonstration Mode (Interactive Sample)</button>
              <button type="button" class="btn ${state.serviceMode === 'live' ? 'btn-primary' : ''}" data-set-service="live">Live API Mode (/api/*)</button>
            </div>
            <div class="callout">
              <div>
                <strong>Host Health:</strong> ${escapeHtml(conn.hostMessage)}<br/>
                <span class="muted">SSE Stream Status: <code>${escapeHtml(conn.sseStatus)}</code></span>
              </div>
            </div>
            <div>
              <button type="button" class="btn btn-sm" id="set-check-health">${icon('refresh', 13)} Check /api/health</button>
            </div>
          </div>
        </div>

        <!-- Appearance & Accessibility -->
        <div class="panel">
          <div class="panel-header"><div class="panel-title">${icon('sliders', 15)}<span>Appearance, UX Mode &amp; Accessibility</span></div></div>
          <div class="panel-body" style="display:flex;flex-direction:column;gap:14px;font-size:var(--text-xs);">
            <div class="field">
              <label class="field-label">Color Theme</label>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn ${ui.theme === 'dark' ? 'btn-primary' : ''}" data-set-theme="dark">${icon('moon', 13)} Obsidian Lab (Dark)</button>
                <button type="button" class="btn ${ui.theme === 'light' ? 'btn-primary' : ''}" data-set-theme="light">${icon('sun', 13)} Alabaster Studio (Light)</button>
              </div>
            </div>

            <div class="field">
              <label class="field-label">Workspace Experience Mode</label>
              <div style="display:flex;gap:8px;">
                <button type="button" class="btn ${ui.uxMode === 'guided' ? 'btn-indigo' : ''}" data-set-ux="guided">Guided Mode (Stakeholders / QA)</button>
                <button type="button" class="btn ${ui.uxMode === 'advanced' ? 'btn-primary' : ''}" data-set-ux="advanced">Advanced Mode (Engineers)</button>
              </div>
            </div>

            <div class="field">
              <label class="field-label" for="set-webgl">Launch Gate 3D Canvas Quality</label>
              <select id="set-webgl" class="select">
                <option value="high" ${ui.webglQuality === 'high' ? 'selected' : ''}>High (76 orbit nodes · 1.75x DPR cap)</option>
                <option value="balanced" ${ui.webglQuality === 'balanced' ? 'selected' : ''}>Balanced (42 orbit nodes · 1.25x DPR cap)</option>
                <option value="off" ${ui.webglQuality === 'off' ? 'selected' : ''}>Static Fallback (Zero animation loop)</option>
              </select>
            </div>

            <label class="checkbox-row">
              <input type="checkbox" id="set-reduced-motion" ${ui.reducedMotion ? 'checked' : ''}/>
              <span>Enable Reduced Motion (disables decorative transitions &amp; 3D animation loops)</span>
            </label>

            <label class="checkbox-row">
              <input type="checkbox" id="set-skip-launch" ${ui.skipLaunchGate ? 'checked' : ''}/>
              <span>Skip 3D Launch Gate on future visits</span>
            </label>

            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <button type="button" class="btn btn-sm" id="set-replay-launch">${icon('sparkles', 13)} Replay 3D Launch Gate</button>
              <button type="button" class="btn btn-sm btn-danger" id="set-reset-demo">${icon('refresh', 13)} Reset Demo Workspace</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

export function bindSettingsEvents(root) {
  root.querySelectorAll('[data-set-service]').forEach((b) => {
    b.addEventListener('click', async () => {
      const mode = b.dataset.setService;
      if (mode === 'live') {
        location.assign('/live');
      } else {
        showToast('Switched to Interactive Demonstration Mode.', 'teal');
      }
    });
  });

  root.querySelector('#set-check-health')?.addEventListener('click', async () => {
    const res = await apiAdapter.checkHealth();
    showToast(res.ok ? `Health OK: ${res.data.status}` : res.error, res.ok ? 'teal' : 'rose');
  });

  root.querySelectorAll('[data-set-theme]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ theme: b.dataset.setTheme }));
  });

  root.querySelectorAll('[data-set-ux]').forEach((b) => {
    b.addEventListener('click', () => store.updateUi({ uxMode: b.dataset.setUx }));
  });

  root.querySelector('#set-webgl')?.addEventListener('change', (e) => store.updateUi({ webglQuality: e.target.value }));
  root.querySelector('#set-reduced-motion')?.addEventListener('change', (e) => store.updateUi({ reducedMotion: e.target.checked }));
  root.querySelector('#set-skip-launch')?.addEventListener('change', (e) => store.updateUi({ skipLaunchGate: e.target.checked }));
  root.querySelector('#set-replay-launch')?.addEventListener('click', () => store.updateUi({ showLaunchGate: true }));
  root.querySelector('#set-reset-demo')?.addEventListener('click', () => {
    store.resetDemoWorkspace();
    showToast('Demonstration workspace restored to clean baseline.', 'teal');
  });
}
