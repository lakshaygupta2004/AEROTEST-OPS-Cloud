# AEROTEST OPS — Complete Backend API, SSE & WebSocket Contract

## Current route authority

Use [the Live inventory](FINAL_UI_HANDOFF.md) and the handlers in backend/api.py, backend/enterprise.py, backend/studio.py and backend/center.py for the implemented contract. Older target examples below describe design intent where they differ from these handlers. Live uses HTTP and SSE. WebSocket examples are proposals only.

GET /api/integration-center returns items. Each has id, label, settings (names only), missing, dependencies, configuration, status, capabilities, detail, permissions, checked, verified and cache_state. Times are epoch seconds or null. cache_state is untested (no attempt this process), cached (latest attempt matches configuration/dependencies, not necessarily successful), or stale (configuration/dependencies changed; old result invalidated and timestamps cleared). GET does not advance timestamps and there is no time-based expiry. checked records the latest POST attempt; verified is populated only for a latest Verified result. Connected means scoped discovery/read success, not OpenAI inference, Jira writes or delivery acceptance. Failed retests clear previous verification. Private configuration fingerprints are never returned. POST /api/integration-center/{id} with an empty JSON object and session CSRF header runs one probe and returns the updated item. Unknown IDs return 404 and overlapping tests return 409. Inspect status even on HTTP 200. GET /api/diagnostics/host and /api/integrations/status inspect the local installation only. Validation now includes a reasons map keyed by source. Completed report generation records report_generation_ms.

## Gate 1 coverage and deployment boundary (audit remediation)

A design may only be saved/approved when every current acceptance criterion has at least one case with an exact requirement reference. Duplicate cases for a covered criterion cannot compensate for another being absent. This version has no exclusion/waiver path: add a case, or revise the upstream story and review downstream revisions again. Gate 1 lists uncovered criteria; old incomplete documents are not grandfathered into execution. Existing records are not rewritten.

Health reports `deployment.mode=single_operator_loopback`, `account_authentication=false` and `multi_user=false`. Unsupported `AEROTEST_DEPLOYMENT_MODE` or a non-loopback `AEROTEST_HOST` is rejected before application storage initialization. Local session/CSRF protection is not a login. Do not proxy the host to other users.

## Defect review fields

On `PATCH R/defects/{id}`, optional `priority` and `severity` must be JSON strings exactly equal to `P0`–`P4` and `S1`–`S5`, respectively. Omitted fields retain their previous values. Null, boolean, numeric, composite and unrecognized string values return HTTP 400 without updating the defect or emitting a service incident. Genuine unexpected internal errors continue through the correlated, sanitized 500 handler.

## Failure diagnostics

Pipeline failures retain a human-readable `run.error` plus `run.error_details`. The same sanitized diagnostic is attached to the incident, failure event and Log4j record with a shared correlation ID. Fields include timestamp, agent, run, attempt when available, exception_class, code, safe missing_key/missing_field, source (module/line), stack locations and suggested_recovery. Diagnostics deliberately exclude raw exception arguments, source lines, local variables, request bodies and provider responses. Unknown messages use curated guidance instead of echoing sensitive text. Starting a new attempt or invalidating upstream inputs clears the current error details while preserving incident history.

Unexpected internal failures (including unhandled `KeyError`, `TypeError` and `ValueError`) return HTTP 500 with `SERVICE_ERROR`, a safe message and `diagnostic`, and write a correlated failure log without changing run status. Malformed structured model responses return HTTP 502 (not user-input HTTP 400); reported token usage is persisted before rejecting the response. Neither failure advances an approval or marks generation successful.

## Enterprise Live endpoints

All paths below are relative to /api. Use the existing local session and X-CSRF-Token on writes including search. R means runs/{run_id}. T means R/tools. The following contract extends the earlier route list.

