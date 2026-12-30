/**
 * AEROTEST OPS — Main Application Shell & Bootstrapper
 * Pure browser-native ES Modules. Zero Node.js / bundler dependencies.
 */

import { store } from './core/store.js';
import { ROUTES, getRouteMeta, navigateTo, initRouter } from './core/router.js';
import { icon } from './core/icons.js';
import { escapeHtml } from './core/sanitize.js';
import { formatDuration, formatNumber } from './core/utils.js';
import { globalTimer } from './core/timer.js';
import { apiAdapter } from './services/apiAdapter.js';

import { openCommandPalette } from './components/commandPalette.js';
import { renderNotificationDrawer, renderTimerPopover } from './components/notifications.js';
import { renderPromptValidatorBar } from './components/promptValidator.js';
import { renderAiRepairWindow, bindAiRepairEvents } from './components/aiRepair.js';
import { renderCopilotPanel, bindCopilotEvents } from './components/copilot.js';

import { renderLaunchGate } from './features/launchGate.js';
import { renderOverview, bindOverviewEvents } from './features/overview.js';
import { renderAgent01, bindAgent01Events } from './features/agent01Story.js';
import { renderAgent02, bindAgent02Events } from './features/agent02Design.js';
import { renderAgent03, bindAgent03Events } from './features/agent03Automation.js';
import { renderAgent04, bindAgent04Events } from './features/agent04Execution.js';
import { renderAgent05, bindAgent05Events } from './features/agent05Reporting.js';
import { renderAgent06, bindAgent06Events } from './features/agent06BugHunter.js';
import { renderApprovals, bindApprovalsEvents } from './features/approvals.js';
import { renderTraceability, bindTraceabilityEvents } from './features/traceability.js';
import { renderTokenAnalyzer, bindTokenAnalyzerEvents } from './features/tokenAnalyzer.js';
import { renderRunHistory, bindRunHistoryEvents } from './features/runHistory.js';
import { renderWebsitesCredentials, bindWebsitesCredentialsEvents } from './features/websitesCredentials.js';
import { renderEnvDoctor, bindEnvDoctorEvents } from './features/envDoctor.js';
import { renderSettings, bindSettingsEvents } from './features/settings.js';
import { renderPresentationMode } from './features/presentation.js';

const VIEW_REGISTRY = {
  overview: { render: renderOverview, bind: bindOverviewEvents },
  agent01: { render: renderAgent01, bind: bindAgent01Events },
  agent02: { render: renderAgent02, bind: bindAgent02Events },
  agent03: { render: renderAgent03, bind: bindAgent03Events },
  agent04: { render: renderAgent04, bind: bindAgent04Events },
  agent05: { render: renderAgent05, bind: bindAgent05Events },
  agent06: { render: renderAgent06, bind: bindAgent06Events },
  approvals: { render: renderApprovals, bind: bindApprovalsEvents },
  traceability: { render: renderTraceability, bind: bindTraceabilityEvents },
  tokens: { render: renderTokenAnalyzer, bind: bindTokenAnalyzerEvents },
  history: { render: renderRunHistory, bind: bindRunHistoryEvents },
  websites: { render: renderWebsitesCredentials, bind: bindWebsitesCredentialsEvents },
  doctor: { render: renderEnvDoctor, bind: bindEnvDoctorEvents },
  settings: { render: renderSettings, bind: bindSettingsEvents },
};

