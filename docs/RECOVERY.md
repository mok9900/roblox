# Operations, Session Lifecycle & Recovery Runbook

> [현재 진행 상황](TASK_STATE.md)과 [브랜치 기록](WORK_LOG.md)을 먼저 확인한다. 인증 중단 후 자동 재시도를 하지 않는다. `resume_from_run_id`는 이전 실행을 가리키는 값이다. 새 머신에서 이전 로그인 상태나 브라우저를 되살리지 않는다.

## 1. Starting a Live Session (GitHub-Hosted Windows Only)

Use `.github/workflows/roblox-workers-relay-dev.yml` (`RS development session - bounded rolling handoff`) via `workflow_dispatch` on `main`.

### Pre-Dispatch Safety Checklist (Enforced Automatically by `auth_guard.py`)
1. `roblox-workers-relay-dev.yml` now pins fresh dispatches to concurrency group `rs-dev-initial-0` (fixing the prior `github.run_id` bypass) and runs `python ci/https-mcp/auth_guard.py --check` BEFORE Gmail preflight or Roblox login.
2. `auth_guard.py` fails closed with exit `41` (`AUTH_GUARD_OVERLAPPING_RUN_DETECTED`) if ANY run across `roblox-workers-relay-dev.yml`, `roblox-workers-relay-live.yml`, or `roblox-studio-hosted-mcp.yml` is active/queued, and fails closed with exit `42` (`AUTH_GUARD_COOLDOWN_ACTIVE`) if `>= 2` consecutive authenticated runs failed within 60 minutes (override only via explicit `override_auth_cooldown=true` after owner review; overlap lock can never be overridden).
3. An expired delay alone does not clear an account challenge. Only use `resume_from_run_id` for correlation in an independently authorized new run.
4. For `DEVICE_APPROVAL_REQUIRED`, the runner waits up to `device_approval_wait_seconds` (default 180s, max 300s) for the owner to approve on their trusted Roblox mobile app and resumes the same job automatically. See [`docs/AUTH_ARCHITECTURE.md`](AUTH_ARCHITECTURE.md).

### Dispatch Modes
- **Local Baseplate Verification (default safe test):**
  - `windows_runner`: `windows-2022` (or `windows-2025`)
  - `dev_hours` is `0` for the single-machine budget of approximately 358 minutes
  - `dev_allow_local_edits`: `false`
  - `dev_session_id`: `""`, `dev_session_end`: `""`, `dev_hop`: `"0"`
  - `dev_smoke_universe`: `""`, `dev_smoke_place`: `""`
- **Owner-Approved Cloud Place Read-Only Hold (`dev_hours=0`):**
  - Set `dev_smoke_universe` and `dev_smoke_place` to numeric IDs explicitly approved by the owner.
  - `dev_hours=0` uses the official 360-minute GitHub-hosted job ceiling minus a 2-minute cleanup reserve (`RS_MACHINE_DEADLINE_MS` ≈ 358 min) and does **not** dispatch an automatic successor.
  - Note: GitHub-hosted runners have finite lifetimes; continuous unbounded execution is not guaranteed and service limits must never be circumvented.

## 2. Monitoring & Clean Shutdown
- While a job is running, GitHub Actions job logs return HTTP 404 until completion; monitor **real-time sanitized runner progress** via the read-only MCP tool `get_ci_status` (`preflight` → `installing_studio` → `submitting_login` → `awaiting_email_2fa` / `awaiting_device_approval` → `verifying_baseplate` → `priming_official_mcp` → `verifying_studio_mcp` → `opening_place` → `registered`, or `blocked` with exact classification & `user_action`), alongside GitHub Actions Jobs API step states.
- When `get_ci_status` reports `stage="registered"` (`runner_active=true`) and `Serve verified development session and hand off before deadline` is `in_progress` (~12–15 min after start), the runner has completed login, 2FA, Baseplate verification, official `mcp.bat` priming, and Tunnel Doctor.
- Verify live connectivity via `verify_ci_studio` (requires `verified=true`, `source="official_studio_mcp"`).
- **Normal exit:** Runner cleanly exits with `RS_DEVELOPMENT_DEADLINE_REACHED` at its bounded deadline; afterwards `verify_ci_studio` returns `"Live CI Studio verification unavailable; no connection claimed."` confirming stale sessions are fenced/removed.
- **Explicit stop:** Cancel the specific workflow run via GitHub Actions UI/API (or use the diagnostic stop workflow only for the legacy `roblox-studio-hosted-mcp.yml` concurrency group).

