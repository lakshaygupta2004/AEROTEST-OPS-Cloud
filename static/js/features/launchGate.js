/**
 * AEROTEST OPS — First-Impression 3D Launch Gate & Interactive Storytelling Experience (V3)
 */

import { store } from '../core/store.js';
import { navigateTo } from '../core/router.js';
import { icon } from '../core/icons.js';
import { mountLaunchCanvas } from '../visualizations/launchCanvas.js';

let canvasCtrl = null;
let activeStage = 0;

const STAGES = [
  {
    idx: 0,
    tag: '01 · Intent Ingestion',
    title: 'Raw prompts & Jira stories guarded at entry.',
    desc: 'Prompt Validator intercepts secrets before AI calls while Story Intelligence resolves target environments and structured acceptance criteria.',
  },
  {
    idx: 1,
    tag: '02 · Autonomous Synthesis',
    title: 'Human-approved test design & dual-engine automation.',
    desc: 'Generate editable P0–P4 matrices and Python Playwright or Java Selenium/TestNG suites locked behind mandatory Gate 1 and Gate 2 sign-offs.',
  },
  {
    idx: 2,
    tag: '03 · Verified Evidence',
    title: 'Integrated browser, terminal, AI Repair & Copilot.',
    desc: 'Observe or guide live browser sessions, inspect DOM locators, scrub synchronized replay frames, and triage BugHunter findings with confidence.',
  },
];