function renderTopbar(state) {
  const el = document.getElementById('topbar');
  if (!el) return;

  const unread = state.notifications.filter((n) => !n.read).length;
  const activeRoute = state.ui.route;
  const ribbonSteps = [
    { id: 'agent01', code: 'A01', label: 'Story', status: state.agents.agent01.status },
    { id: 'agent02', code: 'A02', label: 'Design', status: state.agents.agent02.status },
    { id: 'approvals', code: 'G1', label: 'Gate', status: state.approvals.documents.status, isGate: true },
    { id: 'agent03', code: 'A03', label: 'Code', status: state.agents.agent03.status },
    { id: 'approvals', code: 'G2', label: 'Gate', status: state.approvals.automation.status, isGate: true },
    { id: 'agent04', code: 'A04', label: 'Exec', status: state.agents.agent04.status },
    { id: 'agent05', code: 'A05', label: 'Report', status: state.agents.agent05.status },
    { id: 'agent06', code: 'A06', label: 'Bugs', status: state.agents.agent06.status },
  ];

  el.innerHTML = `
    <div class="topbar-left">
      <button type="button" class="btn btn-ghost btn-icon" id="tb-sidebar-toggle" aria-label="Toggle navigation sidebar" title="Toggle sidebar">${icon('sidebar', 16)}</button>
      <button type="button" class="brand-lockup" id="tb-brand-home" aria-label="AEROTEST OPS Home">
        <img class="brand-mark" src="/static/assets/branding/logo-mark.svg" alt="" />
        <div style="text-align:left;">
          <span class="brand-name">AEROTEST OPS</span>
          <span class="brand-sub">${escapeHtml(state.currentRun.id)}</span>
        </div>
      </button>
      <button type="button" class="${state.serviceMode === 'demo' ? 'demo-badge' : 'live-badge'}" id="tb-mode-badge" title="Click to configure Demo / Live API mode" style="cursor:pointer;">
        ${state.serviceMode === 'demo' ? 'DEMO MODE' : 'LIVE API'}
      </button>
    </div>

    <div class="topbar-center">
      <nav class="pipeline-ribbon" aria-label="Six-agent pipeline quick switcher">
        ${ribbonSteps.map((st, idx) => `
          ${idx > 0 ? '<span class="ribbon-arrow" aria-hidden="true">›</span>' : ''}
          <button type="button" class="ribbon-step ${st.isGate ? 'is-gate' : ''} ${activeRoute === st.id && !st.isGate ? 'is-active' : ''}" data-ribbon-nav="${st.id}" title="${escapeHtml(st.code)} ${escapeHtml(st.label)}: ${escapeHtml(st.status)}">
            <span class="ribbon-dot status-${escapeHtml(st.status)}"></span>
            <span class="mono">${escapeHtml(st.code)}</span>
            ${!st.isGate ? `<span class="ribbon-label-long">${escapeHtml(st.label)}</span>` : ''}
          </button>
        `).join('')}
      </nav>
    </div>

    <div class="topbar-right">
      <button type="button" class="btn btn-sm" id="tb-cmd-palette" title="Command Palette (Ctrl+K)">
        ${icon('search', 13)} <span class="kbd">Ctrl+K</span>
      </button>

      <button type="button" class="btn btn-sm ${state.ui.uxMode === 'guided' ? 'btn-indigo' : ''}" id="tb-ux-toggle" title="Switch between Guided and Advanced modes">
        ${state.ui.uxMode === 'guided' ? 'Guided' : 'Advanced'}
      </button>

      <button type="button" class="btn btn-sm mono tabular" id="tb-timer-btn" title="Global Workflow Timer">
        ${icon('clock', 13)} <span id="topbar-timer-val">${formatDuration(state.timer.totalMs)}</span>
      </button>

      <button type="button" class="btn btn-sm mono tabular" id="tb-tokens-btn" title="Token Analyzer">
        ${icon('cpu', 13)} ${formatNumber(state.tokens.totalTokens)}
      </button>

      <button type="button" class="btn btn-ghost btn-icon" id="tb-notif-btn" aria-label="Notifications (${unread} unread)" style="position:relative;">
        ${icon('bell', 16)}
        ${unread > 0 ? `<span style="position:absolute;top:4px;right:4px;width:8px;height:8px;border-radius:50%;background:var(--accent-amber);"></span>` : ''}
      </button>

      <button type="button" class="btn btn-ghost btn-icon" id="tb-pres-btn" aria-label="Presentation Mode" title="Executive Presentation Mode">${icon('presentation', 16)}</button>

      <button type="button" class="btn btn-ghost btn-icon" id="tb-theme-btn" aria-label="Switch color theme" title="Toggle Obsidian Dark / Alabaster Light">
        ${icon(state.ui.theme === 'dark' ? 'sun' : 'moon', 16)}
      </button>

      <a class="btn btn-sm" href="/showcase" title="Architecture, Verified Artifacts &amp; Android Companion">Showcase</a>
      <a class="btn btn-sm btn-primary" href="/live" title="Protected Owner Live Workspace">Live</a>
    </div>
  `;

  el.querySelector('#tb-sidebar-toggle')?.addEventListener('click', () => store.updateUi({ sidebarCollapsed: !store.getState().ui.sidebarCollapsed }));
  el.querySelector('#tb-brand-home')?.addEventListener('click', () => navigateTo('overview'));
  el.querySelector('#tb-mode-badge')?.addEventListener('click', () => navigateTo('settings'));
  el.querySelector('#tb-cmd-palette')?.addEventListener('click', () => openCommandPalette());
  el.querySelector('#tb-ux-toggle')?.addEventListener('click', () => {
    const cur = store.getState().ui.uxMode;
    store.updateUi({ uxMode: cur === 'guided' ? 'advanced' : 'guided' });
  });
  el.querySelector('#tb-timer-btn')?.addEventListener('click', () => store.updateUi({ timerPopoverOpen: !store.getState().ui.timerPopoverOpen }));
  el.querySelector('#tb-tokens-btn')?.addEventListener('click', () => navigateTo('tokens'));
  el.querySelector('#tb-notif-btn')?.addEventListener('click', () => store.updateUi({ notificationDrawerOpen: !store.getState().ui.notificationDrawerOpen }));
  el.querySelector('#tb-pres-btn')?.addEventListener('click', () => store.updateUi({ presentationMode: true }));
  el.querySelector('#tb-theme-btn')?.addEventListener('click', () => {
    const cur = store.getState().ui.theme;
    store.updateUi({ theme: cur === 'dark' ? 'light' : 'dark' });
  });
  el.querySelectorAll('[data-ribbon-nav]').forEach((b) => {
    b.addEventListener('click', () => navigateTo(b.dataset.ribbonNav));
  });
}

