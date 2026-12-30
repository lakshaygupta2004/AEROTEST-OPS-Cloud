# AEROTEST OPS — Cloud Configuration Guide

All secrets must be configured in your cloud provider's secret store (Render Environment Groups / Service Environment Variables) or GitHub Actions Environment Secrets. **Never commit `.env`, passwords, tokens, keystores, or databases.**

## 1. Non-Secret Runtime Configuration

| Variable | Staging (Free) | Production (Persistent Disk) | Purpose |
|---|---|---|---|
| `AEROTEST_RUNTIME_PROFILE` | `cloud` | `cloud` | Enables protected cloud profile |
| `AEROTEST_DEPLOYMENT_MODE` | `protected_cloud` | `protected_cloud` | Explicit deployment guard |
| `AEROTEST_HOST` | `0.0.0.0` | `0.0.0.0` | Container bind address |
| `PORT` | `10000` (Render auto) | `10000` (Render auto) | Listening HTTP port |
| `AEROTEST_COOKIE_SECURE` | `true` | `true` | Enforce HTTPS-only session cookies |
| `AEROTEST_STORAGE_PERSISTENT` | `false` | `true` | Honest ephemeral vs. persistent disk disclosure |
| `AEROTEST_SQLITE_PATH` | `/tmp/aerotest-data/aerotest_ops.db` | `/var/data/aerotest_ops.db` | SQLite database location |
| `AEROTEST_ARTIFACTS_DIR` | `/tmp/aerotest-data/artifacts` | `/var/data/artifacts` | Run artifacts & native reports directory |
| `AEROTEST_MAX_CONCURRENT_RUNS` | `1` | `2` | Prevents CPU/RAM exhaustion |
| `AEROTEST_EXECUTION_TIMEOUT_CAP` | `240` | `300` | Maximum runner duration (seconds) |
| `AEROTEST_DEFAULT_TOKEN_BUDGET` | `50000` | `50000` | Per-run OpenAI token cap |
| `AEROTEST_OWNER_USERNAME` | `owner` | `owner` | Owner login username |
| `OPENAI_MODEL_PRIMARY` | `gpt-4.1` | `gpt-4.1` | Primary reasoning model |
| `OPENAI_MODEL_FAST` | `gpt-4o-mini` | `gpt-4o-mini` | Fast classification / Copilot model |

## 2. Host-Managed Secrets (Configure in Render Dashboard Only)

Generate strong values locally without committing them:

```bash
# 1. Persistent Flask session signing secret
python -c "import secrets; print(secrets.token_urlsafe(48))"

# 2. PBKDF2/scrypt Owner Password Hash (recommended over plaintext password)
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('REPLACE_WITH_STRONG_PASSWORD'))"

# 3. Cloud Fernet Vault Key (replaces Windows DPAPI in cloud mode)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set these secrets in Render:
- `AEROTEST_SESSION_SECRET` (auto-generated via `render.yaml` `generateValue: true` or manually set)
- `AEROTEST_OWNER_PASSWORD_HASH` (required to unlock `/live` and `/api/*`; fail-closed `503` if unset)
- `AEROTEST_VAULT_KEY` (optional unless storing target-site login credentials)
- `OPENAI_API_KEY` (required for live AI agents; never exposed publicly)
- `JIRA_BASE_URL`, `JIRA_PROJECT`, `JIRA_EMAIL`, `JIRA_API_TOKEN` (optional Jira REST)
- `JIRA_MCP_URL`, `JIRA_MCP_STORIES_TOOL`, `JIRA_MCP_TOKEN` (optional Jira MCP)

## 3. Optional Unconfigured Integrations

Outlook Graph MCP, external MySQL, and enterprise KMS remain optional and never block startup or health checks when unconfigured.

## 4. Credential Rotation Requirement

Any credential previously exposed in local terminals, chat transcripts, or temporary test environments must be rotated before connecting to cloud staging or production.
