# Authentication Architecture, Challenge Classification & Resume Design

> **Security invariants:** No CAPTCHA solving or bypass, no auth cookie/session token copying, no personal PC/self-hosted runner, and zero logging of credentials, OTPs, emails, Quick Login codes, or raw UI text.

## 1. Forensic Re-Verification of Run `#51930024681` (`OFFICIAL_EMAIL_CHALLENGE_NOT_OFFERED`)

**Conclusion: CAPTCHA was NOT confirmed in Run `#51930024681` (Job `160556697532`).**

Observed raw safe markers after `ROBLOX_BROWSER_CREDENTIALS_SUBMITTED` (`09:49:57Z`):
```text
SAFE_2FA_CONTEXT: primary_form_still_exposed=False captcha_hint=False
SAFE_2FA_UI: Button:cancel
SAFE_2FA_UI_COUNTS: edits=0 menuitems=0 radios=0 listitems=0 buttons=1 texts=3
STUDIO_AUTH_SAFE_POLL: studio_controls=37 nav_count=0 auth_edits=0 challenge_ui=False handoff_clicked=False
STUDIO_AUTH_SAFE_DETAIL: types=Group:28,Other:8,Pane:1 start_hits=none ui_hints=none
STUDIO_AUTH_CHALLENGE_SAFE_DETAIL: types=Pane:10,Group:3,Text:3,Document:2,Button:1,Window:1 start_hits=none ui_hints=log_in,verify
```

### Why the Legacy Classifier Could Not Distinguish the Root Cause
1. **`captcha_hint` was explicitly `False`**: the legacy check only matched `captcha|arkose|challenge verification`, missing Arkose/FunCaptcha's actual visible phrases (`verify you are human`, `solve the puzzle`, `start puzzle`, `pick the`, `rotate the`, `press and hold`, `audio challenge`).
2. **`Text` controls (`texts=3`) were never classified**: `safe_choice_diagnostics()` only inspected `categories` (`device`, `passkey`, `authenticator`, `captcha`, `email`, `quick login`) on `MenuItem`/`RadioButton`/`ListItem` elements, of which there were `0`.
3. **External OS WebAuthn/Passkey dialogs (`CredentialUIBroker.exe`) were not checked**: Windows Security / Passkey prompts live outside `msedge.exe` while the browser shows only a `Cancel` button and short verification text.
4. **Therefore, `Document:2 + Button:cancel + edits=0 + texts=3` was genuinely ambiguous** across:
   - An embedded cross-origin Arkose/FunCaptcha iframe (`Document:2`),
   - A second-device approval / passkey / WebAuthn screen, or
   - A UIA accessibility / iframe visibility gap.

---

## 2. Granular Security Challenge Classification (`ci/assisted/auth_challenge.py`)

Implemented on `feature/studio-openai-tunnel-assisted` and wired into `login-ui.py` and `session.ps1`. Inspects ALL visible UIA control types (`Text`, `Button`, `Hyperlink`, `Edit`, `MenuItem`, `RadioButton`, `ListItem`, `Document`, `Pane`, `Window`), in-memory `automation_id`/`help_text`, external `CredentialUIBroker.exe` process presence, and (ONLY when UIA returns an opaque/unclassified screen) a single read-only in-memory OCR pass that never saves screenshots or logs raw text.