function renderSidebar(state) {
  const el = document.getElementById('sidebar');
  if (!el) return;

  el.classList.toggle('is-collapsed', Boolean(state.ui.sidebarCollapsed));
  const groups = ['Workflow', 'Governance', 'Environment'];

  const pendingApprovals =
    (state.approvals.documents.status !== 'approved' || state.approvals.documents.approvedRevision !== state.documents.revision ? 1 : 0) +
    (state.approvals.automation.status !== 'approved' || state.approvals.automation.approvedRevision !== state.automation.revision ? 1 : 0) +
    state.repairs.filter((r) => r.status === 'proposed').length;

  const badgeFor = (routeId) => {
    if (routeId === 'approvals' && pendingApprovals > 0) return `<span class="nav-badge badge-amber">${pendingApprovals}</span>`;
    if (routeId === 'agent06' && state.defects.length > 0) return `<span class="nav-badge badge-rose">${state.defects.length}</span>`;
    if (routeId === 'agent02') return `<span class="nav-badge">${state.documents.testCases.length}</span>`;
    return '';
  };

  el.innerHTML = `
    ${groups.map((grp) => `
      <div class="sidebar-section">
        <div class="sidebar-section-label">${escapeHtml(grp)}</div>
        ${ROUTES.filter((r) => r.group === grp).map((r) => `
          <button type="button" class="nav-item ${state.ui.route === r.id ? 'is-active' : ''}" data-side-nav="${r.id}" title="${escapeHtml(r.label)}">
            <span class="nav-icon">${icon(r.icon, 16)}</span>
            <span class="nav-label">${escapeHtml(r.label)}</span>
            ${badgeFor(r.id)}
          </button>
        `).join('')}
      </div>
    `).join('')}

    <div class="sidebar-footer">
      <button type="button" class="nav-item" id="side-launch-tour" title="Product Launch & 3D Intro">
        <span class="nav-icon">${icon('sparkles', 16)}</span>
        <span class="nav-label">Launch Gate &amp; Tour</span>
      </button>
      <button type="button" class="nav-item" id="side-presentation" title="Executive Presentation Mode">
        <span class="nav-icon">${icon('presentation', 16)}</span>
        <span class="nav-label">Presentation Mode</span>
      </button>
    </div>
  `;

  el.querySelectorAll('[data-side-nav]').forEach((b) => {
    b.addEventListener('click', () => navigateTo(b.dataset.sideNav));
  });
  el.querySelector('#side-launch-tour')?.addEventListener('click', () => store.updateUi({ showLaunchGate: true }));
  el.querySelector('#side-presentation')?.addEventListener('click', () => store.updateUi({ presentationMode: true }));
}

