import { escapeHtml as esc } from './core/sanitize.js';
import { icon } from './core/icons.js';
import { renderOrchestrationGraphSvg } from './visualizations/orchestrationGraph.js';
import { renderDonutChart, renderBarChart } from './visualizations/charts.js';

export function mountLiveCommandPalette({ routes, onNavigate, onAction }) {
  if (document.getElementById('live-palette')) return { open() {}, close() {} };
  const backdrop = document.createElement('dialog');
  backdrop.id = 'live-palette';
  backdrop.className = 'live-palette-backdrop';
  let opener;
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-label', 'Command Palette');
  backdrop.innerHTML = `
    <div class="live-palette-dialog">
      <input type="search" id="live-palette-input" class="live-palette-input" placeholder="Jump to workspace, agent, or action…" autocomplete="off" />
      <div id="live-palette-list" class="live-palette-list" role="listbox"></div>
    </div>
  `;
  document.body.append(backdrop);

  const input = backdrop.querySelector('#live-palette-input');
  const list = backdrop.querySelector('#live-palette-list');
  let selectedIdx = 0;

  const actions = [
    ...routes.map((rt) => ({
      id: 'nav:' + rt.key,
      label: rt.label,
      group: rt.group,
      iconName: rt.icon,
      run: () => onNavigate(rt.key),
    })),
    { id: 'act:new', label: 'Create New Live Run', group: 'Actions', iconName: 'plus', run: () => onAction('new') },
    { id: 'act:briefing', label: 'Open Executive Briefing', group: 'Actions', iconName: 'presentation', run: () => onAction('briefing') },
    { id: 'act:theme', label: 'Toggle Obsidian Dark / Alabaster Light Theme', group: 'Actions', iconName: 'sun', run: () => onAction('theme') },
    { id: 'act:demo', label: 'Switch to Interactive Demo Studio (/)', group: 'Actions', iconName: 'sparkles', run: () => { location.href = '/'; } },
  ];

  let filtered = actions;

  function renderList() {
    const q = input.value.trim().toLowerCase();
    filtered = q ? actions.filter((a) => `${a.label} ${a.group}`.toLowerCase().includes(q)) : actions;
    selectedIdx = Math.min(selectedIdx, Math.max(0, filtered.length - 1));
    list.innerHTML = filtered.length
      ? filtered.map((item, idx) => `
          <button type="button" class="live-palette-item ${idx === selectedIdx ? 'is-selected' : ''}" data-idx="${idx}" role="option" aria-selected="${idx === selectedIdx}">
            <span style="display:inline-flex;align-items:center;gap:9px;">${icon(item.iconName, 14)}<span>${esc(item.label)}</span></span>
            <span class="kbd-chip">${esc(item.group)}</span>
          </button>
        `).join('')
      : '<div class="muted-note" style="padding:14px;text-align:center;">No matching workspaces or commands</div>';
    list.querySelectorAll('.live-palette-item').forEach((btn) => {
      btn.onclick = () => {
        const item = filtered[Number(btn.dataset.idx)];
        close();
        item?.run();
      };
    });
  }

  function open() {
    if (backdrop.open || document.querySelector('dialog:modal')) return;
    opener = document.activeElement;
    input.value = '';
    selectedIdx = 0;
    renderList();
    backdrop.showModal();
    input.focus();
  }

  function close() {
    if (!backdrop.open) return;
    backdrop.close();
    (opener?.isConnected && opener !== document.body ? opener : document.getElementById('cmd-open'))?.focus();
    opener = null;
  }

  const shortcut = (e) => (e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k';
  backdrop.addEventListener('cancel', (e) => { e.preventDefault(); close(); });
  backdrop.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.isComposing) return;
    if (e.key === 'Escape' || shortcut(e)) {
      e.preventDefault();
      if (!e.repeat) close();
    } else if (e.key === 'Tab') {
      const last = list.lastElementChild?.matches('button') ? list.lastElementChild : input;
      if ((e.shiftKey && e.target === input) || (!e.shiftKey && e.target === last)) {
        e.preventDefault();
        (e.shiftKey ? last : input).focus();
      }
    }
  });
  backdrop.addEventListener('click', (e) => { if (e.target === backdrop) close(); });
  input.addEventListener('input', () => { selectedIdx = 0; renderList(); });
  input.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); selectedIdx = (selectedIdx + 1) % Math.max(1, filtered.length); renderList(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); selectedIdx = (selectedIdx - 1 + Math.max(1, filtered.length)) % Math.max(1, filtered.length); renderList(); }
    else if (e.key === 'Enter' && filtered[selectedIdx]) { e.preventDefault(); const item = filtered[selectedIdx]; close(); item.run(); }
  });

  window.addEventListener('keydown', (e) => {
    if (shortcut(e) && !e.defaultPrevented && !e.isComposing && !document.querySelector('dialog:modal')) {
      e.preventDefault();
      if (!e.repeat) open();
    }
  });

  return { open, close };
}

