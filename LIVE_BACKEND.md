# Local backend engineering guide

Use the [acceptance tracker](ACCEPTANCE_TRACKER.md) for verified results. Earlier handoff documents describe the original frontend and target contracts. The live workspace is under development.

## Studio and upgrades

See [walkthrough](DEMO_WALKTHROUGH.md), [installation and rollback](COMPANY_LAPTOP_SETUP.md) and [access controls](ENTERPRISE_PROVISIONING.md). Generated projects incorporate the current templates and dependency manifest. Regenerate older automation and explicitly approve the new revision before running. The application refuses template mismatches.

The optional local console runs fixed diagnostic processes with separate output and error pipes. Resize changes the display and sends dimensions to the Python line reader. Agent 04 streams manual Chromium, Playwright and Selenium Chrome frames. Select the automation session to request interactive control. Return to Observe within 90 seconds or the test can time out. A handover is flagged in the attempt. In steps mode up to 600 additional samples or about 32 MiB are retained per attempt alongside step PNGs. Selenium needs a matching local driver with loopback CDP access. The observer attaches before target navigation. During driver startup and between tests there may be no active page. The HTML report bundle includes available logs, evidence and report assets.

## Owner-approved multi-page synthetic site

Do not enable this for production sites. With no `AEROTEST_OWNER_SCOPES`, the exact `AEROTEST_TARGETS` URL is the only GET allowed and HTTP redirects are denied. A site owner may additionally configure an exact loopback entry (literal `127.0.0.1`, dedicated port 1024–65535, no query/fragment). Bind only a dedicated synthetic fixture to that port. Confirm the website in the run. Example host setting (single-line JSON):

```json
{"http://127.0.0.1:8765/start":{"routes":[{"path":"/start","method":"GET","resource":"document"},{"path":"/home","method":"GET","resource":"document"},{"path":"/app.js","method":"GET","resource":"script"},{"path":"/status","method":"GET","resource":"fetch"}]}}
```

The host must also list that exact entry in `AEROTEST_TARGETS`. Review `owner-scope.json` at Gate 2. Changing it requires regeneration and reapproval. Scoped Chromium uses a loopback relay with offline browser routing; no browser headers or payloads are forwarded. Only exact routes, supported MIME types and responses up to 1 MiB are served. Document redirects must have an approved absolute-path destination on the same origin and become fresh browser navigations. No external origins, query strings, sockets, service workers, inline scripts, generic form submissions, wildcard paths or request bodies. Discovery reads only approved public documents (GET, scripts disabled). Use unique, stable IDs across the fixture. Manual Studio stays exact-target only; scoped runs do not accept interactive handover.

Both governed runners support reviewed `click_popup` (follow a new tab), DOM dialog button/text actions and `frame_expect_text` (entire frame body). Both can dismiss a reviewed native alert or confirmation with `click_dismiss`. In Java, this click and `vault_login` execute through the attached Playwright/CDP guard on the original, sole open page. Other Java steps remain Selenium operations. No support for entering native prompt text. Java requires the attached Studio guard and blocks standalone navigation. Scoped engines other than Chromium are unsupported.

**Governed synthetic login (Python and Java):** Add a `login` object alongside `routes` with `path`, `website_id` and `credential_ref` (IDs from the local website and encrypted vault profiles), and an exact `POST`/`fetch` rule for that path. Never put credential values in the manifest, story, dataset or bindings. Select the matching website profile and explicitly review a `vault_login` action on a synthetic sign-in button, with value `-`. Its click must issue a bodyless fetch POST. Only during that action will the relay present the approved fixture bearer. The fixture must respond `204` with `Set-Cookie: session=<16–128 base64url characters>; HttpOnly`. The relay retains this session in memory for that case, not in Chromium. Credentials are resolved only after both revision gates. The Python runner gets a private stdin handoff. Java keeps the bearer and session exclusively in the host-side relay: Maven's stdin is closed, and the JVM, generated files, environment, command line and browser never receive them. A case/step-only Studio handshake must match the host's reviewed selection and sequential step; missing or replayed steps fail closed. Java disables both its own captures and the Studio observer for the entire login scope, even when capture preferences request steps. Authenticated runs disable frames, screenshots and interactive inspection throughout. This is not a general password-form, OAuth or SSO implementation. Never point this at sensitive application data. No authentication occurs during discovery or export.

Offline verification: `.\.venv\Scripts\python.exe -m pytest -q tests\test_owner_scope.py` (real generated runners; Java needs the local offline Maven cache and matching ChromeDriver).

