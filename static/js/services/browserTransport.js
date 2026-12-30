/**
 * AEROTEST OPS — Modular Browser Transport & Canvas Frame Renderer
 * Prepared for Codex backend WebSocket transport (Playwright CDP screencasting,
 * Selenium screenshot streaming, and pointer/keyboard/scroll input forwarding).
 * Never uses an iframe as a universal browser substitute.
 */

import { store } from '../core/store.js';

export const VIEWPORT_PRESETS = {
  desktop: { width: 1280, height: 760, label: 'Desktop 1280×760' },
  tablet: { width: 768, height: 900, label: 'Tablet 768×900' },
  mobile: { width: 390, height: 740, label: 'Mobile 390×740' },
};

export const DEMO_DOM_TREE = [
  { id: 'dom-root', depth: 0, tag: 'main', selector: 'main#checkout-app', xpath: '//main[@id="checkout-app"]', role: 'main', attrs: 'id="checkout-app" data-env="staging"', stability: 'high', rect: { x: 26, y: 54, w: 668, h: 376 } },
  { id: 'dom-promo-input', depth: 1, tag: 'input', selector: '[data-testid="promo-code-input"]', xpath: '//input[@data-testid="promo-code-input"]', role: 'textbox (Promo Code)', attrs: 'name="promo" placeholder="SAVE20"', stability: 'high', rect: { x: 48, y: 124, w: 230, h: 38 } },
  { id: 'dom-promo-btn', depth: 1, tag: 'button', selector: '[data-testid="apply-promo-btn"]', xpath: '//button[@data-testid="apply-promo-btn"]', role: 'button ("Apply Promo")', attrs: 'type="button" data-testid="apply-promo-btn"', stability: 'high', rect: { x: 288, y: 124, w: 112, h: 38 } },
  { id: 'dom-alert', depth: 1, tag: 'div', selector: '[role="alert"][data-field="promo"]', xpath: '//div[@role="alert" and @data-field="promo"]', role: 'alert (Validation)', attrs: 'role="alert" aria-live="polite"', stability: 'high', rect: { x: 48, y: 174, w: 352, h: 36 } },
  { id: 'dom-cvv', depth: 1, tag: 'input', selector: 'input[name="card_cvv"]', xpath: '//input[@name="card_cvv"]', role: 'textbox (Security Code)', attrs: 'name="card_cvv" maxlength="4" inputmode="numeric"', stability: 'medium', rect: { x: 48, y: 264, w: 148, h: 38 } },
  { id: 'dom-total', depth: 1, tag: 'span', selector: '[data-testid="order-total-value"]', xpath: '//span[@data-testid="order-total-value"]', role: 'status (Order Total)', attrs: 'data-testid="order-total-value"', stability: 'high', rect: { x: 446, y: 162, w: 224, h: 48 } },
  { id: 'dom-submit', depth: 1, tag: 'button', selector: '[data-testid="place-order-cta"]', xpath: '//button[@data-testid="place-order-cta"]', role: 'button ("Place Order")', attrs: 'type="submit" data-testid="place-order-cta" (was #checkout-submit-primary)', stability: 'repaired', rect: { x: 446, y: 342, w: 224, h: 44 } },
];

class BrowserTransportAdapter {
  constructor() {
    this._ws = null;
  }

