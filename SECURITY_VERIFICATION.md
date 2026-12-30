# AEROTEST OPS — Cloud Security Verification

## Enforced Security Controls

| Control | Implementation | Verified Behavior |
|---|---|---|
| **Fail-Closed Owner Auth** | `backend/cloud.py` + `backend/api.py` | Unauthenticated `/api/runs`, `/api/session`, `/api/websites`, `/api/credentials`, `/api/center`, `/api/mobile/devices` return `401 UNAUTHORIZED` (`503` if owner credentials are unset). Unauthenticated `/live` renders Owner Sign-In gate without loading `live.js`. |
| **Brute-Force Rate Limiting** | Sliding window (5 failures / 300s per client IP) | Returns `429 RATE_LIMITED` on 6th attempt; resets on valid sign-in. |
| **Password Verification** | `werkzeug.security.check_password_hash` (PBKDF2/scrypt) + `secrets.compare_digest` | Constant-time checks; passwords never logged or returned. |
| **CSRF & Origin Protection** | `X-CSRF-Token` + `Origin` / `Sec-Fetch-Site` validation | State-changing requests without matching CSRF return `403 FORBIDDEN`. |
| **Secure Session Cookies** | `HttpOnly=True`, `SameSite=Lax`, `Secure=True` (HTTPS), `4h` lifetime, `Strict-Transport-Security` | Hardened behind Render TLS reverse proxy (`ProxyFix`). |
| **Remote Terminal Hard Block** | `backend/studio.py` | `kind="terminal"` permanently returns `403` in Cloud profile regardless of environment toggles. |
| **LAN Wireless ADB Honesty** | `backend/mobile_wireless.py` | Cloud container explicitly blocks LAN ADB pairing/connect (`403`) and reports `cloud_lan_unavailable=true`; Offline Signed Android Companion APK remains supported. |
| **Non-Root Container** | `Dockerfile` (`USER aerotest`) | Verified via `docker inspect` in CI; browser sandboxing is never weakened (`--no-sandbox` not used). |
| **Secret & Artifact Hygiene** | `scripts/secret_scan.py --history` + `.gitignore` + `.dockerignore` | Zero `.env`, `.dpapi`, `.db`, keystores, API tokens, or personal emails in repo or Git history. |
| **Human Approval Gates** | Gate 1 (Documents) & Gate 2 (Automation) revision-hash checks | Unchanged and strictly enforced in both LOCAL and CLOUD profiles. |
| **Public Budget Protection** | Unauthenticated visitors limited to `/`, `/showcase`, `/api/health`, `/api/ready`, `/api/public/*` | Public visitors cannot invoke OpenAI, Jira, Gmail, or browser execution runners. |
