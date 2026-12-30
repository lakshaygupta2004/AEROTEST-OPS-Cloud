# AEROTEST OPS — Frontend & Integration Architecture

## Enterprise data flow

The Flask blueprint registers enterprise.py behind the Live session and CSRF checks. records.py projects saved run snapshots and local profile rows, then applies exact facets, case-insensitive text, sort and paging. It scans local state in memory. This design assumes one operator and a bounded workspace. search.js uses services/liveApi.js. Legacy inline exploration stays available.

tdm.py normalizes rows with form_data.py. SQLite transactions serialize dataset family revisions. features.py associates a row digest and dataset identifier with each generated design case. execution.py snapshots approved links and bindings. A Java test uses a TestNG provider for each mapped case. Python uses pytest parameterization. The Selenium observer follows each new ChromeDriver session through its local rendezvous file.

AgentLog.java acknowledges Log4j2 events over one serialized pipe. Run JSON preserves chronological events for exports. The physical log files have their own rollover policy. Agent 05 reconciles runner output, native files and optional sources in validation.py. integrations.py handles configured MCP tools and a dedicated W3C Appium session. Neither adapter launches a provider service. See [ZIP decisions](ZIP_INTEGRATION.md).

## Implemented Live transport

Flask and Waitress host one local application. The Live module routes requests through services/liveApi.js. SSE carries run updates. Studio sessions use HTTP polling with an acknowledged frame and a latest frame per session. The browser controller and restricted diagnostic process are session-owned. Disconnecting leaves a short recovery window. The in-memory session ends after 60 idle seconds for manual processes.

The shared Playwright observer feeds the manual Chromium thread and generated Python tests. Automation consumes handover commands only at test boundaries between operations. Selenium publishes observation-only step images. Step recording writes bounded JPEG samples and DevTools metadata in the attempt folder alongside PNG captures. The database holds timestamps and file references. Commands and live frame payloads stay out of the event log. A restart drops interactive sessions and marks in-flight database work interrupted.

> See the [local backend guide](LIVE_BACKEND.md) for startup, implemented endpoints and storage. The [acceptance tracker](ACCEPTANCE_TRACKER.md) records current verification. The original frontend specifications and handoff below predate the live workspace.

## 1. Architectural Principles
1. **Zero-Build Browser-Native ES Modules:** Directly served by Python Flask 3 (`app.py` + `templates/index.html` + `static/`). Zero Node.js, npm, Vite, Webpack, TypeScript compilation, or CDN dependencies.
2. **Single Centralized Reactive Store (`static/js/core/store.js`):** One source of truth shared across Guided & Advanced UX modes, Demo & Live API modes, all 6 agents, Execution Studio, Replay, and AI Copilot.
3. **Strict Boundary Between UI and Backend:** All HTTP, SSE, and WebSocket communication is isolated in `static/js/services/` (`apiAdapter.js`, `sseClient.js`, `browserTransport.js`, `terminalTransport.js`).
4. **Defense-in-Depth Security & Privacy:**
   - All untrusted inputs (prompts, uploaded files, Jira content, terminal output, AI Copilot Markdown) pass through `escapeHtml`, `redactSecrets`, and `renderSafeMarkdown` (`static/js/core/sanitize.js`).
   - Credentials stay strictly in volatile memory (never written to `localStorage` or `sessionStorage`).
   - Non-sensitive workspace state (current run, documents, approvals, attempts, Copilot conversations) persists safely across page refreshes via `sessionStorage` (with a one-click Reset Demo Workspace button in Settings).

---

## 2. Module Topology
```text
aerotest-ops/
├── app.py                              # Minimal Flask host (/api/health, /api/diagnostics/host, 501 stubs)
├── templates/index.html                # Semantic SPA shell + #copilot-dock-host right sidecar
├── static/
│   ├── assets/branding/                # logo-mark.svg, favicon.svg
│   ├── css/                            # tokens, themes, base, layout, components, animations, features, studio
│   └── js/
│       ├── app.js                      # Shell, Topbar, Sidebar, Copilot fast-path renderer, Ctrl+K
│       ├── core/
│       │   ├── store.js                # Reactive store, session persistence, invalidateDownstream(), computeExecutionMetrics(), buildReplayFramesForAttempt()
│       │   ├── router.js               # Deterministic hash SPA router (#/overview, #/agent01..06, etc.)
│       │   ├── icons.js                # Bespoke inline SVG icon registry
│       │   ├── sanitize.js             # XSS escaping, GFM Markdown + table renderer, secret redaction
│       │   ├── validators.js           # Agent 01 Prompt Validator & intelligent URL inference
│       │   ├── timer.js                # 1 Hz workflow timer + backend timestamp reconciliation
│       │   ├── splitPane.js            # Zero-dependency vertical/horizontal drag splitter
│       │   └── utils.js                # Single-pass syntax highlighter, line diff, CSV/file downloads
│       ├── services/
│       │   ├── apiAdapter.js           # Centralized Demo vs Live API router
│       │   ├── sseClient.js            # EventSource client with exponential backoff polling fallback
│       │   ├── browserTransport.js     # WebSocket browser frame adapter + HTML5 Canvas renderer
│       │   ├── terminalTransport.js    # WebSocket terminal adapter + safe ANSI parser
│       │   ├── demoService.js          # Full interactive 6-agent demonstration engine
│       │   └── demoData.js             # Labeled demonstration seed dataset
│       ├── visualizations/
│       │   ├── launchCanvas.js         # 3-stage 3D geometric lattice canvas (DPR-capped, pause-on-hidden)
│       │   ├── orchestrationGraph.js   # Zoomable/pannable 6-agent + 2-gate SVG graph
│       │   └── charts.js               # Accessible SVG Donut, Bar, Trend & Coverage charts
│       ├── components/                 # integratedBrowser, browserDevTools, integratedTerminal, copilot, aiRepair, promptValidator, commandPalette, modal, toast, notifications
│       └── features/                   # launchGate, overview, agent01..06, approvals, traceability, tokenAnalyzer, runHistory, websitesCredentials, envDoctor, settings, presentation
├── tests/
│   ├── test_frontend_server.py         # Flask host, headers, 501 stubs & static asset tests
│   └── test_e2e_playwright.py          # Automated Python Playwright E2E + multi-viewport verification
└── verification/screenshots/           # Full-width dark, light & responsive visual captures
```

---

## 3. State Consistency & Synchronization Rules
- **Upstream → Downstream Cascade (`invalidateDownstream`):**
  - Prompt/URL/Website change → `storyInput.stale = true`, `agent01..06` marked `outdated`, Gate 1 & Gate 2 marked `outdated`.
  - Document edit → `documents.revision++`, `agent03..06` marked `outdated`, Gate 1 & Gate 2 marked `outdated`.
  - Script edit / AI Repair accept → `automation.revision++`, `agent04..06` marked `outdated`, Gate 2 marked `outdated`.
- **Attempt-Specific Replay Synchronization (`buildReplayFramesForAttempt`):** Each execution attempt carries its own `replayFrames[]`. Switching attempts immediately swaps the Replay scrubber, Browser canvas frame, DevTools highlight, and Test Queue to that exact attempt.
- **Unambiguous Metrics (`computeExecutionMetrics`):** Distinguishes `latestFull` (latest full-suite attempt) from `latest` (which may be a partial rerun such as `Rerun Failed (1/8)`) so partial reruns never masquerade as a full-suite pass rate.
- **Zero-Flicker Copilot Streaming:** `app.js` updates only `#copilot-dock-host` / `#floating-docks` + Topbar tokens when Copilot streams text, leaving `#workspace-main` untouched.