  /**
   * Connect to Codex WebSocket live frame transport when in Live mode.
   */
  connectLive(runId, sessionId) {
    this.disconnect();
    if (store.getState().serviceMode !== 'live') {
      store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'demo_simulated' } }));
      return;
    }
    if (typeof WebSocket === 'undefined') {
      store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'unsupported' } }));
      return;
    }
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${proto}//${window.location.host}/ws/runs/${encodeURIComponent(runId)}/browser/${encodeURIComponent(sessionId)}`;
    store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'reconnecting' } }));
    try {
      this._ws = new WebSocket(url);
      this._ws.onopen = () => {
        store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'connected' } }));
      };
      this._ws.onerror = () => {
        store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'disconnected' } }));
      };
      this._ws.onclose = () => {
        if (store.getState().serviceMode === 'live') {
          store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'disconnected' } }));
        }
      };
    } catch {
      store.setState((s) => ({ ...s, browser: { ...s.browser, transportStatus: 'disconnected' } }));
    }
  }

  disconnect() {
    if (this._ws) {
      this._ws.close();
      this._ws = null;
    }
  }

  /**
   * Maps rendered canvas mouse coordinates into logical viewport pixel coordinates
   * ready for backend Playwright/CDP mouse forwarding.
   */
  mapPointerToViewport(canvasEl, clientX, clientY, presetKey = 'desktop') {
    const rect = canvasEl.getBoundingClientRect();
    const vp = VIEWPORT_PRESETS[presetKey] || VIEWPORT_PRESETS.desktop;
    const normX = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
    const normY = Math.max(0, Math.min(1, (clientY - rect.top) / Math.max(1, rect.height)));
    return {
      x: Math.round(normX * vp.width),
      y: Math.round(normY * vp.height),
      canvasX: Math.round(normX * 720),
      canvasY: Math.round(normY * 450),
    };
  }

  forwardInput(eventPayload) {
    const state = store.getState();
    if (state.serviceMode === 'live' && this._ws && this._ws.readyState === WebSocket.OPEN) {
      this._ws.send(JSON.stringify(eventPayload));
      return { forwarded: true };
    }
    // Demo mode records manual interactions distinctly from automated ones
    const ts = new Date().toLocaleTimeString([], { hour12: false });
    store.setState((s) => ({
      ...s,
      browser: {
        ...s.browser,
        manualEvents: [
          { at: ts, kind: 'MANUAL', detail: eventPayload.summary || `${eventPayload.type} (${eventPayload.x}, ${eventPayload.y})` },
          ...s.browser.manualEvents,
        ].slice(0, 24),
      },
    }));
    return { forwarded: false, demoRecorded: true };
  }
}

export const browserTransport = new BrowserTransportAdapter();

/**
 * Renders a crisp, high-DPI demonstration browser frame on an HTML5 Canvas
 * synchronized with active test case, replay frame, theme, and highlighted DOM element.
 */