| Method and path | Inputs and output |
|---|---|
| POST records or records/export | JSON kind Cases, Results, Defects, Reports, Requirements, Scenarios, Datasets, Support, Logs, Runs, Activity or Trends. Optional id, run, attempt, search, from and until in epoch seconds, Status, Priority, Severity, Type, Suite, Outcome, Browser, Engine, Website, Jira, Owner, Agent and Level. sort defaults to at, order defaults to desc, page starts at 1, limit defaults to 25 and caps at 100. Returns rows, total, facets and kinds. Export returns the entire filtered JSON array. |
| GET or POST presets | POST name, kind search or execution and filters object, or delete true. Returns presets. |
| GET datasets, datasets/usage or datasets/{id}/{fmt} | Library, dependencies and attempt uses, or json, csv, xls or xlsx download. POST datasets/parse accepts multipart file. |
| POST T/dataset/create | Name, environment, type and rows with `value` or `inputs` and `expected`, or mode, count, expected, start, seed and optional selector. Supply parent to fork a version. |
| POST T/dataset/approve, apply or delete | id plus dataset hash and confirmed for approval. Apply takes case and current document hash. Delete removes the library entry. |
| POST T/ticket | title, owner, priority, severity, status and note. Updates use id and version. Optional case, defect, attempt and frame link local evidence. |
| POST T/verify | attempt selects the existing report. See validation.checks and discrepancies on that attempt. |
| GET R/logs/{agent} or logs/archives.zip | Agent, combined or error stream for the run. The archive covers the whole local workspace. Expired attempt evidence and report routes return 410. |
| POST T/probe, preview, draft, mail or queue | Preview requires `action` (`draft`, `mail`, `queue`) and `kind`. Report accepts `attachment` (`none`, `validation`, `extent`); only queue accepts and requires a future Summary `sendAt` ending in Z. Confirm on the matching endpoint with exactly `kind`, `id`, `confirmed:true` after probing that capability. A missing action is invalid; legacy, expired, changed or wrong-operation previews cannot authorize a write. |
| POST T/devices or mobile | Discovery uses ADB. For immediate checks use operation, title, optional content or activity, and confirmed true. |
| POST T/schedule | Send `{review:true, operation:"present"\|"absent"\|"unique", title, content?, capture?}`. This does not schedule or contact a device. Display the returned run’s `notification_review.assertion`, `endpoint`, `scope.device` (endpoint/session fingerprint), and `scope.app`. On human approval send only `{operation:"confirm", id:notification_review.id, confirmed:true}`. Review IDs are run-specific and single-use. Invalid configuration: 503; stale review: 409. Execution consumes the schedule and records unavailable without device access for missing, legacy or mismatched scope. `{operation:"cancel"}` clears both pending states without target configuration. |

Dataset creation accepts legacy `{"value":"","expected":"Rejected"}` or structured `{"inputs":{"quantity":2,"note":""},"expected":"Accepted"}` rows. Use one format per version (1–30 rows) and the same 1–18 non-sensitive HTML field IDs across structured rows. Every reviewed ID must be filled exactly once. Vault login is separate from synthetic dataset actions. Strings, finite numbers and booleans retain their JSON types; browser fills use literal text. Structured versions require approval by ID and content hash. Apply includes `id`, `dataset_hash`, `version`, `case` and the current document `hash`; both pipeline gates still require review. For tabular exchange the `inputs` column holds a JSON object.

Tool actions return updated run state. A stale approval, duplicate delivery or unrelated revision can produce a conflict. Never retry external actions automatically.

## Implemented local Studio API

GET /api/runs/{rid}/attempts/{aid}/evidence/{test} prefers the last step PNG and falls back to a sample when no step image exists. Use ?frame={name} to fetch a particular image or ?frame={name}&diagnostics=1 for its recorded metadata when available. Unknown frames return 404.

Bootstrap GET /api/session first. Send the session cookie and X-CSRF-Token for writes. Requests use JSON. These are the current endpoints. WebSocket routes in the design sections remain aspirational.

| Method and path | Actual behavior |
|---|---|
| GET /api/studio/runs/{rid} | List sessions owned by this browser |
| POST /api/studio/runs/{rid} | Create kind browser on a confirmed target or kind terminal with an allowed command. Returns 201 and id |
| GET /api/studio/{id}?ack={seq} | Retrieve status, outstanding frame, event metadata, lines and exit code. Acknowledge only after decoding. Reuse the cursor after a disconnect |
| POST /api/studio/{id}/control | op observe, interactive, inspect, click, wheel, key, home, reload, back, forward, new, next, close, resize, stdin or stop. Restrictions depend on session kind |
| GET /api/runs/{rid}/attempts/{aid}/evidence/{test}?frame={name}&diagnostics=1 | Recorded metadata for sampled frames. Omit diagnostics for the image |
| POST /api/helpdesk/chat | With stream true the provider response is streamed, checked completed lines appear as copilot.preview run events and the final validated response returns as JSON |