| Classification (`kind`) | Exit Code | Meaning | Behavior |
| :--- | :---: | :--- | :--- |
| `EMAIL_OTP_FORM` / `EMAIL_METHOD_AVAILABLE` | `0` / `12` | Official email 2FA code input or selector present | Proceeds via encrypted Gmail read-only 2FA |
| `CAPTCHA_CHALLENGE_CONFIRMED` | `31` | Explicit CAPTCHA / Arkose / puzzle text in UIA or in-memory OCR | **Immediate fail-closed stop** (never solves or bypasses) |
| `RATE_LIMIT_OR_LOCKOUT` | `32` | Explicit throttling / temporary lockout text | **Immediate fail-closed stop** (cooldown required) |
| `DEVICE_APPROVAL_REQUIRED` | `33` (on timeout) | Official "Approve sign-in / Check your Roblox app" prompt | **Waits cleanly (default 180s, max 300s) for user approval on trusted mobile app and auto-resumes** |
| `PASSKEY_OR_SECURITY_KEY_REQUIRED` | `34` | Passkey / Security Key / WebAuthn / `CredentialUIBroker.exe` | **Immediate fail-closed stop** (incompatible with ephemeral runner) |
| `QUICK_LOGIN_AVAILABLE` | `34` | Quick Login code/QR screen detected | **Immediate fail-closed stop** (never prints Quick Login code to public logs) |
| `AUTHENTICATOR_APP_REQUIRED` / `BACKUP_CODE_OR_SMS_REQUIRED` | `34` | Non-email 2FA method required without email option | **Immediate fail-closed stop** |
| `EMBEDDED_CHALLENGE_IFRAME_UNCLASSIFIED` | `35` | Nested `Document >= 2` + `edits=0` + `Cancel`/verify hint without explicit CAPTCHA text (Run `#51930024681` shape) | Brief 35s observation, then fail-closed without falsely claiming confirmed CAPTCHA |
| `CREDENTIAL_OR_LOGIN_ERROR` | `36` | Explicit credential rejection or Roblox login error | **Immediate fail-closed stop** |
| `UI_UNRECOGNIZED_OR_ACCESSIBILITY_GAP` | `37` | No known challenge pattern matched | Brief 35s observation, then fail-closed for UI diagnostics |

---

## 3. Official Roblox Studio Login Methods — Cloud Runner Suitability

### A. Second-Device 2SV Push Approval ("Approve Sign-In") — **SUPPORTED & RECOMMENDED FALLBACK**
- **Studio Support:** Official Roblox Studio and its Edge OAuth login flow support Second-Device Approval automatically when Roblox requests confirmation from a trusted device.
- **Cloud Compatibility:** **High.** Roblox intentionally displays the remote login's device type, region/IP, and timestamp on the user's already-logged-in mobile Roblox app so the owner can consciously tap **Approve**.
- **Security:** Zero secrets or codes leave the runner; no remote desktop streaming is required; once approved, the same GitHub-hosted runner automatically resumes into Baseplate verification, official `mcp.bat`, and Cloudflare Relay registration.

### B. Roblox Quick Login ("Log in with another device" — 6-character code / QR) — **SUPPORTED BY STUDIO, RESTRICTED ON CLOUD RUNNERS**
- **Studio Support:** Official Roblox Studio supports Quick Login (5-minute 6-character code or QR code confirmed under Account Settings → Quick Login).
- **Cloud Constraints & Risks:**
  1. **Proximity / IP mismatch:** Official Roblox documentation and DevForum guidance note Quick Login is designed for physically nearby devices and can fail or time out across divergent external IP footprints/regions (e.g., Korea residential ISP vs US Azure GitHub-hosted runner).
  2. **Public log prohibition:** A 6-character Quick Login code grants **full account access** and MUST NEVER be written to public GitHub Actions logs, Issues, or Artifacts. If ever adopted in the future, it would require a private owner-authenticated delivery channel (e.g., Cloudflare Access-authenticated Worker endpoint) and explicit live empirical testing of cross-region IP acceptance.

### C. Direct User Completion of CAPTCHA on GitHub-Hosted Windows Runners — **SECURITY & POLICY ASSESSMENT**
- **Automated CAPTCHA solving / bypass:** Strictly prohibited.
- **Interactive remote desktop streaming (RDP/VNC/tmate) on GitHub-hosted runners:** **Not recommended / rejected as default design** because:
  1. GitHub Additional Product Terms restrict using GitHub-hosted runners as interactive remote-desktop VMs.
  2. Running interactive screen-streaming daemons on a public-repo runner with active browser credentials expands attack surface and credential-exposure risk.
  3. **Preferred compliant strategy:** Prevent CAPTCHA triggers via strict pre-login anti-duplicate locks and consecutive-failure cooldown (`auth_guard.py`), rely on official Gmail 2FA + Second-Device Push Approval, and stop cleanly if CAPTCHA appears.

---

## 4. Post-Authentication Resume & Anti-Duplicate Protection