function renderContextStrip(state) {
  const el = document.getElementById('context-strip');
  if (!el) return;
  const meta = getRouteMeta(state.ui.route);
  const activeSite = state.websites.find((w) => w.id === state.currentRun.websiteId);

  el.innerHTML = `
    <div class="breadcrumbs">
      ${meta.breadcrumb.map((c, idx) => `
        ${idx > 0 ? '<span aria-hidden="true">/</span>' : ''}
        <span class="${idx === meta.breadcrumb.length - 1 ? 'crumb-current' : ''}">${escapeHtml(c)}</span>
      `).join('')}
    </div>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
      <span class="muted">Site: <strong>${escapeHtml(activeSite ? `${activeSite.name} (${activeSite.environment})` : state.currentRun.targetUrl)}</strong></span>
      <span class="muted">·</span>
      <span class="muted">Engine: <strong class="mono">${escapeHtml(state.automation.engine === 'playwright' ? 'Playwright-Py' : 'Selenium-Java')}</strong></span>
      <span class="muted">·</span>
      <span class="muted">SSE: <strong class="mono">${escapeHtml(state.connection.sseStatus)}</strong></span>
    </div>
  `;
}

function renderFloatingDocks(state) {
  const host = document.getElementById('floating-docks');
  const dockHost = document.getElementById('copilot-dock-host');
  if (!host || !dockHost) return;

  if (state.ui.showLaunchGate || state.ui.presentationMode) {
    host.innerHTML = '';
    dockHost.hidden = true;
    dockHost.innerHTML = '';
    return;
  }

  const activeDock = state.ui.activeDock;
  const cpMode = state.ui.copilotDisplayMode || 'floating';
  const pendingRepairs = state.repairs.filter((r) => r.status === 'proposed').length;

  // Docked Right Sidebar Copilot (coexists alongside Agent 04 Browser + Terminal!)
  if (activeDock === 'copilot' && cpMode === 'docked') {
    dockHost.hidden = false;
    dockHost.style.width = `${state.ui.copilotWidthPx || 430}px`;
    dockHost.innerHTML = `<div class="copilot-resize-edge" id="copilot-resize-edge" title="Drag to resize Copilot width"></div>` + renderCopilotPanel(state, { variant: 'docked' });
    bindCopilotEvents(dockHost);

    // Drag-to-resize left edge of docked Copilot
    const edge = dockHost.querySelector('#copilot-resize-edge');
    if (edge) {
      let dragging = false;
      edge.addEventListener('mousedown', (e) => { e.preventDefault(); dragging = true; document.body.style.cursor = 'col-resize'; });
      window.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const w = Math.round(Math.max(320, Math.min(680, window.innerWidth - e.clientX)));
        dockHost.style.width = `${w}px`;
        store.setState((s) => ({ ...s, ui: { ...s.ui, copilotWidthPx: w } }), { notify: false });
      });
      window.addEventListener('mouseup', () => {
        if (!dragging) return;
        dragging = false;
        document.body.style.cursor = '';
      });
    }
  } else {
    dockHost.hidden = true;
    dockHost.innerHTML = '';
  }

  // Shift floating launchers left of the docked Copilot so they never overlap the Copilot composer
  const isDockedCopilot = activeDock === 'copilot' && cpMode === 'docked';
  host.style.right = isDockedCopilot ? `${(state.ui.copilotWidthPx || 430) + 18}px` : '18px';

  host.innerHTML = `
    ${activeDock === 'repair' ? renderAiRepairWindow(state) : ''}
    ${activeDock === 'copilot' && cpMode !== 'docked' ? renderCopilotPanel(state, { variant: cpMode }) : ''}
    <div class="dock-launcher-row">
      <button type="button" class="dock-launcher" data-toggle-dock="repair" aria-expanded="${activeDock === 'repair'}">
        ${icon('wrench', 14)}
        <span>AI Repair</span>
        ${pendingRepairs > 0 ? `<span class="nav-badge badge-amber">${pendingRepairs}</span>` : ''}
      </button>
      ${!isDockedCopilot ? `
        <button type="button" class="dock-launcher" data-toggle-dock="copilot" aria-expanded="${activeDock === 'copilot'}">
          ${icon('sparkles', 14)}
          <span>AI Copilot</span>
        </button>
      ` : ''}
    </div>
  `;

  host.querySelectorAll('[data-toggle-dock]').forEach((b) => {
    b.addEventListener('click', () => {
      const target = b.dataset.toggleDock;
      store.updateUi({ activeDock: store.getState().ui.activeDock === target ? null : target });
    });
  });
  host.querySelector('[data-close-dock]')?.addEventListener('click', () => store.updateUi({ activeDock: null }));

  if (activeDock === 'repair') bindAiRepairEvents(host);
  if (activeDock === 'copilot' && cpMode !== 'docked') bindCopilotEvents(host);
}

