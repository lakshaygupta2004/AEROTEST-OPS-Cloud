# AEROTEST OPS — Cloud Architecture

## Dual-Mode Runtime Design

AEROTEST OPS preserves its zero-Node.js, zero-bundler architecture across two explicit runtime profiles controlled by `AEROTEST_RUNTIME_PROFILE` and `AEROTEST_DEPLOYMENT_MODE`:

| Dimension | `LOCAL` Profile (`single_operator_loopback`) | `CLOUD` Profile (`protected_cloud`) |
|---|---|---|
| **Bind & Transport** | `127.0.0.1:5050/5051` (loopback only) | `0.0.0.0:$PORT` behind HTTPS TLS reverse proxy (`ProxyFix`) |
| **Authentication** | Single-operator loopback session + CSRF | Fail-closed Owner Authentication (`/api/auth/login`) + HTTPOnly/Secure session cookie + CSRF + brute-force lockout |
| **Public Routes** | `/` (synthetic demo), `/api/health`, `/api/ready` | `/`, `/showcase`, `/api/health`, `/api/ready`, `/api/public/showcase`, `/api/public/reports/*` |
| **Protected Routes** | `/live`, `/api/*` (loopback only) | `/live` (Owner Sign-In gate when unauthenticated) & all operational `/api/*` (`401` fail-closed) |
| **Credential Vault** | Host `AEROTEST_VAULT_KEY` or Windows DPAPI (`data/local-vault.dpapi`) | Host-managed `AEROTEST_VAULT_KEY` (Render / cloud secrets manager; DPAPI never transferred) |
| **Remote Terminal** | Local opt-in diagnostic allowlist only | **Permanently disabled (`403`)** |
| **Mobile Testing** | LAN Wireless ADB + Offline Signed Android Companion APK | **Offline Signed Android Companion APK only** (LAN ADB explicitly blocked with `403`) |
| **Storage** | Local workstation disk | Explicitly reported as `ephemeral` (Free staging) or `persistent_disk` (`/var/data` on paid Starter+) |
| **Concurrency Cap** | Up to 8 active runs | Configurable `AEROTEST_MAX_CONCURRENT_RUNS` (default `1` on free staging, `2` on Starter/Standard) |

## Container Runtime (`Dockerfile`)

- **Base:** `python:3.12-slim-bookworm`
- **Provisioned Runtimes:** OpenJDK 17 headless, Apache Maven, SHA-1 verified Allure CLI 2.32.0, Playwright Chromium, Selenium Chrome for Testing + matching ChromeDriver, compiled Log4j2 `AgentLog.class`, and pre-resolved Maven dependencies (Selenium, TestNG, Cucumber BDD, ExtentReports).
- **Non-Root Security:** Runs as dedicated system user `aerotest` without weakening Chromium sandboxing (`--no-sandbox` is never used; `--disable-dev-shm-usage` prevents `/dev/shm` exhaustion in containers).
- **Graceful Shutdown:** Traps `SIGTERM` and `SIGINT`, signals active pipeline threads to stop cleanly, and flushes/closes the Log4j2 worker.

## Deployment Topology (Render + GitHub Actions)

1. **GitHub Repository (`AEROTEST-OPS-Cloud`):** Holds sanitized application source, Docker/Render IaC, and GitHub Actions workflows — never secrets, `.env`, databases, or private evidence.
2. **GitHub Actions CI/CD:** Runs secret scanning, Python regression, Playwright responsive UI tests, Java Selenium/TestNG + Cucumber BDD builds, and a real Docker build + non-root container smoke test before staging or production deploys.
3. **Render Web Service (Docker Runtime):** Terminates HTTPS, injects host-managed secrets, runs `/api/health` liveness checks, and serves both the public showcase/demo and the owner-authenticated Live Workspace.