## 3. Failure Classification & Recovery Policy
| Failure Stage | Symptom | Recovery Action |
| :--- | :--- | :--- |
| Pre-login OIDC / Gmail preflight | `RS_DEV_PREFLIGHT_FAILED` or `GMAIL_READONLY_PREFLIGHT_FAILED` | Inspect OIDC claims / Worker status or Gmail OAuth secret validity; no Roblox login was attempted. |
| Confirmed CAPTCHA or account protection | `CAPTCHA_CHALLENGE_CONFIRMED`, exit 31, or a protected prompt | Stop. Record the run, attempt and classification only. No remote desktop, input relay or automatic sign-in retry. |
| Device approval | `awaiting_device_approval` on the current run | Let the owner verify the matching official Roblox request. Monitor the same job until it resumes, expires or stops. |
| Login or 2FA selector | `EMAIL_CODE_FORM_NOT_PRESENT_AFTER_OFFICIAL_CHALLENGE` or `OFFICIAL_EMAIL_CHALLENGE_NOT_OFFERED` | Review sanitized classifications before attributing the failure to selectors. Test confirmed fixes without credentials. |
| Official MCP setup / stdio | `OFFICIAL_STDIO_STAGE` failure or `STUDIO_MCP_SETUP_AND_TUNNEL_DOCTOR_VERIFIED` not reached | Inspect `MCP_PREF_SAFE_DIAG`, `MCP_FIRST_PARTY_PREF_RESTART_RESULT`, `MCP_AUTH_TOKEN_PRIMED`, `OFFICIAL_STUDIO_PROOF_SHAPE`. Never fabricate `mcp.bat`. |
| Selected Place verification | `RS_PLACE_SMOKE_NATIVE_READ_FAILED` or `RS_DEVELOPMENT_SELECTED_PLACE_NO_LONGER_VERIFIED` | Inspect `RS_PLACE_LAUNCH_*` and `OFFICIAL_STUDIO_PROOF_SHAPE` lines; debug `ci/https-mcp/place_open.py`, `studio_session.py`, `dev_runner.py` with unit tests before retrying. |
| Antigravity OAuth failure | Redirect URI / DCR error during Antigravity sign-in | Check whether Antigravity uses loopback (`http://localhost:<port>/...` or `127.0.0.1`). If so, enable `allow_any_on_loopback: true` and `allow_any_on_localhost: true` on the Cloudflare Access app (policy remains owner-email-only) and record in `docs/SECURITY.md`. |
| Worker `403 Origin denied` | Antigravity sends an `Origin` header other than `https://chatgpt.com` or Worker origin | Update `ci/https-mcp/worker.mjs` origin allowlist, run `node --test ci/https-mcp/test_worker.mjs`, and deploy a new Worker version. |

## 4. Infrastructure Rollback Procedures

### Cloudflare Worker (`roblox-mcp`)
- Worker v11 includes OIDC-authenticated `POST /development/status` and the read-only `get_ci_status` MCP tool. See [status verification](https://github.com/mok9900/roblox/actions/runs/52066389148). Verify the deployed version again before any rollback.
- Verified rollback version (v10, 2026-12-06): `d1f4700f-ba4b-4392-8a2e-df3103404577`
- Previous verified version (v9): `462074ad-1e5c-415b-a251-b1bc025aab8b`
- Roll back via Cloudflare Workers Versions / Deployments API targeting `d1f4700f-ba4b-4392-8a2e-df3103404577` at 100%, preserving all four bindings.

### Cloudflare Access (`Roblox MCP private OAuth`)
- A full pre-change JSON backup (`access_app_before.json`) was captured outside the repository in local Antigravity scratch storage before adding `https://antigravity.google/oauth-callback`.
- To roll back, `PUT` the Access application endpoint removing `https://antigravity.google/oauth-callback` from `oauth_configuration.dynamic_client_registration.allowed_uris` while keeping the original two ChatGPT URIs and owner-only policy unchanged, then verify via `GET`.