### Intra-Run Resume (`login-ui.py` + `session.ps1`)
- When `DEVICE_APPROVAL_REQUIRED` is detected, `login-ui.py` emits `AUTH_USER_ACTION_REQUIRED: kind=DEVICE_APPROVAL_REQUIRED wait_seconds=<N>` (`ROBLOX_DEVICE_APPROVAL_WAIT_SECONDS`, clamped `30..300`, default `180`) and polls for completion:
  - Classic Studio UIA sign-in (`exit 0`),
  - Delayed Email 2FA switch (seamless handoff to Gmail OTP), or
  - Post-approval opaque Studio transition (`studio_controls` growth + clean Edge state → `exit 12` → verified via isolated `--task EditFile`).
- Upon verification, the runner immediately continues without restarting or re-submitting credentials.

### Cross-Run Resume & Pre-Login Guard (`ci/https-mcp/auth_guard.py` + `roblox-workers-relay-dev.yml`)
1. **Queue-level concurrency fix:** `roblox-workers-relay-dev.yml` concurrency group changed from `rs-dev-${{ inputs.dev_session_id || github.run_id }}-${{ inputs.dev_hop }}` (which allowed concurrent fresh dispatches!) to `rs-dev-${{ inputs.dev_session_id || 'initial' }}-${{ inputs.dev_hop || '0' }}`.
2. **Cross-workflow overlap lock (`AUTH_GUARD_OVERLAPPING_RUN_DETECTED`, exit `41`):** Runs BEFORE Gmail preflight, Studio install, or Roblox login; blocks if ANY other run across `roblox-workers-relay-dev.yml`, `roblox-workers-relay-live.yml`, or `roblox-studio-hosted-mcp.yml` is active/queued (allowing at most 1 predecessor ONLY for a valid `dev_hop > 0` rolling handoff).
3. **Consecutive-failure cooldown guard (`AUTH_GUARD_COOLDOWN_ACTIVE`, exit `42`):** Blocks BEFORE login if `>= 2` consecutive failed authenticated runs occurred within the past `60` minutes (reset automatically by any `success`; manual `override_auth_cooldown=true` bypasses cooldown only, never the active overlap lock).
4. **Structured resume checkpoint (`resume_from_run_id`):** On any pre-login block or fail-closed auth stop, writes exact non-secret resume inputs to `$GITHUB_STEP_SUMMARY` so the interrupted development session (`dev_hours`, `dev_smoke_universe`, `dev_smoke_place`) can be resumed cleanly once the cooldown clears.

---

## 5. Real-Time MCP-Observable Runner Status Beacon (`/development/status` → `get_ci_status`)

GitHub Actions hides live job logs (HTTP 404) until a job exits, which previously prevented any remote MCP client (Antigravity / ChatGPT) from observing live auth prompts or blockers in real time.

- **Runner → Cloudflare Worker (`POST /development/status`):** OIDC-authenticated runner helper (`ci/https-mcp/status_reporter.py`) pushes strictly allowlisted enum payloads (`stage`, `classification`, `user_action`, `exit_code`, `wait_seconds`, short alphanumeric `signals` tags — max 12 items, `^[a-z0-9_]{1,40}$`). Any unrecognized field, URL, email, OTP, or arbitrary text is rejected locally AND rejected with HTTP 400 by `validRunnerStatus()` in `development_broker.mjs`. Beacon failures are strictly non-fatal.
- **Remote AI → Cloudflare Worker (`get_ci_status` MCP tool):** Always exposed as a static read-only tool even before `dev_runner.py` registers Studio. Returns `{runner_active, catalog_size, session_active, status, age_seconds}` from Durable Object persistent storage (24-hour TTL, survives DO eviction).
- **Remote-AI Login Resolution Flow (Compliant, Zero Bypass):**
  1. When `stage == "awaiting_device_approval"`, the calling AI immediately alerts the owner to approve on their trusted Roblox mobile app within `wait_seconds` (default 180s) — the same runner auto-resumes with zero restart.
  2. When `stage == "blocked"` with `CAPTCHA_CHALLENGE_CONFIRMED` (`31`) or `RATE_LIMIT_OR_LOCKOUT` (`32`), the AI stops cleanly without bypass, token copying, or blind retries and presents exact cooldown / official verification guidance.
  3. When `stage == "blocked"` with a non-CAPTCHA UI/selector diagnostic (`35`/`37`), the AI pulls the completed safe logs, fixes the selector with unit tests, and re-runs only after CI passes.
