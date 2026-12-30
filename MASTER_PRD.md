# AEROTEST OPS — Master Product Requirements Document (PRD)

## Enterprise scope

One local operator can trace an approved requirement through scenarios, dataset versions, executed cases, artifacts and findings. Searches must preserve the exact run, attempt and selected facet, including an empty selection. Each saved dataset revision carries its own environment, approval and usage history. Applying changed inputs returns the design to human review. TDM, validation, support and notification tools supplement the six stages.

A failed test can be accurately reported. Show assertion outcomes separately from evidence agreement and connected-source availability. Require review for external communication and mobile changes. The supported connectors and their verification obligations are listed in [Live tools](LIVE_TOOLS.md) and [acceptance](ACCEPTANCE_TRACKER.md).

> See the [local backend guide](LIVE_BACKEND.md) for startup, implemented endpoints and storage. The [acceptance tracker](ACCEPTANCE_TRACKER.md) records current verification. The original frontend specifications and handoff below predate the live workspace.

**Product Name:** AEROTEST OPS  
**Owner / Developer:** Lakshay Gupta  
**Category:** Agentic AI · Generative AI · Quality Engineering · Intelligent TestOps  
**Target Environment:** Restricted Windows Enterprise Laptop (**Zero Node.js, npm, Vite, Webpack, or frontend build step**; Python 3.12 + Flask runtime)

---

## 1. Product Vision & Target Users
AEROTEST OPS transforms natural-language testing prompts, real Jira user stories, and uploaded requirements files into structured test design matrices, dual-engine browser automation scripts (**Python Playwright** primary + **Java Selenium/TestNG/Maven/Cucumber** secondary), live browser execution telemetry, self-healing locator diffs, evidence-backed defect findings, and executive quality reports—governed by mandatory human-in-the-loop approval checkpoints.

**Primary Personas:** QA Engineers, SDETs / Automation Engineers, Developers, QA Leads, Business Analysts, Engineering Managers, and Non-Technical Stakeholders (served via unified **Guided** and **Advanced** UX modes over a single state store).

---

## 2. Six-Agent Orchestration Pipeline & Human Governance
`Agent 01 (Story Intelligence) → Agent 02 (Test Design) → [Gate 1: Human Doc Approval] → Agent 03 (Automation Engineering) → [Gate 2: Human Code Approval] → Agent 04 (Integrated Execution Studio) → Agent 05 (Reporting & Analytics) → Agent 06 (BugHunter)`

### Mandatory Governance Invariants
1. **Strict Prerequisite Enforcement:** Running an individual agent never silently runs upstream prerequisites; unmet dependencies block clearly with remediation cues.
2. **Upstream-to-Downstream Invalidation:** Modifying the prompt, target website, user story, documents, scripts, or accepting an AI Repair patch automatically marks downstream agents and revision-bound approvals `OUTDATED`.
3. **Revision-Locked Sign-Off:** Gate 1 approves exact Document Revision `rev-N`; Gate 2 approves exact Automation Revision `rev-M`.
4. **Negative Test Integrity:** Negative test cases **PASS** when the system under test rejects invalid input as expected.
5. **Zero-Match Execution Guard:** If execution filters match `0` test cases, execution is cleanly blocked instead of silently running the full suite.
6. **Attempt Isolation:** Reruns (`All`, `Failed`, `Skipped`, `Selected`) reuse approved scripts without regenerating documents/code and store each run attempt separately with its own synchronized replay frames.
7. **Human-Confirmed Jira Creation & Duplicate Guard:** Jira submission requires explicit confirmation and prevents accidental duplicate submissions for already-linked defects.

---

## 3. Core Capabilities & Implementation Status