Terminal commands are python diagnostics, python --version, java -version, javac -version and mvn --version. Only the first accepts diagnostic lines. Browser clicks and inspection take x and y, wheel takes delta, keyboard takes key, browser resize takes width and height, console resize takes cols and rows, stdin takes line. Manual navigation keys and synthetic digits only. Recorded Playwright runs reject keystrokes. Selenium accepts the limited key set during handover. A pending handover command returns 409 on conflicting input. Selenium uses a loopback CDP attachment to ChromeDriver. Both automated engines accept handover at step boundaries. Terminal resize reaches the diagnostic line reader. POST /api/runs/{rid}/defects/reconcile takes an id and checks for one matching reserved Jira label without creating another issue.

> See the [local backend guide](LIVE_BACKEND.md) for startup, implemented endpoints and storage. The [acceptance tracker](ACCEPTANCE_TRACKER.md) records current verification. The original frontend specifications and handoff below predate the live workspace.

All frontend requests flow exclusively through:
- `static/js/services/apiAdapter.js` (REST calls)
- `static/js/services/sseClient.js` (Server-Sent Events + polling fallback)
- `static/js/services/browserTransport.js` (WebSocket browser frames + input forwarding)
- `static/js/services/terminalTransport.js` (WebSocket authorized terminal streaming)

Currently `app.py` implements `GET /`, `GET /favicon.ico`, `GET /api/health`, `GET /api/diagnostics/host`, and returns `HTTP 501 NOT_IMPLEMENTED` for all other `/api/*` paths.

---

## 1. REST Endpoints & Schemas

### Health & Host Diagnostics (Implemented in `app.py`)
- **`GET /api/health`** → `200 OK`
  ```json
  { "status": "frontend_host_ready", "backend_implemented": false, "mode_recommended": "demo", "timestamp": "ISO8601", "host": { "python_version": "3.12.10", "platform": "Windows", "flask_host": true } }
  ```
  *Codex:* Flip `"backend_implemented": true` and `"mode_recommended": "live"` once core endpoints are operational.
- **`GET /api/diagnostics/host`** → `200 OK`
  `{ "source": "live_host_probe", "timestamp": "ISO8601", "checks": [{ "id": "python", "label": "Python Runtime", "status": "ok|missing|unconfigured|unavailable", "detail": "...", "measured": true }] }`
- **`GET /api/integrations/status`** returns local host diagnostics. Use the Integration Center for actual connection tests.

### Websites, Vaulted Credentials & Jira *(Pending Codex)*
- **`GET /api/websites`**, **`POST /api/websites`**, **`PUT /api/websites/{id}`**, **`DELETE /api/websites/{id}`**
  - Payload: `{ name, environment, url, auth_profile_id, default_browser, default_engine }`
- **`GET /api/credentials`**, **`POST /api/credentials`**, **`DELETE /api/credentials/{id}`**
  - Request: `{ name, website_id, type, reference_key, username, secret_value }`
  - Response: **MUST return `secret_masked` only** (never echo raw `secret_value`). Encrypt at rest or resolve via OS keyring / `.env`.
- **`POST /api/integrations/jira/test`** → `{ base_url }` → `{ ok, account_email, error? }`
- **`GET /api/integrations/jira/projects`** → `{ projects: [{ key, name }] }`
- **`GET /api/integrations/jira/stories?project={key}&q={keySubstring}`** → `{ stories: [{ key, project_key }] }`. The picker lists only `JIRA_PROJECT`; it does not request story text.
- Save the Jira source inputs, then **`POST /api/runs/{run_id}/jira/source-preview`** → `{ scope, revision }` (metadata only). **`POST /api/runs/{run_id}/jira/authorize`** requires `{ revision, data_owner_confirmed: true, provider_sharing: true }` and returns the sanitized `{ preview, content_hash }` without calling AI. Later import and transmission recheck the issue version, authorized fields, content hash and model destination. Saving inputs clears consent; `POST jira/revoke` withdraws it and invalidates dependent approvals. Runs containing mixed Jira source history cannot share that history with AI; use a new run. `data_owner_confirmed` is the single operator’s explicit attestation of data-owner authority, not identity verification or a separate owner’s approval. The grant covers derived material in this run only. Agent 06, Copilot and Repair use the granted primary model, endpoint and organization/project scope, never the fast model. A changed scope requires a fresh preview and authorization; changing to manual inputs does not clear Jira lineage.