## Windows setup

Use a single local process, Windows x64, Python 3.12, an installed JDK with java and javac on PATH, and Chrome for Java tests. On a managed laptop use approved packages and network access. The initial downloads need Python package indexes, Playwright browser downloads, Maven Central and ChromeDriver distribution access. No administrator install, global Python package changes, Node toolchain or frontend build is needed. Run from the repository root. Skip environment creation when .venv already exists.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe install_tools.py
.\data\tools\apache-maven-3.9.9\bin\mvn.cmd -B -ntp "-Dmaven.repo.local=$PWD\data\m2" -f backend/pom.xml test dependency:copy-dependencies
```

If Selenium Manager cannot resolve ChromeDriver, put a matching approved executable at `data/selenium/chromedriver/win64/<version>/chromedriver.exe`. Keep a single matching version. Install Firefox and WebKit with the same Playwright installer before selecting them. Neither was verified. The bootstrap checks published archive checksums. Follow company provenance and dependency review requirements before use.

Tested stack includes Python 3.12.10, Flask 3.1.3, Playwright 1.66.1, pytest 9.2.0, OpenAI SDK 3.74.1, LangChain 1.7.1, LangGraph 1.3.5, Pydantic 2.14.4, JDK 22.0.1, Maven 3.9.9, Selenium Java 4.28.1, TestNG 7.10.2, ExtentReports 5.1.2, Allure TestNG 2.29.1 and Allure CLI 2.32.0. See [Python pins](requirements.txt) and [Java dependencies](backend/pom.xml).

## Startup and walkthrough

1. Start the separate, synthetic quantity website in one PowerShell window with `.\.venv\Scripts\python.exe tests\fixture_site.py`.
2. In another window set `$env:AEROTEST_TARGETS='http://127.0.0.1:5099/'`. Each comma-separated entry must be an exact authorized synthetic URL. Only use isolated, self-contained pages with no personal data, secrets or destructive actions. Browser isolation and pattern matching cannot guarantee redaction of arbitrary content.
3. Supply OPENAI_API_KEY through an approved local secret manager for generation. Select OPENAI_MODEL_PRIMARY and AEROTEST_DEFAULT_TOKEN_BUDGET as needed. For Jira configure JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT and optionally JIRA_AC_FIELD. For encrypted profile storage supply a separate Fernet key via AEROTEST_VAULT_KEY. Keep keys outside the repo and out of prompts. See [.env.example](.env.example) for names. Set AEROTEST_ALLOW_INTERACTIVE_TERMINAL=true only for approved local diagnostics. The generic MCP and Java home overrides in that template are reserved. Use JAVA_HOME for the JDK. For non-Jira inputs, OPENAI_MODEL_FAST optionally selects the model for Copilot, AI Repair and Agent 06 classification; when blank they use OPENAI_MODEL_PRIMARY. For Jira inputs, all three use only the current primary model and provider/account scope authorized for the run; a different fast model is never a fallback. Story, design and automation generation always use the primary model.
   AEROTEST_PRICES accepts a JSON object keyed by the requested model, with either named `{"input":0.15,"output":0.60}` rates or legacy `[0.15,0.60]` rates in USD per million tokens. These example rates are not a billing guarantee. Invalid, negative, nonfinite or missing rates leave cost unavailable without losing generated output or measured usage. The ledger stores requested and returned model names. AEROTEST_DEFAULT_TOKEN_BUDGET must be a positive integer; malformed configuration blocks before an inference request. Invalid structured responses record reported usage but do not create a story or advance approvals.
4. Start `.\.venv\Scripts\python.exe app.py` and open [Live](http://127.0.0.1:5050/live). If an older host owns 5050 set `$env:AEROTEST_PORT='5051'` before starting and use [port 5051](http://127.0.0.1:5051/live). Use one host per database. The root page runs Demo. Settings opens Live separately.
5. Probe integrations in Environment Doctor. Discovery checks do not prove a workflow succeeds. Create a run, enter the fixture URL and confirm authorization. Ask Agent 01 to verify that checking 1 displays Accepted and checking 0 displays Rejected. Save inputs, then start the pipeline on Overview.
6. Review cases and expected text under Agent 02. Approve the exact revision and resume. Review bindings and generated files under Agent 03. Approve Gate 2 and resume. Open Agent 04 to inspect saved browser steps and sanitized process events. Inspect metrics and the report bundle in Agent 05. Review any findings in Agent 06. Leave Jira submission untouched during demonstrations. Editing bindings requires fresh approval.
7. Without credentials, demonstrate the stored local verification files linked in the tracker. For a reproducible fixture run execute `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. Provider responses are replaced only in tests. Test runs use temporary databases and copy evidence to artifacts/verification. Tests deliberately include one incorrect expected value. Never represent these files as production evidence.

