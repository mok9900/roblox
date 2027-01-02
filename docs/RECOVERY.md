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
- **Owner-Approved Cloud Place Full Official Studio MCP Access (`dev_hours=0`, `dev_allow_all_tools=true`):**
  - `windows_runner`: `windows-2022`
  - `dev_hours`: `0` (single-machine budget ≈ 358 min; no automatic rolling handoff)
  - `dev_allow_local_edits`: `false`
  - `dev_allow_all_tools`: `true` (exposes all ~50 official Roblox Studio MCP tools — including `multi_edit`, `save_place`, `start_stop_play`, `execute_luau`, `open_cloud_invoke`, `http_get`, `insert_asset`, `generate_*` — on the verified opened cloud Place)
  - `dev_allow_runtime_mode_switch`: `true` (allows live `set_studio_access_mode` toggling between `read_only` and `full` via owner-authenticated `/mcp` without restarting the runner)
  - `dev_smoke_universe`: `10754452512`, `dev_smoke_place`: `111509469183927`
  - `interactive_auth_on_challenge`: `true` (`interactive_auth_timeout_seconds`: `600`, `device_approval_wait_seconds`: `300`)
- **Owner-Approved Cloud Place Read-Only Hold (`dev_hours=0` — Default Safe Preset):**
  - Same as above with `dev_allow_all_tools`: `false` and `dev_allow_runtime_mode_switch`: `true` (can promote to `full` live via `set_studio_access_mode` without restarting the runner once on `main@093b0ca`+).
  - `resume_from_run_id`: previous completed Run ID (e.g. `53270625706`) for audit correlation only — **never exports or replays Roblox browser cookies/tokens across machines**.
  - Wait until any prior active run is `completed` (and ≥ 120 seconds of relay silence if replacing a cancelled/stopped read-only or full-access run; Worker v17 automatically supersedes an abandoned session after 120s silence).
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
| Confirmed CAPTCHA or security challenge | `CAPTCHA_CHALLENGE_CONFIRMED` (exit 31) or `EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED` (exit 35) | When `interactive_auth_on_challenge=true`, runner opens temporary loopback-only TightVNC + Cloudflare Access `/auth/viewer` (`monitor="interactive_auth"`). Fetch owner-only `viewer_url` via `/mcp` `get_auth_viewer` / `get_ci_status` so the owner completes official Roblox auth directly in browser; VNC auto-revokes & automation resumes. Never bypass CAPTCHA or log `viewer_url` publicly. |
| Device approval | `awaiting_device_approval` on the current run | Let the owner verify the matching official Roblox request. Monitor the same job until it resumes, expires or stops. |
| Login or 2FA selector | `EMAIL_CODE_FORM_NOT_PRESENT_AFTER_OFFICIAL_CHALLENGE` or `OFFICIAL_EMAIL_CHALLENGE_NOT_OFFERED` | Review sanitized classifications before attributing the failure to selectors. Test confirmed fixes without credentials. |
| Official MCP setup / stdio | `OFFICIAL_STDIO_STAGE` failure or `STUDIO_MCP_SETUP_AND_TUNNEL_DOCTOR_VERIFIED` not reached | Inspect `MCP_PREF_SAFE_DIAG`, `MCP_FIRST_PARTY_PREF_RESTART_RESULT`, `MCP_AUTH_TOKEN_PRIMED`, `OFFICIAL_STUDIO_PROOF_SHAPE`. Never fabricate `mcp.bat`. |
| Selected Place verification | `RS_PLACE_SMOKE_NATIVE_READ_FAILED` or `RS_DEVELOPMENT_SELECTED_PLACE_NO_LONGER_VERIFIED` | Inspect `RS_PLACE_LAUNCH_*` and `OFFICIAL_STUDIO_PROOF_SHAPE` lines; debug `ci/https-mcp/place_open.py`, `studio_session.py`, `dev_runner.py` with unit tests before retrying. |
| Antigravity OAuth failure | Redirect URI / DCR error during Antigravity sign-in | Check whether Antigravity uses loopback (`http://localhost:<port>/...` or `127.0.0.1`). If so, enable `allow_any_on_loopback: true` and `allow_any_on_localhost: true` on the Cloudflare Access app (policy remains owner-email-only) and record in `docs/SECURITY.md`. |
| Worker `403 Origin denied` | Antigravity sends an `Origin` header other than `https://chatgpt.com` or Worker origin | Update `ci/https-mcp/worker.mjs` origin allowlist, run `node --test ci/https-mcp/test_worker.mjs`, and deploy a new Worker version. |

## 4. Infrastructure Rollback Procedures

### Cloudflare Worker (`roblox-mcp`)
- Current deployed version (**v17**, 2027-01-02): `a0c216c1-29b2-417d-a912-9b93581a7094` (deployment `9f40a2f9-b372-450a-87a3-964b960cacb8`, `main@093b0ca`, CI `#53280353102`) — adds owner opt-in full official Studio MCP tool access (`allow_all_tools`, up to 128 tools / 256 KB catalog), automatic chunked Durable Object state storage (> 60 KB split across `development-state-v1:chunk:*`, backward-compatible with v1 snapshots), 512 KB register/result/MCP payload caps, live in-place mode switching (`set_studio_access_mode` / `mode_update`), and `access_mode` reporting in `get_ci_status`. Deployed with zero downtime while [Run `#53270625706`](https://github.com/mok9900/roblox/actions/runs/53270625706) remained active.
- Verified rollback versions: **v16** `0e56789d-bdf4-4127-a2b1-22226600c363` (FIFO queue + 120s abandoned supersession + noVNC WS fixes), **v15** `4f51baa2-d735-4969-87c8-95e6d12fa33d`, **v13** `e0309e14-208a-4b88-99cc-c39cd4f8dc17` (noVNC initial live smoke), **v11** `7888800e-c3e2-48c6-8c49-c78ba758c5d7` (pre-noVNC `statusResult`).
- Roll back via Cloudflare Workers Versions / Deployments API targeting any verified version at 100%, preserving all 5 bindings (`CF_ACCESS_ALLOWED_EMAIL`, `CF_ACCESS_AUD`, `CF_ACCESS_AUTH_AUD`, `CF_ACCESS_ISSUER`, `RELAY`).

### Cloudflare Access (`Roblox MCP private OAuth` & `Roblox MCP Direct Auth Viewer`)
- Existing `/mcp` app (`Roblox MCP private OAuth`) remains untouched (backup `access_app_before.json` saved locally).
- Dedicated `/auth` app (`Roblox MCP Direct Auth Viewer`, owner-only email policy, separate `CF_ACCESS_AUTH_AUD`) can be removed independently without impacting `/mcp` OAuth.