### Runs, Pipeline & Individual Agent Execution *(Pending Codex)*
- **`GET /api/runs`** → List Run History summaries.
- **`POST /api/runs`** → `{ name, website_id, source_mode }` → `201 Created` `{ run_id, status, created_at }`
- **`GET /api/runs/{run_id}/status`** → Full state snapshot (used for initial load & SSE polling fallback).
- **`POST /api/runs/{run_id}/pipeline/run`** → Starts LangGraph pipeline; **must pause at Gate 1 (`approval.required`) and Gate 2 (`approval.required`)**.
- **`POST /api/runs/{run_id}/agents/{agent_id}/run`** → Runs one eligible agent (`agent01`..`agent06`). Returns **`409 CONFLICT`** if upstream agents are incomplete/outdated or required Gate 1/2 approvals do not match current revisions.
- **`POST /api/runs/{run_id}/cancel`** → Cancels active agent or browser runner cleanly.
- **`POST /api/runs/{run_id}/resume`** → Resumes paused checkpoint.
- **`POST /api/prompt/validate`** → Server-side backup validation for secret scanning & target URL checks.

### Documents (Agent 02) & Gate 1 Approval *(Pending Codex)*
- **`POST /api/runs/{run_id}/documents/import`** → Multipart upload (`.json`, `.csv`, `.xls`, `.xlsx`) parsed with Python `csv`/`json`/`openpyxl`.
- **`PATCH /api/runs/{run_id}/documents`** → Saves edited requirements/scenarios/test cases, increments `documents.revision`, marks `agent03..06` and Gate 1/2 approvals `outdated`.
- **`GET /api/runs/{run_id}/documents/export?format=csv|json|xlsx`** → File download.
- **`POST /api/runs/{run_id}/approvals/documents`** → `{ action: "approved"|"rejected", revision: int, reason: str }`

