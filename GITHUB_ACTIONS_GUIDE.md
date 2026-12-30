# AEROTEST OPS — GitHub Actions CI/CD Guide

All workflows run with least-privilege `contents: read` permissions and never expose production secrets to untrusted pull requests.

## Workflows

### 1. Continuous Integration (`.github/workflows/ci.yml`)
Triggered on every push to `main` / `deploy/**`, pull request to `main`, and manual `workflow_dispatch`:
1. **Secret Scan & Dependency Hygiene (`secret-scan-and-security`):** Runs `scripts/secret_scan.py --history` across working files and Git history and enforces zero `.env`, zero `package.json`, and zero SQLite DBs in Git.
2. **Python Backend & Cloud Auth Regression (`python-regression`):** Provisions Python 3.12, JDK 17, Playwright Chromium, Log4j2, Maven reporting adapters, and Allure 2.32.0; runs 12 pytest suites including `test_cloud_deployment.py`; publishes sanitized `python-regression.xml` artifact.
3. **Browser Automation & Frontend UI Verification (`browser-and-frontend`):** Boots AEROTEST OPS in `protected_cloud` mode, runs all 21 checks of `scripts/verify_deployment.py`, and executes headless Playwright responsive verification across Desktop (`1440x900`), Tablet (`768x1024`), and Mobile (`390x844`) with zero page errors.
4. **Java Selenium + TestNG & ExtentReports Build (`java-selenium-testng`):** Verifies Maven compilation of `Report.class`, Selenium/TestNG/ExtentReports dependency resolution, and Log4j2 `AgentLog.class`.
5. **Java Cucumber BDD Verification (`java-cucumber-bdd`):** Verifies Cucumber Java, Cucumber TestNG, and Allure TestNG adapters.
6. **Docker Image Build & Non-Root Cloud Smoke Test (`docker-build-and-smoke`):** Builds the full production `Dockerfile`, asserts `Config.User == aerotest` (non-root), boots the container in `protected_cloud` mode, executes all 21 checks of `scripts/verify_deployment.py` against the running container, and uploads `docker-smoke-report.json` + container logs.

### 2. Render Staging Deployment (`.github/workflows/deploy-staging.yml`)
Runs automatically **only after CI succeeds on `main`** (or manually via `workflow_dispatch`):
- Triggers `secrets.RENDER_STAGING_DEPLOY_HOOK` (when configured).
- Verifies live HTTPS staging via `scripts/verify_deployment.py` against `vars.RENDER_STAGING_URL` and uploads `staging-verification-report`.

### 3. Controlled Production Release & Rollback (`.github/workflows/deploy-production.yml`)
Manual `workflow_dispatch` protected by the GitHub `production` environment approval gate:
- Supports `action: deploy` or `action: rollback` with an explicit verified `target_ref` (commit SHA or Git tag).
- Runs pre-release `secret_scan.py`, triggers `secrets.RENDER_PROD_DEPLOY_HOOK`, and runs post-release `scripts/verify_deployment.py`.

## Required GitHub Secrets & Variables (for Automated Render Deploys)

- **Repository / Environment Secrets:** `RENDER_STAGING_DEPLOY_HOOK`, `RENDER_STAGING_OWNER_PASSWORD`, `RENDER_PROD_DEPLOY_HOOK`, `RENDER_PROD_OWNER_PASSWORD`
- **Repository / Environment Variables:** `RENDER_STAGING_URL`, `RENDER_PROD_URL`, `AEROTEST_OWNER_USERNAME`