export function drawBrowserCanvasFrame(canvas, state) {
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  const W = 720;
  const H = 450;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = W * dpr;
  canvas.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const isDark = state.ui.theme === 'dark';
  const br = state.browser;
  const activeTab = br.tabs.find((t) => t.id === br.activeTabId) || br.tabs[0];
  const replayFrame = state.replay.frames[state.replay.stepIndex];
  const activeTestId = replayFrame?.testId || state.ui.agent04SelectedTestId || 'TC-001';
  const latestAttempt = state.execution.attempts[state.ui.agent04SelectedAttemptIdx || 0];
  const activeRes = latestAttempt?.results.find((r) => r.testId === activeTestId);

  // Live mode honest disconnected canvas
  if (state.serviceMode === 'live' && br.transportStatus !== 'connected') {
    ctx.fillStyle = isDark ? '#0B0E14' : '#F8FAFC';
    ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = isDark ? 'rgba(226,232,240,0.12)' : 'rgba(15,23,42,0.12)';
    ctx.strokeRect(20, 20, W - 40, H - 40);
    ctx.fillStyle = isDark ? '#F59E0B' : '#D97706';
    ctx.font = '700 14px "Cascadia Mono", Consolas, monospace';
    ctx.fillText(`LIVE BROWSER TRANSPORT · ${br.transportStatus.toUpperCase()}`, 48, 178);
    ctx.fillStyle = isDark ? '#CBD5E1' : '#334155';
    ctx.font = '500 13px "Segoe UI", sans-serif';
    ctx.fillText('Awaiting Playwright CDP screencast or Selenium frame stream from Codex backend.', 48, 210);
    ctx.fillStyle = isDark ? '#94A3B8' : '#64748B';
    ctx.font = '11.5px "Cascadia Mono", Consolas, monospace';
    ctx.fillText(`WebSocket Contract: ws://<host>/ws/runs/${state.currentRun.id}/browser/${br.sessionId}`, 48, 240);
    ctx.fillText('Switch to Demonstration Mode in Settings to inspect synchronized sample browser frames.', 48, 266);
    return;
  }

  // Background
  ctx.fillStyle = isDark ? '#0D1119' : '#F9F9F6';
  ctx.fillRect(0, 0, W, H);

  // Simulated Target Site Top Nav
  ctx.fillStyle = isDark ? '#141A26' : '#FFFFFF';
  ctx.fillRect(0, 0, W, 44);
  ctx.fillStyle = isDark ? 'rgba(226,232,240,0.08)' : 'rgba(15,23,42,0.08)';
  ctx.fillRect(0, 44, W, 1);

  ctx.fillStyle = '#14B8A6';
  ctx.beginPath(); ctx.arc(28, 22, 7, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = isDark ? '#F1F5F9' : '#0F172A';
  ctx.font = '700 13px "Segoe UI", sans-serif';
  ctx.fillText('ShopStream Checkout', 44, 26);

  // Explicit DEMO STREAM watermark pill (top right of rendered page)
  ctx.fillStyle = 'rgba(245, 158, 11, 0.16)';
  ctx.fillRect(W - 216, 10, 200, 24);
  ctx.strokeStyle = 'rgba(245, 158, 11, 0.5)';
  ctx.strokeRect(W - 216, 10, 200, 24);
  ctx.fillStyle = '#F59E0B';
  ctx.font = '700 10px "Cascadia Mono", Consolas, monospace';
  ctx.fillText('DEMO BROWSER FRAME STREAM', W - 204, 25);

  // Left Checkout Form Card
  ctx.fillStyle = isDark ? '#131823' : '#FFFFFF';
  ctx.fillRect(26, 62, 392, 356);
  ctx.strokeStyle = isDark ? 'rgba(226,232,240,0.1)' : 'rgba(15,23,42,0.12)';
  ctx.strokeRect(26, 62, 392, 356);

  ctx.fillStyle = isDark ? '#F1F5F9' : '#0F172A';
  ctx.font = '600 14px "Segoe UI", sans-serif';
  ctx.fillText('1. Promotional Discount & Payment', 48, 94);

  // Promo Input
  ctx.fillStyle = isDark ? '#0B0E14' : '#F3F4F6';
  ctx.fillRect(48, 124, 230, 38);
  ctx.strokeStyle = isDark ? 'rgba(226,232,240,0.16)' : 'rgba(15,23,42,0.18)';
  ctx.strokeRect(48, 124, 230, 38);
  ctx.fillStyle = isDark ? '#E2E8F0' : '#1E293B';
  ctx.font = '12px "Cascadia Mono", Consolas, monospace';
  const promoVal = activeTestId === 'TC-004' ? 'WINTER2024' : 'SAVE20';
  ctx.fillText(promoVal, 60, 147);

  // Apply Button
  ctx.fillStyle = '#14B8A6';
  ctx.fillRect(288, 124, 112, 38);
  ctx.fillStyle = '#041311';
  ctx.font = '700 11.5px "Segoe UI", sans-serif';
  ctx.fillText('Apply Promo', 310, 147);

  // Status / Alert Banner
  const isNegPromo = activeTestId === 'TC-004';
  const isFail = activeRes?.status === 'failed' || replayFrame?.status === 'failed';
  ctx.fillStyle = isNegPromo
    ? 'rgba(99, 102, 241, 0.16)'
    : isFail
      ? 'rgba(244, 63, 94, 0.16)'
      : 'rgba(16, 185, 129, 0.16)';
  ctx.fillRect(48, 174, 352, 36);
  ctx.strokeStyle = isNegPromo ? '#6366F1' : isFail ? '#F43F5E' : '#10B981';
  ctx.strokeRect(48, 174, 352, 36);
  ctx.fillStyle = isNegPromo ? '#818CF8' : isFail ? '#FB7185' : '#34D399';
  ctx.font = '600 11px "Cascadia Mono", Consolas, monospace';
  ctx.fillText(
    isNegPromo
      ? 'HTTP 422: Promo code has expired (Negative PASS)'
      : isFail
        ? 'TIMEOUT: #checkout-submit-primary / HTTP 503'
        : 'Promo SAVE20 active (-20% discount verified)',
    58,
    196
  );

  // CVV Input
  ctx.fillStyle = isDark ? '#94A3B8' : '#475569';
  ctx.font = '600 11px "Segoe UI", sans-serif';
  ctx.fillText('Card Security Code (CVV)', 48, 250);
  ctx.fillStyle = isDark ? '#0B0E14' : '#F3F4F6';
  ctx.fillRect(48, 264, 148, 38);
  ctx.strokeStyle = activeTestId === 'TC-005' ? '#6366F1' : (isDark ? 'rgba(226,232,240,0.16)' : 'rgba(15,23,42,0.18)');
  ctx.strokeRect(48, 264, 148, 38);
  ctx.fillStyle = isDark ? '#E2E8F0' : '#1E293B';
  ctx.font = '12px "Cascadia Mono", Consolas, monospace';
  ctx.fillText(activeTestId === 'TC-005' ? '12  (Rejected)' : '442', 60, 287);

  // Right Order Summary Card
  ctx.fillStyle = isDark ? '#131823' : '#FFFFFF';
  ctx.fillRect(432, 62, 262, 356);
  ctx.strokeStyle = isDark ? 'rgba(226,232,240,0.1)' : 'rgba(15,23,42,0.12)';
  ctx.strokeRect(432, 62, 262, 356);

  ctx.fillStyle = isDark ? '#F1F5F9' : '#0F172A';
  ctx.font = '600 13.5px "Segoe UI", sans-serif';
  ctx.fillText('Order Summary', 450, 94);

  ctx.fillStyle = isDark ? '#94A3B8' : '#475569';
  ctx.font = '12px "Segoe UI", sans-serif';
  ctx.fillText('Subtotal (1 item)', 450, 130);
  ctx.fillText('$200.00', 612, 130);

  ctx.fillStyle = isDark ? '#F8FAFC' : '#0F172A';
  ctx.font = '700 22px "Segoe UI", sans-serif';
  ctx.fillText(isNegPromo ? '$200.00' : '$160.00', 450, 196);
  ctx.fillStyle = isDark ? '#94A3B8' : '#64748B';
  ctx.font = '10.5px "Cascadia Mono", Consolas, monospace';
  ctx.fillText(`URL: ${(activeTab?.url || '').slice(0, 34)}`, 450, 232);
  ctx.fillText(`Mode: ${br.interactionMode.toUpperCase()} · ${br.viewportPreset.toUpperCase()}`, 450, 252);
  ctx.fillText(`Test: ${activeTestId} · Step #${state.replay.stepIndex + 1}`, 450, 272);

  // Place Order CTA
  ctx.fillStyle = isFail ? '#E11D48' : '#4F46E5';
  ctx.fillRect(446, 342, 224, 44);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '700 13px "Segoe UI", sans-serif';
  ctx.fillText(isFail ? 'Place Order · Stalled (503)' : 'Place Order · $160.00', 476, 369);

  // Highlight selected DevTools DOM element overlay
  const selDom = DEMO_DOM_TREE.find((n) => n.selector === br.highlightedSelector || n.id === br.selectedDomNodeId);
  if (selDom && selDom.rect) {
    const r = selDom.rect;
    ctx.save();
    ctx.strokeStyle = '#F59E0B';
    ctx.lineWidth = 2;
    ctx.setLineDash([5, 3]);
    ctx.strokeRect(r.x - 2, r.y - 2, r.w + 4, r.h + 4);
    ctx.fillStyle = 'rgba(245, 158, 11, 0.92)';
    const tagW = Math.min(260, selDom.selector.length * 6.5 + 14);
    ctx.fillRect(r.x - 2, Math.max(4, r.y - 20), tagW, 18);
    ctx.fillStyle = '#090B10';
    ctx.font = '700 10px "Cascadia Mono", Consolas, monospace';
    ctx.fillText(selDom.selector.slice(0, 36), r.x + 4, Math.max(16, r.y - 7));
    ctx.restore();
  }

  // Bottom synchronized telemetry strip inside canvas
  ctx.fillStyle = isDark ? 'rgba(9,11,16,0.9)' : 'rgba(241,245,249,0.94)';
  ctx.fillRect(0, H - 24, W, 24);
  ctx.fillStyle = isDark ? '#94A3B8' : '#475569';
  ctx.font = '10px "Cascadia Mono", Consolas, monospace';
  ctx.fillText(
    `FRAME SYNC · ${replayFrame ? `${replayFrame.phase}: ${replayFrame.action}` : 'Idle'} · Session ${br.sessionId}`,
    12,
    H - 8
  );
}