export function renderLaunchGate(state) {
  const host = document.getElementById('launch-gate');
  const shell = document.getElementById('app-shell');
  if (!host || !shell) return;

  if (!state.ui.showLaunchGate) {
    if (canvasCtrl) {
      canvasCtrl.dispose();
      canvasCtrl = null;
    }
    host.dataset.mounted = 'false';
    host.hidden = true;
    shell.hidden = false;
    return;
  }

  shell.hidden = true;
  host.hidden = false;
  if (host.dataset.mounted === 'true') return;
  host.dataset.mounted = 'true';

  host.innerHTML = `
    <canvas id="launch-lattice-canvas" class="launch-canvas" aria-hidden="true"></canvas>
    <div class="launch-vignette" aria-hidden="true"></div>

    <header class="launch-header">
      <div style="display:flex;align-items:center;gap:12px;">
        <img src="/static/assets/branding/logo-mark.svg" alt="" width="36" height="36" />
        <div>
          <div style="font-family:var(--font-display);font-weight:700;letter-spacing:0.09em;font-size:0.96rem;">AEROTEST OPS</div>
          <div style="font-size:10px;letter-spacing:0.13em;text-transform:uppercase;color:#94a3b8;">Autonomous Quality Engineering Studio</div>
        </div>
      </div>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
        <span class="demo-badge">DEMO &amp; LIVE READY</span>
        <button type="button" class="btn btn-sm" id="launch-motion-btn" aria-pressed="${state.ui.reducedMotion ? 'true' : 'false'}" style="background:rgba(255,255,255,0.06);border-color:rgba(255,255,255,0.16);color:#cbd5e1;">
          ${state.ui.reducedMotion ? 'Motion: Reduced' : 'Reduce Motion'}
        </button>
        <a href="/live" class="btn btn-sm" style="background:rgba(20,184,166,0.16);border-color:rgba(20,184,166,0.42);color:#5eead4;text-decoration:none;">
          Live Backend Studio &rarr;
        </a>
        <button type="button" class="btn btn-sm" id="launch-skip-btn" style="background:rgba(255,255,255,0.07);border-color:rgba(255,255,255,0.18);color:#f1f5f9;">Skip Intro &rarr;</button>
      </div>
    </header>

    <div class="launch-content">
      <div style="display:inline-flex;align-items:center;gap:8px;width:fit-content;padding:4px 12px;border-radius:999px;background:rgba(20,184,166,0.14);border:1px solid rgba(20,184,166,0.36);font-size:11px;font-weight:600;color:#2dd4bf;letter-spacing:0.05em;">
        SIX-AGENT TESTOPS · INTEGRATED BROWSER &amp; TERMINAL · AI COPILOT
      </div>
      <h1 class="launch-title">
        Transform testing intent into <span class="accent-gradient">verified evidence.</span>
      </h1>

      <!-- Interactive 3-Stage Manifold Storyteller -->
      <div style="display:flex;gap:6px;flex-wrap:wrap;" role="tablist" aria-label="Platform capabilities stages">
        ${STAGES.map((st) => `
          <button type="button" class="btn btn-sm launch-stage-btn ${st.idx === activeStage ? 'btn-primary' : ''}" data-launch-stage="${st.idx}"
            style="${st.idx !== activeStage ? 'background:rgba(255,255,255,0.05);border-color:rgba(255,255,255,0.14);color:#cbd5e1;' : ''}">
            ${st.tag}
          </button>
        `).join('')}
      </div>

      <div id="launch-stage-copy" style="padding:12px 16px;border-radius:12px;background:rgba(15,20,30,0.68);border:1px solid rgba(255,255,255,0.1);backdrop-filter:blur(8px);max-width:58ch;">
        <div style="font-weight:650;color:#f8fafc;font-size:0.95rem;" id="launch-stage-title">${STAGES[activeStage].title}</div>
        <p style="font-size:0.84rem;color:#cbd5e1;margin-top:4px;line-height:1.55;" id="launch-stage-desc">${STAGES[activeStage].desc}</p>
      </div>

      <div class="launch-metrics">
        <div><div class="launch-metric-val">6 Agents</div><div class="launch-metric-lbl">Orchestrated Graph</div></div>
        <div><div class="launch-metric-val">2 Gates</div><div class="launch-metric-lbl">Human Sign-Off</div></div>
        <div><div class="launch-metric-val">Browser + Term</div><div class="launch-metric-lbl">Execution Studio</div></div>
        <div><div class="launch-metric-val">Zero Node.js</div><div class="launch-metric-lbl">Flask ES Modules</div></div>
      </div>

      <div class="launch-actions">
        <button type="button" class="btn btn-lg btn-primary" id="launch-enter-advanced">
          ${icon('workflow', 16)} Launch Studio Workspace
        </button>
        <button type="button" class="btn btn-lg" id="launch-enter-exec" style="background:rgba(99,102,241,0.2);border-color:rgba(99,102,241,0.48);color:#f8fafc;">
          ${icon('monitor', 16)} Open Execution Studio
        </button>
        <button type="button" class="btn btn-lg" id="launch-enter-guided" style="background:rgba(255,255,255,0.06);border-color:rgba(255,255,255,0.16);color:#e2e8f0;">
          ${icon('sparkles', 16)} Guided Tour
        </button>
        <button type="button" class="btn btn-lg btn-ghost" id="launch-presentation" style="color:#cbd5e1;">
          ${icon('presentation', 16)} Executive Briefing
        </button>
      </div>

      <label class="checkbox-row" style="color:#94a3b8;margin-top:2px;">
        <input type="checkbox" id="launch-skip-pref" ${state.ui.skipLaunchGate ? 'checked' : ''} />
        <span>Skip launch screen on future visits</span>
      </label>
    </div>

    <footer class="launch-footer">
      <span>Engineered by <strong>Lakshay Gupta</strong> · Python · Flask · Playwright · Java Selenium · TestNG · LangGraph · Jira/MCP</span>
      <span class="mono">Move pointer to steer 3D lattice · Ctrl+K inside studio</span>
    </footer>
  `;

  const canvas = host.querySelector('#launch-lattice-canvas');
  canvasCtrl = mountLaunchCanvas(canvas, {
    quality: state.ui.webglQuality,
    reducedMotion: state.ui.reducedMotion || window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    initialStage: activeStage,
  });

  host.querySelectorAll('[data-launch-stage]').forEach((btn) => {
    btn.addEventListener('click', () => {
      activeStage = Number(btn.dataset.launchStage);
      canvasCtrl?.setStage(activeStage);
      host.querySelector('#launch-stage-title').textContent = STAGES[activeStage].title;
      host.querySelector('#launch-stage-desc').textContent = STAGES[activeStage].desc;
      host.querySelectorAll('[data-launch-stage]').forEach((b) => {
        const isOn = Number(b.dataset.launchStage) === activeStage;
        b.classList.toggle('btn-primary', isOn);
        b.style.background = isOn ? '' : 'rgba(255,255,255,0.05)';
        b.style.borderColor = isOn ? '' : 'rgba(255,255,255,0.14)';
        b.style.color = isOn ? '' : '#cbd5e1';
      });
    });
  });

  const leaveGate = (uxMode, route = 'overview', presentation = false) => {
    const skip = Boolean(host.querySelector('#launch-skip-pref')?.checked);
    host.dataset.mounted = 'false';
    if (canvasCtrl) {
      canvasCtrl.dispose();
      canvasCtrl = null;
    }
    store.updateUi({
      showLaunchGate: false,
      skipLaunchGate: skip,
      uxMode: uxMode || store.getState().ui.uxMode,
      presentationMode: presentation,
    });
    if (!presentation) navigateTo(route, { force: true });
  };

  host.querySelector('#launch-motion-btn')?.addEventListener('click', () => {
    const next = !store.getState().ui.reducedMotion;
    store.updateUi({ reducedMotion: next });
    if (canvasCtrl) {
      canvasCtrl.dispose();
      canvasCtrl = mountLaunchCanvas(canvas, {
        quality: store.getState().ui.webglQuality,
        reducedMotion: next,
        initialStage: activeStage,
      });
    }
    const btn = host.querySelector('#launch-motion-btn');
    if (btn) {
      btn.setAttribute('aria-pressed', String(next));
      btn.textContent = next ? 'Motion: Reduced' : 'Reduce Motion';
    }
  });

  host.querySelector('#launch-skip-btn')?.addEventListener('click', () => leaveGate(null, 'overview'));
  host.querySelector('#launch-enter-advanced')?.addEventListener('click', () => leaveGate('advanced', 'overview'));
  host.querySelector('#launch-enter-exec')?.addEventListener('click', () => leaveGate('advanced', 'agent04'));
  host.querySelector('#launch-enter-guided')?.addEventListener('click', () => leaveGate('guided', 'agent01'));
  host.querySelector('#launch-presentation')?.addEventListener('click', () => leaveGate(null, 'overview', true));
}
