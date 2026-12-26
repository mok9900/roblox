# Test & Verification Matrix (Levels 0–10)

> **Verification rule:** Passing a lower level never implies a higher level has passed. Mock, synthetic fixture, echo server, HTTP 200, and Tunnel Doctor outputs are **not** evidence of live Roblox Studio MCP connectivity.

## Summary Table (Updated 2026-12-26 KST)

| Level | Description | Status | Latest Evidence (Commit / Run / Job) | Notes |
| :---: | :--- | :---: | :--- | :--- |
| **0** | Code static analysis & PowerShell AST parse | **PASS** | Local 2026-12-26 on `feature@3983944` | `14/14` `.ps1` files under `ci/assisted/` parsed cleanly (`0` errors). |
| **1** | Python, PowerShell, JavaScript unit tests | **PASS** | Local 2026-12-26: `main@c6c25cf`, `feature@3983944` | `main`: Python `38/38` (`test_bridge` 9, `test_runner` 4, `test_studio_session` 14, `test_dev_runner` 11) + Node `test_worker.mjs` `19/19`. `feature`: Python `158/158` (`ocr_runtime_smoke.py` skipped locally). |
| **2** | Credential-free MCP Bridge & OIDC regression | **PASS** | CI Run `#51911014701` (Job `160496086843`, `main@c6c25cf`, 2026-12-26); OIDC Probe `#45964171208`; Feature 5-job `#47266477957` | Runs `#51911010649` & `#51911012961` failed only because `test_studio_session.py` expectation update landed in commit `c6c25cf`. No Roblox account used. |
| **3** | Official GitHub-hosted Windows Runner environment | **HISTORICAL PASS** (pending re-run on `c6c25cf`) | Run `#47607869216` (Job `145950518134`, `3d261f4`, 2026-12-06) | `windows-2022`, display expanded to `1920x1080`, Edge policy applied, OIDC + Gmail preflight verified. |
| **4** | Official Studio install & process execution | **HISTORICAL PASS** | Run `#47607869216` (Job `145950518134`, 2026-12-06) | Signed `RobloxStudioBeta.exe` installed and launched cleanly. |
| **5** | Official account auth, Gmail 2FA & Baseplate | **HISTORICAL PASS** | Run `#47607869216` (Job `145950518134`, 2026-12-06) | `EMAIL_2FA_STUDIO_LOGIN_SUCCEEDED`, `PLACE_EDITOR_VERIFIED` (`ci_only_baseplate_test` SHA-256 verified). |
| **6** | Official Studio MCP launcher (`mcp.bat`) & stdio RPC | **HISTORICAL PASS** | Run `#47607869216` (Job `145950518134`, 2026-12-06) | `MCP_PREF_SAFE_DIAG enabled=true`, `MCP_FIRST_PARTY_PREF_RESTART_RESULT official_launcher_present=True`, `MCP_AUTH_TOKEN_PRIMED present=true`, `MCP_STDIO_BRIDGE_PROFILE_VERIFIED quote_free_command=true`, `OFFICIAL_STUDIO_PROOF_SHAPE local_records=1`. |
| **7** | Cloudflare HTTPS Relay registration & live routing | **HISTORICAL PASS** | Run `#47607869216` (2026-12-06); Run `#46244416650` (2026-11-29) | `RS_DEVELOPMENT_REGISTERED` → served native requests without HTTP 410 until `RS_DEVELOPMENT_DEADLINE_REACHED`. Pending fresh verification on `main@c6c25cf`. |
| **8** | Google Antigravity live MCP tool call | **PENDING** | Access DCR whitelisted 2026-12-26; workspace plugin configured | Awaiting user OAuth sign-in in Antigravity (`roblox-studio-relay`) and Live Run A (`verify_ci_studio`, `list_studio_tools`, read-only Studio instance check). |
| **9** | ChatGPT live MCP tool call | **HISTORICAL PASS (HTTPS `rstest`) / BLOCKED (Tunnel `Roblox_Studio`)** | HTTPS: Run `#46124366775` (2026-11-28, `rstest` `verify_ci_studio` → `verified=true, matching_local_fixtures=1, source=official_studio_mcp`) | Re-verification of `rstest` planned during Live Run A. OpenAI Tunnel app (`Roblox_Studio`) remains blocked on ChatGPT UI tunnel binding. |
| **10** | Approved Place open, max-duration hold & reconnect | **FAILING / UNTESTED ON `c6c25cf`** | Run `#47266624779` (Dec 4: `RS_PLACE_SMOKE_EXACT_NATIVE_READ_VERIFIED` then registration failed); Run `#47607869216` (Dec 6: `RS_PLACE_SMOKE_NATIVE_READ_FAILED` during transient `cloud_records` gap) | Dec 26 commits `37449fe`, `2e6c1fb`, `c6c25cf` address snapshot consistency and registration gating; awaiting user Place confirmation and Live Run B (`dev_hours=0`, ~358 min ceiling). |

## Recent Regression Comparison (`2026-12-26`)
- **Run `#51911010649`** (`37449fe`, failure) and **Run `#51911012961`** (`2e6c1fb`, failure): Failed in `test_studio_session.py::PlaceOpeningTests.test_cloud_proof_rejects_ambiguous_or_empty_native_response` because the tightened single-snapshot discovery behavior was pushed in separate commits before the corresponding test update.
- **Run `#51911014701`** (`c6c25cf`, success, Job `160496086843`): All Python and Node relay tests passed once `c6c25cf` updated the test coverage. This run performs **no** Roblox login and does not verify live Studio MCP.
- **Run `#51911013239`** (success): GitHub Pages deployment of `main` root.