| Capability | Frontend Status | Backend Status (For Codex) |
|---|---|---|
| 3D Launch Gate & Kinetic Telemetry Atelier UI (Dark/Light) | **Implemented & Verified** | Complete (static Flask assets) |
| Interactive 6-Agent Orchestrator Graph + Fullscreen Mode | **Implemented & Verified** | Requires LangGraph orchestration (`POST /api/runs/...`) |
| Agent 01: Prompt / Jira / Upload + Agent 01-only Prompt Validator | **Implemented & Verified** | Requires OpenAI story synthesis, real Jira REST, `.xlsx` parser |
| Agent 02: Spreadsheet Test Design Studio + Gate 1 Approval | **Implemented & Verified** | Requires SQLite persistence & OpenAI test design agent |
| Agent 03: Dual-Engine Playwright / Java Selenium IDE + Gate 2 | **Implemented & Verified** | Requires LLM codegen, `py_compile`/`mvn` validation, ZIP builder |
| Agent 04: Integrated Live Browser + DevTools + ANSI Terminal + Resizable Studio + Synchronized Replay | **Implemented & Verified** *(Demo Stream)* | Requires WebSocket CDP/Selenium frame stream & authorized local PTY/subprocess runner |
| Agent 05: Reporting & Analytics (Log, ExtentReports, Allure) | **Implemented & Verified** *(Labeled Demo Previews)* | Requires genuine ExtentReports v5 & Allure 2 generation |
| Agent 06: BugHunter Triage + Duplicate-Safe Jira Submission | **Implemented & Verified** *(Demo Jira)* | Requires real Jira REST v3 issue creation & duplicate search |
| Global AEROTEST AI Copilot (Floating / Docked / Fullscreen) | **Implemented & Verified** *(Demo Stream)* | Requires OpenAI/LangChain grounded RAG & streaming |
| Token Analyzer, 1 Hz Global Timer, Traceability, Run History, Websites/Credentials, Environment Doctor, Presentation Mode | **Implemented & Verified** *(Host Doctor is LIVE)* | Requires measured OpenAI usage accounting & server-side secret vault |

---

## 4. Generic, Dynamic, Website-Independent Automation Architecture (Mandatory)
AEROTEST OPS is strictly a **generic, dynamic, website-independent automation framework** — never hardcoded to specific websites or synthetic fixtures.

- **Supported Target Categories (Examples, Not Hardcoded Integrations):** IRCTC Air, Flipkart, Amazon, internal enterprise applications, staging/development websites, localhost applications, and any other user-provided HTTP/HTTPS target URL within authorized testing boundaries.
- **Dynamic End-to-End Flow:** Accept dynamic HTTP (`127.0.0.1` / `localhost` + port) or HTTPS (including custom staging ports & authorized internal RFC1918 staging IPs in `qa`/`authenticated` modes) target URLs → auto-discover or review live target DOM → dynamically generate website-specific test cases and executable automation projects across **Python Playwright**, **Java Selenium/TestNG**, and **Java Cucumber BDD** → preserve dual SHA-256 human approval gates → execute with secure Vault credential handoff, popups, modals, multiple tabs/windows, iframes (`frame_expect_text`), native dialogs, dynamic elements, navigation, AI Repair, Allure/ExtentReports, and BugHunter.
- **Governance & Anti-Bypass Boundary:** Supports both authorized read-only (`external_read_only`) and explicitly approved state-changing (`local`, `qa`, `authenticated`) scenarios. Strictly refuses and stops on CAPTCHA, anti-bot verification, MFA, or access restrictions without bypassing them.