### Automation Studio (Agent 03) & Gate 2 Approval *(Pending Codex)*
- **`PATCH /api/runs/{run_id}/automation/files/{file_id}`** → Updates file content, increments `automation.revision`, marks `agent04..06` and Gate 2 approval `outdated`.
- **`POST /api/runs/{run_id}/automation/validate`** → Runs `py_compile`/`ruff` or `mvn test-compile`.
- **`GET /api/runs/{run_id}/automation/download.zip`** → Streams generated project ZIP archive. An owner-scoped project additionally requires the approved current Gate 2 revision and unchanged host policy. Its read-only `owner-scope.json` is part of the reviewed revision; neither a login credential nor a session cookie is exported.
- **Owner-scoped bindings:** `click_popup`, `frame_expect_text`, `click_dismiss` and `vault_login` extend `click`, `fill`, and `expect_text`. `vault_login` requires `value: "-"`, the matching `inputs.website_id`, a site-bound host-configured reference and both revision approvals. See [owner scope and limits](LIVE_BACKEND.md#owner-approved-multi-page-synthetic-site).
- **`POST /api/runs/{run_id}/approvals/automation`** → `{ action: "approved"|"rejected", revision: int, reason: str }`

### Execution (Agent 04), Reports (Agent 05), BugHunter (Agent 06) & Tokens *(Pending Codex)*
- **`PUT /api/runs/{run_id}/execution/config`** → Persists engine, browser, headed/headless, suite, technique, priority, severity, selected test IDs, timeouts, retries, trace/video, popup policy, credential profile.
- **`POST /api/runs/{run_id}/execution/rerun`** requires explicit `scope`: `all`, `filtered` (current filters), `selected` (nonempty unique `test_ids`), `failed`, `skipped`, or `unfinished`. Outcome scopes use the latest same-revision attempt; optionally pin `attempt` to its ID. Zero matches never fall back to all. All reruns still require both current gate approvals.
- `skipped` is a native runner outcome: a reviewed `bindings.json` case with optional `only_browsers` does not apply on the configured browser. `unfinished` selects only previously selected cases without final runner outcomes from a blocked (runner/precondition error), cancelled (operator stop), or interrupted (host restart) attempt. `not_run` means no recorded final outcome, not proof that no action occurred. Unselected tests do not become skips. Review possible side effects before retrying.
- Java BDD opt-in is an upstream input (`engine: "java", java_bdd: true`); default Java mode remains TestNG. Locked generated feature files and step definitions execute through Cucumber, one scenario per selected TestNG case. Only validated bindings can be edited; generation and Gate 2 approval cover all source files.
- **`GET /api/runs/{run_id}/attempts/{attempt_id}/evidence/{test_id}`** → Real PNG screenshot, Playwright trace, or video URL.
- **`GET /api/runs/{run_id}/reports/{log|extent|allure|bundle.zip}?attempt={attempt_id}`** → Verifies the finalized attempt before serving the execution log, native ExtentReports v5 HTML, single-file Allure 2 HTML, or the complete portable ZIP. Use the ZIP for offline Spark assets. Native preview accepts `preview=1`. Unknown report → 404; expired → 410; unsealed, altered or incomplete archive → 409 (generation failure at stage 05 → 503). New artifacts are staged at stage 05 and sealed after the terminal stage 06 log; rerunning reporting on a sealed attempt is rejected. Historical files are not silently resealed. The ZIP carries `manifest.json`, native raw sources, all Spark assets, tracked images/JSON and the correlated `agents.log`. Hashes verify equality to a trusted reference, not identity or execution provenance.
- **`PATCH /api/runs/{run_id}/defects/{defect_id}`** → Updates human triage classification.
- **`POST /api/runs/{run_id}/defects/jira-preview`** → `{ defect_ids: [...] }` returns `{ revision, findings }` including exact issue payloads, captured destination, source links and attempt IDs. After human review **`POST /api/runs/{run_id}/defects/jira-submit`** requires `{ defect_ids, revision, human_confirmed: true }`. Missing confirmation → 400; stale preview, duplicate, legacy or unrelated finding → 409. No live mapping is inferred from current inputs. A pending reservation blocks retries; `defects/reconcile` reads the captured destination and requires one matching issue with the confirmed evidence and link. Nonmatching or legacy reservations require manual review.
- **`POST /api/runs/{run_id}/repairs/propose`** → For the current automation hash, consider the first failed indexed action in plan order with a unique approved source and enabled, unique, same-role/type observed alternatives. Send only the failed step (including expected text for assertions) and candidate selectors, not the full plan or diagnostics. A valid replacement creates one pending diff without changing automation or executing tests. No eligible step or an explicit two-null model abstention returns `422` without a proposal; an incompatible pair returns `400`.
- **`POST /api/runs/{run_id}/repairs/{repair_id}`** → `{ decision: "accepted"|"rejected" }` → Accepting applies locator patch, bumps `automation.revision`, and sets Gate 2 approval to `outdated`.
- **`GET /api/runs/{run_id}/tokens`** → Measured prompt/completion token usage by agent, model, suite, retry, repair, and per-conversation Copilot spend.
- **`POST /api/helpdesk/chat`** (or `POST /api/copilot/conversations/{conv_id}/messages`) → `{ run_id, mode: "project"|"run"|"general", context_chips: [], attachments: [], message }` → Returns grounded reply `{ content, model, tokens_used, actions: [{ label, type, target }] }`.

---

## 2. Server-Sent Events (SSE) Contract
- **Endpoint:** `GET /api/runs/{run_id}/events` (`Content-Type: text/event-stream`)
- **Events:** `run.created`, `run.started`, `run.completed`, `run.failed`, `run.cancelled`, `agent.started`, `agent.progress`, `agent.completed`, `agent.failed`, `artifact.created`, `artifact.updated`, `approval.required`, `approval.resolved`, `execution.started`, `execution.step`, `execution.screenshot`, `execution.test_result`, `execution.completed`, `repair.detected`, `repair.proposed`, `repair.completed`, `tokens.updated`, `report.generated`, `defect.detected`, `log.appended`.

---

## 3. WebSocket Streaming Contracts

### Integrated Browser Transport (`browserTransport.js`)
- **Endpoint:** `ws://<host>/ws/runs/{run_id}/browser/{session_id}`
- **Server → Client:** `browser.frame` (`{ format, base64, timestamp, width, height, url, active_tab_id }`), `browser.tabs`, `browser.dom_snapshot`, `browser.console`, `browser.network`.
- **Client → Server (Interactive mode only when idle/paused):** `pointer.click`, `pointer.move`, `keyboard.press`, `wheel.scroll`, `navigation.goto|back|forward|reload|stop`, `viewport.resize`, `tab.create|select|close`.

### Integrated Terminal Transport (`terminalTransport.js`)
- **Endpoint:** `ws://<host>/ws/runs/{run_id}/terminal/{session_id}` *(Local-session-authorized only; never expose unauthenticated shell!)*
- **Server → Client:** `terminal.output` (`{ ansi, timestamp, stream }`), `terminal.status` (`{ status, exit_code }`).
- **Client → Server:** `terminal.input` (`{ data }`), `terminal.resize` (`{ cols, rows }`), `terminal.interrupt`.

### Standard Error Payload
```json
{ "error": "PREREQUISITE_NOT_MET", "message": "Human Approval Gate 2 is required for Automation Revision 3.", "details": { "required_revision": 3, "approved_revision": 2 } }
```
