/**
 * AEROTEST OPS — Integrated Live Browser Workspace Component (Agent 04)
 * Full browser chrome: Multi-tabs, Back/Forward/Refresh/Stop/Home, Address Bar,
 * Observe vs Interactive mode, Desktop/Tablet/Mobile viewports, Zoom, Screenshot,
 * Session Reset/Reconnect, Fullscreen, and HTML5 Canvas frame transport.
 */

import { store } from '../core/store.js';
import { escapeHtml } from '../core/sanitize.js';
import { icon } from '../core/icons.js';
import { uid } from '../core/utils.js';
import { browserTransport, drawBrowserCanvasFrame, DEMO_DOM_TREE } from '../services/browserTransport.js';
import { renderBrowserDevTools, bindBrowserDevToolsEvents } from './browserDevTools.js';
import { showToast } from './toast.js';

export function renderIntegratedBrowser(state) {
  const br = state.browser;
  const cfg = state.executionConfig;
  const activeTab = br.tabs.find((t) => t.id === br.activeTabId) || br.tabs[0];
  const isFs = state.ui.execFullscreenPanel === 'browser';
  const canBack = activeTab && activeTab.historyIndex > 0;
  const canFwd = activeTab && activeTab.historyIndex < activeTab.history.length - 1;
  const frameWidth = br.viewportPreset === 'mobile' ? '390px' : br.viewportPreset === 'tablet' ? '640px' : '100%';

  return `
    <div class="exec-browser-pane ${isFs ? 'is-fullscreen' : ''}" id="exec-browser-pane">
      <!-- Browser Tabs Row -->
      <div class="browser-tabs-bar" role="tablist" aria-label="Integrated Browser Tabs">
        ${br.tabs.map((tab) => `
          <div class="browser-tab ${tab.id === br.activeTabId ? 'is-active' : ''}" data-br-tab="${tab.id}" role="tab" aria-selected="${tab.id === br.activeTabId}">
            <span class="truncate" style="cursor:pointer;" data-br-tab-pick="${tab.id}">${escapeHtml(tab.title)}</span>
            ${br.tabs.length > 1 ? `<button type="button" class="btn btn-ghost" style="width:16px;height:16px;padding:0;" data-br-tab-close="${tab.id}" aria-label="Close tab">${icon('x', 11)}</button>` : ''}
          </div>
        `).join('')}
        <button type="button" class="btn btn-ghost btn-icon" style="width:24px;height:24px;" id="br-new-tab" aria-label="New browser tab" title="New tab">${icon('plus', 13)}</button>

        <div style="margin-left:auto;display:flex;align-items:center;gap:6px;padding-bottom:4px;">
          <span class="pill ${br.transportStatus === 'connected' ? 'pill-emerald' : br.transportStatus === 'demo_simulated' ? 'pill-amber' : 'pill-rose'}" style="font-size:9.5px;">
            ${br.transportStatus === 'demo_simulated' ? 'DEMO FRAME STREAM' : escapeHtml(br.transportStatus.toUpperCase())}
          </span>
          <span class="pill mono" style="font-size:9.5px;">${escapeHtml(cfg.engine === 'playwright' ? 'Playwright' : 'Selenium')} · ${escapeHtml(cfg.browser)} · ${cfg.headed ? 'Headed' : 'Headless'}</span>
        </div>
      </div>

      <!-- Browser Navigation & Mode Toolbar -->
      <div class="browser-toolbar">
        <div style="display:flex;align-items:center;gap:2px;">
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="br-back" ${!canBack ? 'disabled' : ''} aria-label="Back" title="Back">${icon('chevronLeft', 14)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="br-fwd" ${!canFwd ? 'disabled' : ''} aria-label="Forward" title="Forward">${icon('chevronRight', 14)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="br-refresh" aria-label="${br.loading ? 'Stop loading' : 'Refresh'}" title="${br.loading ? 'Stop loading' : 'Refresh'}">${icon(br.loading ? 'x' : 'refresh', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon" style="width:26px;height:26px;" id="br-home" aria-label="Home URL" title="Navigate to Run Target URL">${icon('home', 13)}</button>
        </div>

        <form id="br-url-form" class="browser-url-form">
          ${icon('lock', 12)}
          <input id="br-url-input" class="browser-url-input" type="text" value="${escapeHtml(activeTab?.url || state.currentRun.targetUrl)}" aria-label="Browser address bar" />
        </form>

        <!-- Observe vs Interactive Mode -->
        <div class="tabs" style="padding:2px;">
          <button type="button" class="tab-btn ${br.interactionMode === 'observe' ? 'is-active' : ''}" data-br-mode="observe" style="padding:3px 8px;font-size:10.5px;" title="Watch automated execution without interfering">Observe</button>
          <button type="button" class="tab-btn ${br.interactionMode === 'interactive' ? 'is-active' : ''}" data-br-mode="interactive" style="padding:3px 8px;font-size:10.5px;" title="Interact manually when idle or paused for intervention">${icon('mouse', 11)} Interactive</button>
        </div>

        <!-- Viewport Presets -->
        <div style="display:flex;align-items:center;gap:2px;">
          <button type="button" class="btn btn-ghost btn-icon ${br.viewportPreset === 'desktop' ? 'pill-teal' : ''}" style="width:26px;height:26px;" data-br-vp="desktop" title="Desktop viewport">${icon('monitor', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon ${br.viewportPreset === 'tablet' ? 'pill-teal' : ''}" style="width:26px;height:26px;" data-br-vp="tablet" title="Tablet viewport">${icon('tablet', 13)}</button>
          <button type="button" class="btn btn-ghost btn-icon ${br.viewportPreset === 'mobile' ? 'pill-teal' : ''}" style="width:26px;height:26px;" data-br-vp="mobile" title="Mobile viewport">${icon('mobile', 13)}</button>
        </div>

        <!-- Zoom, Screenshot, DevTools, Reset, Fullscreen -->
        <div style="display:flex;align-items:center;gap:4px;">
          <select id="br-zoom" class="select mono" style="width:66px;height:26px;padding:0 6px;font-size:10.5px;" aria-label="Browser zoom">
            ${[50, 75, 100, 125].map((z) => `<option value="${z}" ${br.zoom === z ? 'selected' : ''}>${z}%</option>`).join('')}
          </select>
          <button type="button" class="btn btn-sm" id="br-screenshot" title="Capture frame screenshot">${icon('camera', 12)}</button>
          <button type="button" class="btn btn-sm ${br.devToolsOpen ? 'btn-indigo' : ''}" id="br-toggle-devtools" title="Toggle Browser DevTools">${icon('inspect', 12)} DevTools</button>
          <button type="button" class="btn btn-sm" id="br-reset-session" title="Reset / Reconnect browser session">${icon('refresh', 12)}</button>
          <button type="button" class="btn btn-sm ${isFs ? 'btn-primary' : ''}" id="br-fullscreen" title="Fullscreen Browser">${icon(isFs ? 'minimize' : 'maximize', 12)}</button>
        </div>
      </div>

      ${br.loading ? `<div class="browser-loading-bar" style="width:${br.loadingProgress}%;"></div>` : ''}

      <!-- Canvas Frame Viewport + Optional Browser DevTools Drawer -->
      <div class="browser-body-split">
        <div class="browser-canvas-stage">
          <div class="browser-frame-shell" style="width:${frameWidth};transform:scale(${br.zoom / 100});">
            <canvas id="integrated-browser-canvas" class="browser-frame-canvas ${br.interactionMode === 'interactive' ? 'is-interactive' : ''}" tabindex="0" aria-label="Integrated browser viewport canvas"></canvas>
          </div>
          <div style="width:100%;max-width:720px;margin-top:10px;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:11px;">
            <span class="muted">
              ${br.interactionMode === 'interactive'
                ? 'Interactive Mode active: click anywhere on the canvas to forward a labeled MANUAL pointer event or inspect elements.'
                : 'Observe Mode active: synchronized with automation execution & replay. Switch to Interactive for manual guidance.'}
            </span>
            <span class="mono muted">${br.screenshots.length} capture(s) · Last: ${escapeHtml(br.manualEvents[0]?.kind || 'IDLE')}</span>
          </div>
        </div>

        ${br.devToolsOpen ? renderBrowserDevTools(state) : ''}
      </div>
    </div>
  `;
}