export function createLivePresentation({ getRun, onNavigate }) {
  let overlay = document.getElementById('live-presentation-overlay');
  if (!overlay) {
    overlay = document.createElement('section');
    overlay.id = 'live-presentation-overlay';
    overlay.className = 'live-present-overlay';
    overlay.setAttribute('aria-label', 'Executive Presentation Mode');
    overlay.hidden = true;
    document.body.append(overlay);
  }

  let slideIdx = 0;
  let centerSnapshot = null;

  const pct = (v) => (v == null ? '—' : `${(100 * v).toFixed(1)}%`);

  function buildSlides(r) {
    const cases = r?.documents?.body?.cases || [];
    const reqs = r?.story?.body?.acceptance || [];
    const latest = r?.attempts?.at(-1);
    const counts = latest?.metrics?.counts || { passed: 0, failed: 0, skipped: 0, blocked: 0, cancelled: 0 };
    const totalTokens = (r?.usage || []).reduce((n, x) => n + (x.total || 0), 0);
    const activeMs = Object.values(r?.agents || {}).reduce((n, a) => n + (a.durationMs || 0), 0);
    const waitingSec = Math.round((r?.waiting || 0) + (r?.waiting_since ? Date.now() / 1000 - r.waiting_since : 0));
    const verifiedServices = (centerSnapshot || []).filter((x) => x.status === 'Verified').length;
    const totalServices = (centerSnapshot || []).length;

    const byAgentTokens = {};
    for (const u of r?.usage || []) {
      const k = u.agent || 'other';
      byAgentTokens[k] = (byAgentTokens[k] || 0) + (u.total || 0);
    }

    return [
      {
        kicker: '01 · Executive Overview',
        title: 'AEROTEST OPS — Six-Agent Enterprise TestOps Platform',
        body: `
          <p class="muted-note" style="font-size:15px;max-width:74ch;">
            Autonomous GenAI quality engineering built on Python, Flask, Playwright, Java Selenium/TestNG/Maven, LangGraph, and Jira/MCP —
            with mandatory human-in-the-loop governance and zero Node.js runtime requirements on managed corporate Windows laptops.
          </p>
          <div class="live-kpi-grid">
            <div class="live-kpi-tile" style="cursor:default;">
              <span class="live-kpi-label">Active Run</span>
              <span class="live-kpi-val">${esc(r?.name || 'No run selected')}</span>
              <span class="live-kpi-sub">Status: ${esc(r?.status || 'idle')}</span>
            </div>
            <div class="live-kpi-tile" style="cursor:default;">
              <span class="live-kpi-label">Designed Cases</span>
              <span class="live-kpi-val">${cases.length}</span>
              <span class="live-kpi-sub">${reqs.length} acceptance criteria · Doc Rev ${r?.documents?.revision || 0}</span>
            </div>
            <div class="live-kpi-tile" style="cursor:default;">
              <span class="live-kpi-label">Execution Attempts</span>
              <span class="live-kpi-val">${r?.attempts?.length || 0}</span>
              <span class="live-kpi-sub">Latest pass rate: ${pct(latest?.metrics?.pass_rate)}</span>
            </div>
            <div class="live-kpi-tile" style="cursor:default;">
              <span class="live-kpi-label">Measured Tokens</span>
              <span class="live-kpi-val">${totalTokens.toLocaleString()}</span>
              <span class="live-kpi-sub">Active ${(activeMs / 1000).toFixed(1)}s · Waiting ${waitingSec}s</span>
            </div>
          </div>
        `,
      },
      {
        kicker: '02 · Orchestration Architecture',
        title: 'Live Six-Agent Pipeline & Mandatory Approval Gates',
        body: `
          ${r ? `<div class="graph-live">${renderOrchestrationGraphSvg({ ...r, ui: { selectedGraphNode: 'agent04' } })}</div>` : '<div class="card-live">Create or open a live run to visualize live pipeline state.</div>'}
          <p class="muted-note">Every node reflects real SQLite-backed run state. No simulated activity is rendered in Live Mode.</p>
        `,
      },
      {
        kicker: '03 · Human Governance & Traceability',
        title: 'Revision-Locked Sign-Off Checkpoints',
        body: `
          <div class="split">
            <div class="card-live">
              <div class="card-head">
                <h2>Gate 1 · Test Design Documents</h2>
                <span class="status-pill" data-tone="${esc(r?.approvals?.documents?.status || 'idle')}">${esc(r?.approvals?.documents?.status || 'unapproved')}</span>
              </div>
              <p class="muted-note">Revision ${r?.documents?.revision || 0} · ${cases.length} test cases across ${reqs.length} requirements.</p>
              <pre>${esc(r?.documents?.hash || 'No document revision locked yet')}</pre>
            </div>
            <div class="card-live">
              <div class="card-head">
                <h2>Gate 2 · Automation Engineering</h2>
                <span class="status-pill" data-tone="${esc(r?.approvals?.automation?.status || 'idle')}">${esc(r?.approvals?.automation?.status || 'unapproved')}</span>
              </div>
              <p class="muted-note">Revision ${r?.automation?.revision || 0} · Engine: ${esc(r?.inputs?.engine || 'python')} · Controlled bindings + read-only runner.</p>
              <pre>${esc(r?.automation?.hash || 'No automation revision locked yet')}</pre>
            </div>
          </div>
        `,
      },
      {
        kicker: '04 · Execution & Quality Outcomes',
        title: 'Verified Evidence, Coverage & Defect Triage',
        body: `
          <div class="split">
            <div class="card-live">
              <div class="card-head"><h2>Latest Attempt Outcomes</h2><span class="status-pill" data-tone="${esc(latest?.status || 'idle')}">${esc(latest?.status || 'no attempt')}</span></div>
              ${latest
                ? renderDonutChart({
                    segments: [
                      { label: 'Passed', value: counts.passed || 0, color: 'var(--accent-emerald)' },
                      { label: 'Failed', value: counts.failed || 0, color: 'var(--accent-rose)' },
                      { label: 'Skipped', value: counts.skipped || 0, color: 'var(--accent-amber)' },
                      { label: 'Blocked', value: (counts.blocked || 0) + (counts.cancelled || 0), color: 'var(--text-muted)' },
                    ],
                    centerLabel: pct(latest.metrics?.pass_rate),
                    centerSub: 'PASS RATE',
                  })
                : '<p class="muted-note">No live execution attempts recorded for this run yet.</p>'}
            </div>
            <div class="card-live">
              <div class="card-head"><h2>BugHunter Findings</h2><span class="status-pill" data-tone="${(r?.defects?.length || 0) ? 'failed' : 'verified'}">${r?.defects?.length || 0} Findings</span></div>
              ${(r?.defects || []).length
                ? (r.defects.slice(0, 5).map((d) => `<div class="row" style="justify-content:space-between;border-bottom:1px solid var(--border-hairline);padding-bottom:6px;">
                    <strong>${esc(d.title)}</strong>
                    <span class="status-pill" data-tone="warning">${esc(d.category)} · ${esc(d.priority)}</span>
                  </div>`).join(''))
                : '<p class="muted-note">Zero defects recorded in the current run.</p>'}
            </div>
          </div>
        `,
      },
      {
        kicker: '05 · Token Telemetry & Enterprise Readiness',
        title: 'Measured Usage & Honest Integration Status',
        body: `
          <div class="split">
            <div class="card-live">
              <div class="card-head"><h2>Measured Token Consumption</h2><span class="status-pill" data-tone="active">${totalTokens.toLocaleString()} total</span></div>
              ${Object.keys(byAgentTokens).length
                ? renderBarChart({
                    items: Object.entries(byAgentTokens).map(([k, v]) => ({ label: k, shortLabel: k.slice(0, 8), value: v, color: 'var(--accent-teal)' })),
                    height: 185,
                  })
                : '<p class="muted-note">No provider token usage has been reported for this run yet.</p>'}
            </div>
            <div class="card-live">
              <div class="card-head">
                <h2>Integration Readiness</h2>
                <span class="status-pill" data-tone="${verifiedServices ? 'verified' : 'unconfigured'}">${totalServices ? `${verifiedServices}/${totalServices} Verified` : 'Load Center to inspect'}</span>
              </div>
              <p class="muted-note">
                Local host verification covers Python 3.12, Playwright Chromium, Java/Maven/TestNG, Allure, ExtentReports, and Log4j2.
                External cloud integrations (OpenAI, Jira, Outlook MCP, Android) remain explicitly labeled until verified against authorized corporate endpoints.
              </p>
              <div class="row">
                <button type="button" class="btn btn-sm btn-primary" data-pres-jump="center">Open Integration Center</button>
                <button type="button" class="btn btn-sm" data-pres-jump="agent04">Open Execution Studio</button>
                <button type="button" class="btn btn-sm" data-pres-jump="datasets">Test Data Agent</button>
              </div>
            </div>
          </div>
        `,
      },
    ];
  }

  function renderSlide() {
    const r = getRun();
    const slides = buildSlides(r);
    slideIdx = Math.max(0, Math.min(slideIdx, slides.length - 1));
    const s = slides[slideIdx];
    overlay.innerHTML = `
      <header class="live-present-top">
        <div class="topbar-group">
          <img src="/static/assets/branding/logo-mark.svg" alt="" width="28" height="28" />
          <strong style="font-family:var(--font-display);letter-spacing:0.08em;">AEROTEST OPS</strong>
          <span class="live-badge">LIVE EXECUTIVE BRIEFING</span>
        </div>
        <div class="topbar-group">
          <span class="kbd-chip">Slide ${slideIdx + 1} / ${slides.length}</span>
          <button type="button" class="btn btn-sm" id="live-pres-fs">${icon(document.fullscreenElement ? 'minimize' : 'maximize', 13)} Fullscreen</button>
          <button type="button" class="btn btn-sm btn-primary" id="live-pres-close">${icon('x', 13)} Exit Briefing</button>
        </div>
      </header>
      <div class="live-present-body panel-reveal">
        <div>
          <div class="live-page-kicker">${esc(s.kicker)}</div>
          <h1 style="font-size:clamp(1.6rem,2.6vw,2.3rem);margin-top:4px;">${esc(s.title)}</h1>
        </div>
        ${s.body}
      </div>
      <footer class="live-present-foot">
        <button type="button" class="btn btn-sm" id="live-pres-prev" ${slideIdx === 0 ? 'disabled' : ''}>${icon('chevronLeft', 14)} Previous</button>
        <div class="live-present-dots" role="tablist" aria-label="Briefing chapters">
          ${slides.map((_, i) => `<button type="button" class="live-present-dot ${i === slideIdx ? 'is-active' : ''}" data-slide="${i}" aria-label="Go to slide ${i + 1}"></button>`).join('')}
        </div>
        <button type="button" class="btn btn-sm btn-primary" id="live-pres-next" ${slideIdx === slides.length - 1 ? 'disabled' : ''}>Next ${icon('chevronRight', 14)}</button>
      </footer>
    `;

    overlay.querySelector('#live-pres-close').onclick = close;
    overlay.querySelector('#live-pres-fs').onclick = () => {
      if (document.fullscreenElement) document.exitFullscreen();
      else overlay.requestFullscreen?.();
    };
    overlay.querySelector('#live-pres-prev').onclick = () => { slideIdx = Math.max(0, slideIdx - 1); renderSlide(); };
    overlay.querySelector('#live-pres-next').onclick = () => { slideIdx = Math.min(slides.length - 1, slideIdx + 1); renderSlide(); };
    overlay.querySelectorAll('[data-slide]').forEach((b) => {
      b.onclick = () => { slideIdx = Number(b.dataset.slide); renderSlide(); };
    });
    overlay.querySelectorAll('[data-pres-jump]').forEach((b) => {
      b.onclick = () => { close(); onNavigate(b.dataset.presJump); };
    });
  }

  function onKey(e) {
    if (overlay.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    else if (e.key === 'ArrowRight' || e.key === ' ') { e.preventDefault(); slideIdx += 1; renderSlide(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); slideIdx -= 1; renderSlide(); }
  }

  function open(centerItems = null) {
    if (centerItems) centerSnapshot = centerItems;
    slideIdx = 0;
    overlay.hidden = false;
    renderSlide();
    window.addEventListener('keydown', onKey);
  }

  function close() {
    overlay.hidden = true;
    window.removeEventListener('keydown', onKey);
    if (document.fullscreenElement === overlay) document.exitFullscreen?.();
  }

  return { open, close, setCenterSnapshot: (items) => { centerSnapshot = items; } };
}