## 5. Current Release Acceptance Classification
| Requirement / Capability | Release Classification | Status |
|---|---|---|
| **Generic Multi-Website Automation** | **Mandatory** | **Implemented & Verified** (dynamic DOM auto-discovery, `<select>` options discovery, 3 engines verified live across IRCTC Air & Dynamic Tech Catalog + 3 distinct synthetic sites in `test_generic_multi_website.py`, multi-test AI Repair healing, zero hardcoded target code; uninterrupted `324/324` regression passed) |
| **Physical Android Notification Verification** | **Mandatory (Completed)** | **Completed / PASSED** (`Motorola moto g(60)` Android 12, SDK 31, signed Companion APK `v2.0.0`, ECDSA-verified positive `MOB-NOTIF-79CF24` `19,908 ms` + negative/timeout records `MOB-NOTIF-BDFA71` & 29 Dec IRCTC run-bound `MOB-NOTIF-D93420` with `409` replay rejection) |
| **Gmail SMTP & Persistent Desktop Alerts** | **Mandatory (Completed)** | **Implemented & Verified** (no-timeout in-memory Gmail session until explicit disconnect/session end/server restart; certificate-verified STARTTLS; Gmail-safe `extent-offline-*.zip` delivered & recipient-verified 28 Dec & 29 Dec; non-secret `aerotest.desktopAlerts` preference persisted across views/reloads with zero secrets in storage) |
| **Specific IRCTC Air, Flipkart & Amazon Live Execution** | **Not required for current release acceptance** | Assessed during authorized execution; example templates only |
| **External Website Compatibility** | **Assessed during authorized execution** | Dynamic HTTPS/owner-scope framework verified without hardcoded site coupling |
| **Outlook MCP** | **Optional** | Optional — Gmail SMTP is active and live-verified |
| **External MySQL** | **Not required** | Optional adapter; independent local SQLite & JUnit reconciliation verified (`6/6`) |
| **Enterprise KMS** | **Not required for local deployment** | Single-user Windows DPAPI Fernet Vault verified locally |
| **Multi-User Authentication** | **Not required** | Single-operator loopback architecture enforced |
| **Full Android UI Automation (Wireless ADB)** | **Optional advanced capability** | Implemented (`uiautomator2` + `adbutils` + native ADB QR); environment-blocked on managed Zscaler laptops |
| **Second-Host QA** | **Optional portability verification** | Clean-install ZIP extraction, Copilot context, and Chromium `/live` verified locally |

## Final Production Readiness & Remediation Closure (2026-12-30)

- **Generic Dynamic Multi-Website Framework:** Verified across live production websites (`https://www.air.irctc.co.in/`, `https://www.flipkart.com/`, `https://www.amazon.in/`) via anonymous read-only `DIRECT-READ-ONLY` policy (RFC 9309 `robots.txt` matching, visible-HTML CAPTCHA/challenge detection, single-fetch DOM snapshot reuse) and across authorized local synthetic fixtures without hardcoded per-site engines.
- **Zero-Registration Direct URL Flow:** Agent 01 and Agent 02 operate on any valid HTTP loopback (`1024-65535`) or HTTPS URL without mandatory manual website registration. `Websites & Vault` is simplified to **Credential Vault** with Windows DPAPI encryption, automatic website history, and optional collapsible Advanced Authorization Settings.
- **Agent 03 Reliability & Multi-Engine Parity:** Fixed `Plan` schema binding (`Binding.id`, `Action.selector`, `Action.operation`), fixed structured-assertion literal overwrite bug, added bounded budget-checked correction retries, fixed byte-vs-token budget calculation, and resolved Java Selenium/Allure `WebDriverException` reconciliation mismatch (`Scenario.java.txt`).
- **Complete Uninterrupted Regression Suite:** **351 unique tests passed, 309 subtests passed, 0 failed, 0 skipped, 0 errors** (`artifacts/live29/final-351-uninterrupted.xml`, duration `1546.19s`).
- **Preserved Production Evidence:** `35` persisted runs in local SQLite, signed Android Companion APK (`SHA-256: 9E74A16AA5C9CC32ADB06EE74F4EC7DADB201CC327ED94E6FC23689E1BBD9DCF`), physical Motorola `moto g(60)` ECDSA-signed notification verification (`MOB-NOTIF-79CF24` PASSED, `19,908 ms`), and verified Jira `KEY-6` / `KEY-24` workflows.