export function bindIntegratedBrowserEvents(root, state) {
  const canvas = root.querySelector('#integrated-browser-canvas');
  if (canvas) {
    drawBrowserCanvasFrame(canvas, state);

    canvas.addEventListener('click', (e) => {
      const st = store.getState();
      const coords = browserTransport.mapPointerToViewport(canvas, e.clientX, e.clientY, st.browser.viewportPreset);
      // Hit-test DOM elements so clicking highlights matching DOM node
      const hit = DEMO_DOM_TREE.slice().reverse().find((n) =>
        n.rect && coords.canvasX >= n.rect.x && coords.canvasX <= n.rect.x + n.rect.w && coords.canvasY >= n.rect.y && coords.canvasY <= n.rect.y + n.rect.h
      );

      if (st.browser.interactionMode === 'interactive') {
        if (st.execution.running) {
          showToast('Execution is currently running. Pause/stop execution before manual interaction.', 'amber');
          return;
        }
        browserTransport.forwardInput({
          type: 'pointer.click',
          x: coords.x,
          y: coords.y,
          summary: `Manual click at (${coords.x}, ${coords.y})${hit ? ` on ${hit.selector}` : ''}`,
        });
        showToast(`Recorded MANUAL click at (${coords.x}, ${coords.y})${hit ? ` · ${hit.selector}` : ''}.`, 'teal', 2200);
      }

      if (hit) {
        store.setState((s) => ({
          ...s,
          browser: { ...s.browser, selectedDomNodeId: hit.id, highlightedSelector: hit.selector },
        }));
      }
    });

    canvas.addEventListener('keydown', (e) => {
      const st = store.getState();
      if (st.browser.interactionMode !== 'interactive' || st.execution.running) return;
      if (e.key.length === 1 || e.key === 'Enter') {
        browserTransport.forwardInput({ type: 'keyboard.press', key: e.key, summary: `Manual key press "${e.key}"` });
      }
    });
  }

  // Tabs
  root.querySelectorAll('[data-br-tab-pick]').forEach((el) => {
    el.addEventListener('click', () => {
      store.setState((s) => ({ ...s, browser: { ...s.browser, activeTabId: el.dataset.brTabPick } }));
    });
  });

  root.querySelectorAll('[data-br-tab-close]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const id = btn.dataset.brTabClose;
      store.setState((s) => {
        const tabs = s.browser.tabs.filter((t) => t.id !== id);
        if (!tabs.length) return s;
        const activeTabId = s.browser.activeTabId === id ? tabs[0].id : s.browser.activeTabId;
        return { ...s, browser: { ...s.browser, tabs, activeTabId } };
      });
    });
  });

  root.querySelector('#br-new-tab')?.addEventListener('click', () => {
    const id = uid('btab');
    const url = store.getState().currentRun.targetUrl;
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        activeTabId: id,
        tabs: [...s.browser.tabs, { id, title: `New Tab (${s.browser.tabs.length + 1})`, url, history: [url], historyIndex: 0 }],
      },
    }));
  });

  const navigateActiveTab = (nextUrl) => {
    const clean = (nextUrl || '').trim();
    if (!clean) return;
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        loading: true,
        loadingProgress: 65,
        tabs: s.browser.tabs.map((t) => {
          if (t.id !== s.browser.activeTabId) return t;
          const hist = [...t.history.slice(0, t.historyIndex + 1), clean];
          return { ...t, url: clean, title: clean.replace(/^https?:\/\//, '').slice(0, 26), history: hist, historyIndex: hist.length - 1 };
        }),
      },
    }));
    setTimeout(() => {
      store.setState((s) => ({ ...s, browser: { ...s.browser, loading: false, loadingProgress: 100 } }));
    }, 320);
  };

  root.querySelector('#br-url-form')?.addEventListener('submit', (e) => {
    e.preventDefault();
    const val = root.querySelector('#br-url-input')?.value;
    navigateActiveTab(val);
    browserTransport.forwardInput({ type: 'navigation.goto', url: val, summary: `Manual navigation to ${val}` });
  });

  root.querySelector('#br-back')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        tabs: s.browser.tabs.map((t) => {
          if (t.id !== s.browser.activeTabId || t.historyIndex <= 0) return t;
          const idx = t.historyIndex - 1;
          return { ...t, historyIndex: idx, url: t.history[idx] };
        }),
      },
    }));
  });

  root.querySelector('#br-fwd')?.addEventListener('click', () => {
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        tabs: s.browser.tabs.map((t) => {
          if (t.id !== s.browser.activeTabId || t.historyIndex >= t.history.length - 1) return t;
          const idx = t.historyIndex + 1;
          return { ...t, historyIndex: idx, url: t.history[idx] };
        }),
      },
    }));
  });

  root.querySelector('#br-refresh')?.addEventListener('click', () => {
    const st = store.getState();
    if (st.browser.loading) {
      store.setState((s) => ({ ...s, browser: { ...s.browser, loading: false } }));
    } else {
      const tab = st.browser.tabs.find((t) => t.id === st.browser.activeTabId);
      navigateActiveTab(tab?.url || st.currentRun.targetUrl);
    }
  });

  root.querySelector('#br-home')?.addEventListener('click', () => navigateActiveTab(store.getState().currentRun.targetUrl));

  root.querySelectorAll('[data-br-mode]').forEach((b) => {
    b.addEventListener('click', () => {
      store.setState((s) => ({ ...s, browser: { ...s.browser, interactionMode: b.dataset.brMode } }));
    });
  });

  root.querySelectorAll('[data-br-vp]').forEach((b) => {
    b.addEventListener('click', () => {
      store.setState((s) => ({ ...s, browser: { ...s.browser, viewportPreset: b.dataset.brVp } }));
    });
  });

  root.querySelector('#br-zoom')?.addEventListener('change', (e) => {
    store.setState((s) => ({ ...s, browser: { ...s.browser, zoom: Number(e.target.value) || 100 } }));
  });

  root.querySelector('#br-screenshot')?.addEventListener('click', () => {
    const c = root.querySelector('#integrated-browser-canvas');
    if (c) {
      const a = document.createElement('a');
      a.href = c.toDataURL('image/png');
      a.download = `aerotest_demo_frame_${Date.now()}.png`;
      a.click();
    }
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        screenshots: [{ id: uid('shot'), at: new Date().toLocaleTimeString([], { hour12: false }), label: `Captured frame (${s.browser.viewportPreset})`, testId: s.ui.agent04SelectedTestId || 'TC-001', isDemo: true }, ...s.browser.screenshots],
      },
    }));
    showToast('Captured & downloaded browser frame screenshot (DEMO).', 'teal');
  });

  root.querySelector('#br-toggle-devtools')?.addEventListener('click', () => {
    store.setState((s) => ({ ...s, browser: { ...s.browser, devToolsOpen: !s.browser.devToolsOpen } }));
  });

  root.querySelector('#br-reset-session')?.addEventListener('click', () => {
    const st = store.getState();
    if (st.serviceMode === 'live') {
      browserTransport.connectLive(st.currentRun.id, st.browser.sessionId);
      showToast('Reconnecting live browser WebSocket transport...', 'amber');
    } else {
      store.setState((s) => ({ ...s, browser: { ...s.browser, sessionId: `sess-demo-${Date.now().toString(36).slice(-4)}`, zoom: 100, viewportPreset: 'desktop' } }));
      showToast('Demonstration browser session reset.', 'teal');
    }
  });

  root.querySelector('#br-fullscreen')?.addEventListener('click', () => {
    const cur = store.getState().ui.execFullscreenPanel;
    store.updateUi({ execFullscreenPanel: cur === 'browser' ? null : 'browser' });
  });

  if (state.browser.devToolsOpen) {
    bindBrowserDevToolsEvents(root, state);
  }
}