## Architecture and file map

- app.py serves browser-native assets through Flask and Waitress on loopback. templates/index.html selects the entry module. static/js/features/settings.js and static/js/core/store.js handle the transition from Demo. static/js/live.js and static/css/live.css implement the separate workspace. static/js/services/liveApi.js owns HTTP, SSE ordering, reconnect and polling.
- backend/api.py handles local sessions, CSRF, profiles, imports, export, review, job control, repair and downloads. backend/db.py manages SQLite and revision hashes. backend/documents.py handles JSON, CSV, XLS and XLSX. backend/intelligence.py defines validated structures, prompts, provider usage, context and Jira requests.
- backend/pipeline.py runs a LangGraph workflow with interrupts and per-run locks. backend/automation.py inspects the target and generates controlled projects from test_template.txt or Scenario.java.txt and pom.xml. backend/execution.py handles selection, subprocesses, evidence, reports and triage. backend/src/main/java/Report.java generates Spark output. install_tools.py bootstraps local binaries.
- tests/fixture_site.py and tests/test_live.py cover the local workflow. tests/test_frontend_server.py and tests/test_e2e_playwright.py cover the existing host and frontend. Configuration changes include .env.example, .gitignore and requirements.txt. Verification files are indexed in the tracker.

### Storage

SQLite in WAL mode defaults to data/aerotest_ops.db. Version 2 adds profile and submission indexes to the initial schema. Newer schemas are rejected. Each aggregate update and its event share a transaction.

| Table | Contents |
|---|---|
| runs | Stable id and JSON state including inputs, story, cases, approvals, agents, attempts, results, evidence references, defects, usage, timings, conversations and repairs |
| revisions | Run foreign key, kind, revision composite key, approval digest and body |
| events | Ordered sequence, run foreign key, timestamp, kind and JSON payload |
| profiles | ID, kind, JSON website or encrypted credential record |
| submissions | Fingerprint key, run foreign key, timestamp and nullable Jira issue |

LangGraph uses the sibling .checkpoints.sqlite file. Startup flags running jobs as interrupted. Reopen history and review before resuming work. Back up both databases and artifacts together with the host stopped. A pending Jira reservation after an ambiguous response can be checked with Check Jira status. If zero or multiple matching issues are returned, leave the reservation in place for manual review. Run artifacts reside in `artifacts/<run>/<attempt>/`. Keep extent.html adjacent to spark/. Allure uses allure/index.html. execution.log is filtered runner output.

## Implemented HTTP endpoints

Prefix routes with /api. Bootstrap with GET /session and send X-CSRF-Token from the response for writes with the same local session. Requests use JSON except multipart file imports. Long jobs return 202. Read status for completion. The guard limits browser origin and local access. It provides no multi-user identity boundary.

| Method | Paths |
|---|---|
| GET | /health, /diagnostics/host, /session, /integrations/status, /integrations/jira/projects, /integrations/jira/stories |
| POST | /prompt/validate, /integrations/jira/test, /helpdesk/chat |
| GET and POST | /runs, /websites, /credentials |
| PUT | /websites/{id} |
| DELETE | /websites/{id}, /credentials/{id} |

The following suffixes start at `/api/runs/{run_id}/`.

| Method | Suffixes |
|---|---|
| GET | status, tokens, revisions, events (SSE with Last-Event-ID or since), documents/export, automation/download.zip |
| GET | attempts/{attempt}/evidence/{test}, reports/{extent,allure,log,bundle.zip} with attempt query and optional preview=1 for HTML |
| PATCH | inputs, story, documents, automation/files/bindings.json, defects/{id} |
| PUT | execution/config |
| POST | story/import, documents/import, agents/agent01/run through agents/agent06/run, pipeline/run, pause, resume, cancel |
| POST | approvals/documents, approvals/automation, automation/validate, execution/rerun, repairs/propose, repairs/{id}, defects/jira-submit, chat |

Approval requires action, revision and hash. Jira submission requires selected defect_ids and human_confirmed. There is no shell or browser WebSocket listener. Consult the tracker for remaining work.
