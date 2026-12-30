# AGENTS.md — Permanent Engineering Rules for AEROTEST OPS (Frontend + Codex Backend)

## 1. Hard Technology Constraints (Never Violate)
- **Zero Node.js / npm / Build Step:** Do not introduce Node.js, npm, npx, Yarn, pnpm, Vite, Webpack, React, Next.js, or TypeScript compilation. Serve browser-native HTML5, CSS3, and ES modules directly from Flask (`app.py`).
- **Zero Production CDN Dependencies:** All runtime styles, scripts, icons, visualizations, and fonts must work locally without internet CDNs.
- **Python Runtime:** Use the isolated **Python 3.12** virtual environment (`.\.venv\Scripts\python.exe`) for running Flask, Playwright, and backend tests. Do not modify global Python installations.

## 2. Frontend-Backend Integration Boundaries
- **Single API Surface:** All frontend HTTP, SSE, and WebSocket calls live exclusively in `static/js/services/` (`apiAdapter.js`, `sseClient.js`, `browserTransport.js`, `terminalTransport.js`). Never scatter `fetch()` or `WebSocket` calls inside feature UI views.
- **Preserve Existing UI:** Codex must wire backend endpoints matching `API_CONTRACT.md` without rebuilding or degrading the completed frontend design, themes, or Execution Studio layout.
- **Honest Mode Separation:** Never mix demonstration fixtures into Live API runs. Never label custom HTML as genuine ExtentReports or Allure binaries. Never claim browser/terminal streaming or Jira uploads succeeded unless confirmed by real backend execution.

## 3. Security, Privacy & Governance Invariants
- **Zero Persisted Secrets:** Passwords, API keys, Jira tokens, and cookies must NEVER be stored in `localStorage`, `sessionStorage`, frontend source code, logs, terminal output, screenshots, or AI Copilot prompts.
- **Prompt Validator Scope:** Keep Prompt Validator automatically active **only** in Agent 01 (`state.ui.route === 'agent01'`).
- **Authorized Local Shell Only:** Never expose an unauthenticated or remotely accessible terminal WebSocket endpoint.
- **Revision-Locked Human Approvals:** Editing documents (Gate 1), editing automation scripts (Gate 2), accepting an AI Repair patch, or modifying upstream story/website inputs MUST cascade `outdated` status downstream and require explicit human re-approval.
- **Negative Test Semantics & Zero-Match Guard:** Negative tests PASS when invalid inputs are rejected as expected. Zero matched tests under active filters MUST block execution cleanly rather than silently running the full suite.
- **No Unapproved Actions from Copilot:** AEROTEST AI Copilot is separate from the six-agent pipeline and must never bypass human approvals, auto-execute commands, or submit Jira tickets without explicit user confirmation.
