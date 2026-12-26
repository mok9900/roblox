# Operations, Session Lifecycle & Recovery Runbook

## 1. Starting a Live Session (GitHub-Hosted Windows Only)

Use `.github/workflows/roblox-workers-relay-dev.yml` (`RS development session - bounded rolling handoff`) via `workflow_dispatch` on `main`.

### Pre-Dispatch Safety Checklist
1. Verify **zero** active or queued Studio workflow runs exist (`/actions/runs?status=in_progress` and `?status=queued`).
2. Verify no unexpected commits were pushed to `main` or `feature/studio-openai-tunnel-assisted`.
3. Never dispatch overlapping authenticated sessions or retry a failed login without a grounded code change.

### Dispatch Modes
- **Local Baseplate Verification (default safe test):**
  - `windows_runner`: `windows-2022` (or `windows-2025`)
  - `dev_hours`: `1` (or `0` for single-machine maximum ≈ 358 min)
  - `dev_allow_local_edits`: `false`
  - `dev_session_id`: `""`, `dev_session_end`: `""`, `dev_hop`: `"0"`
  - `dev_smoke_universe`: `""`, `dev_smoke_place`: `""`
- **Owner-Approved Cloud Place Read-Only Hold (`dev_hours=0`):**
  - Set `dev_smoke_universe` and `dev_smoke_place` to numeric IDs explicitly approved by the owner.
  - `dev_hours=0` uses the official 360-minute GitHub-hosted job ceiling minus a 2-minute cleanup reserve (`RS_MACHINE_DEADLINE_MS` ≈ 358 min) and does **not** dispatch an automatic successor.
  - Note: GitHub-hosted runners have finite lifetimes; continuous unbounded execution is not guaranteed and service limits must never be circumvented.

## 2. Monitoring & Clean Shutdown
- While a job is running, GitHub Actions job logs return HTTP 404 until completion; monitor job **step status** via the Actions Jobs API.
- When `Serve verified development session and hand off before deadline` enters `in_progress` (~12–15 min after start), the runner has completed login, 2FA, Baseplate verification, official `mcp.bat` priming, and Tunnel Doctor.
- Verify live connectivity via `verify_ci_studio` (requires `verified=true`, `source="official_studio_mcp"`).
- **Normal exit:** Runner cleanly exits with `RS_DEVELOPMENT_DEADLINE_REACHED` at its bounded deadline; afterwards `verify_ci_studio` returns `"Live CI Studio verification unavailable; no connection claimed."` confirming stale sessions are fenced/removed.
- **Explicit stop:** Cancel the specific workflow run via GitHub Actions UI/API (or use the diagnostic stop workflow only for the legacy `roblox-studio-hosted-mcp.yml` concurrency group).

## 3. Failure Classification & Recovery Policy
| Failure Stage | Symptom | Recovery Action |
| :--- | :--- | :--- |
| Pre-login OIDC / Gmail preflight | `RS_DEV_PREFLIGHT_FAILED` or `GMAIL_READONLY_PREFLIGHT_FAILED` | Inspect OIDC claims / Worker status or Gmail OAuth secret validity; no Roblox login was attempted. |
| Roblox login / 2FA | `EMAIL_CODE_FORM_NOT_PRESENT_AFTER_OFFICIAL_CHALLENGE`, `OFFICIAL_EMAIL_CHALLENGE_NOT_OFFERED`, CAPTCHA | Download completed job log, inspect safe selector diagnostics (`SAFE_2FA_CONTEXT`), fix selector + add unit tests in `feature`, verify CI green before a single retry. Never bypass 2FA or blind-click. |
| Official MCP setup / stdio | `OFFICIAL_STDIO_STAGE` failure or `STUDIO_MCP_SETUP_AND_TUNNEL_DOCTOR_VERIFIED` not reached | Inspect `MCP_PREF_SAFE_DIAG`, `MCP_FIRST_PARTY_PREF_RESTART_RESULT`, `MCP_AUTH_TOKEN_PRIMED`, `OFFICIAL_STUDIO_PROOF_SHAPE`. Never fabricate `mcp.bat`. |
| Selected Place verification | `RS_PLACE_SMOKE_NATIVE_READ_FAILED` or `RS_DEVELOPMENT_SELECTED_PLACE_NO_LONGER_VERIFIED` | Inspect `RS_PLACE_LAUNCH_*` and `OFFICIAL_STUDIO_PROOF_SHAPE` lines; debug `ci/https-mcp/place_open.py`, `studio_session.py`, `dev_runner.py` with unit tests before retrying. |
| Antigravity OAuth failure | Redirect URI / DCR error during Antigravity sign-in | Check whether Antigravity uses loopback (`http://localhost:<port>/...` or `127.0.0.1`). If so, enable `allow_any_on_loopback: true` and `allow_any_on_localhost: true` on the Cloudflare Access app (policy remains owner-email-only) and record in `docs/SECURITY.md`. |
| Worker `403 Origin denied` | Antigravity sends an `Origin` header other than `https://chatgpt.com` or Worker origin | Update `ci/https-mcp/worker.mjs` origin allowlist, run `node --test ci/https-mcp/test_worker.mjs`, and deploy a new Worker version. |

## 4. Infrastructure Rollback Procedures

### Cloudflare Worker (`roblox-mcp`)
- Current deployed version (v10, 2026-12-06): `d1f4700f-ba4b-4392-8a2e-df3103404577`
- Verified rollback version (v9): `462074ad-1e5c-415b-a251-b1bc025aab8b`
- Roll back via Cloudflare Workers Versions / Deployments API targeting `462074ad-1e5c-415b-a251-b1bc025aab8b` at 100%, preserving all four bindings.

### Cloudflare Access (`Roblox MCP private OAuth`)
- A full pre-change JSON backup (`access_app_before.json`) was captured outside the repository in local Antigravity scratch storage before adding `https://antigravity.google/oauth-callback`.
- To roll back, `PUT` the Access application endpoint removing `https://antigravity.google/oauth-callback` from `oauth_configuration.dynamic_client_registration.allowed_uris` while keeping the original two ChatGPT URIs and owner-only policy unchanged, then verify via `GET`.