let lastRenderedRoute = null;

function renderWorkspace(state) {
  const main = document.getElementById('workspace-main');
  if (!main) return;
  const entry = VIEW_REGISTRY[state.ui.route] || VIEW_REGISTRY.overview;
  const isRouteChange = lastRenderedRoute !== state.ui.route;
  lastRenderedRoute = state.ui.route;

  const activeEl = document.activeElement;
  const activeId = activeEl && main.contains(activeEl) ? activeEl.id : null;
  const selStart = activeEl && typeof activeEl.selectionStart === 'number' ? activeEl.selectionStart : null;
  const selEnd = activeEl && typeof activeEl.selectionEnd === 'number' ? activeEl.selectionEnd : null;

  main.innerHTML = entry.render(state);
  // Only animate entrance on genuine route transitions, never on intra-view state ticks
  if (!isRouteChange) {
    main.querySelectorAll('.view-enter').forEach((el) => el.classList.remove('view-enter'));
  }
  entry.bind(main, state);

  if (activeId) {
    const restored = main.querySelector(`#${CSS.escape(activeId)}`);
    if (restored && typeof restored.focus === 'function') {
      restored.focus({ preventScroll: true });
      if (selStart !== null && typeof restored.setSelectionRange === 'function') {
        try { restored.setSelectionRange(selStart, selEnd); } catch {}
      }
    }
  }
}

function renderAll(state, prev = null) {
  // Fast path: if only Copilot message stream updated, update Copilot & Topbar token counter without rebuilding active workspace
  if (
    prev &&
    state.ui === prev.ui &&
    state.currentRun === prev.currentRun &&
    state.agents === prev.agents &&
    state.documents === prev.documents &&
    state.automation === prev.automation &&
    state.execution === prev.execution &&
    state.browser === prev.browser &&
    state.terminal === prev.terminal &&
    state.replay === prev.replay &&
    state.copilot !== prev.copilot
  ) {
    renderFloatingDocks(state);
    renderTopbar(state);
    return;
  }

  renderLaunchGate(state);
  renderPresentationMode(state);
  if (!state.ui.showLaunchGate) {
    renderTopbar(state);
    renderSidebar(state);
    renderContextStrip(state);
    renderPromptValidatorBar(state);
    renderWorkspace(state);
    renderNotificationDrawer(state);
    renderTimerPopover(state);
  }
  renderFloatingDocks(state);
}

// Lightweight 1 Hz timer DOM sync without full app re-render
globalTimer.subscribe((t) => {
  const tbVal = document.getElementById('topbar-timer-val');
  if (tbVal) tbVal.textContent = formatDuration(t.totalMs);
  const popTotal = document.querySelector('[data-timer-total]');
  if (popTotal) popTotal.textContent = formatDuration(t.totalMs);
  const popAct = document.querySelector('[data-timer-active]');
  if (popAct) popAct.textContent = formatDuration(t.activeProcessingMs);
  const popApr = document.querySelector('[data-timer-approval]');
  if (popApr) popApr.textContent = formatDuration(t.approvalWaitMs);
  const popExec = document.querySelector('[data-timer-exec]');
  if (popExec) popExec.textContent = formatDuration(t.executionMs);
});

// Global Keyboard Shortcuts (Ctrl+K Command Palette)
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    openCommandPalette();
  }
});

// Demo routes own the URL fragment; skipping content must only move focus.
document.querySelector('.skip-link')?.addEventListener('click', (event) => {
  event.preventDefault();
  const target = store.getState().ui.showLaunchGate ? 'launch-enter-advanced' : 'workspace-main';
  document.getElementById(target)?.focus();
});

// Bootstrap Application
store.initDomAttributes();
initRouter();
store.subscribe((next, prev) => renderAll(next, prev));
renderAll(store.getState(), null);
globalTimer.start();
apiAdapter.checkHealth();
