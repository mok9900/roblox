# Security & Privacy Controls

## 1. Public Repository & GitHub Pages Exposure
- Repository `mok9900/roblox` is **Public**, and GitHub Pages builds directly from `main`.
- **Never commit, print, or post in Issues/Artifacts:**
  - Roblox passwords or session cookies
  - Gmail OAuth Client Secret, Access Tokens, Refresh Tokens, or actual OTP codes
  - OpenAI Tunnel runtime keys or registration credentials
  - Cloudflare API tokens, account/policy identifiers, or Access JWT assertions
  - Personal email addresses or unredacted credential-bearing screenshots

## 2. Authentication & Authorization Architecture

### Client → Cloudflare Edge (`/mcp`)
- Protected by Cloudflare Access application **`Roblox MCP private OAuth`** (Managed OAuth + Dynamic Client Registration).
- Access policy enforces strict **owner-only email allowlist**; unauthorized callers receive HTTP `401` with `WWW-Authenticate` discovery metadata.
- Worker `ci/https-mcp/worker.mjs` independently re-verifies the `Cf-Access-Jwt-Assertion` signature (via Cloudflare Access certs JWKS), issuer, audience, expiration, and exact owner email match (`CF_ACCESS_ALLOWED_EMAIL`).
- Redirect URI allowlist (`dynamic_client_registration.allowed_uris`):
  - `https://chatgpt.com/connector_platform_oauth_redirect`
  - `https://chatgpt.com/connector/oauth/*`
  - `https://antigravity.google/oauth-callback` (added 2026-12-26 for local App/CLI/IDE)
  - `https://antigravity.google.com/oauth/callback` (added 2026-12-26 for Remote Agents)
  - `allow_any_on_localhost`: `false`, `allow_any_on_loopback`: `false` (owner-only Access email policy always enforced).
- Origin check: Requests with an `Origin` header are restricted to `https://chatgpt.com` or the Worker origin (non-browser clients without `Origin` are permitted).

### GitHub Runner → Cloudflare Edge (`/development/*`, `/runner/*`)
- Authenticated exclusively with short-lived **GitHub Actions OIDC JWTs** verified against `https://token.actions.githubusercontent.com/.well-known/jwks`.
- Enforced claim pinning (`worker.mjs`):
  - Exact issuer (`https://token.actions.githubusercontent.com`) and audience (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/runner`)
  - Exact repository ID (`911533556`, `mok9900/roblox`)
  - Exact workflow reference (`roblox-workers-relay-dev.yml@refs/heads/main`, `roblox-workers-relay-live.yml@refs/heads/main`, or `roblox-workers-relay-test.yml@refs/heads/main`)
  - Official GitHub-hosted runner environment only (`runner_environment == "github-hosted"`).

### Runner-Side Secret Isolation
- Secrets (`ROBLOX_USERNAME`, `ROBLOX_PASSWORD`, `GMAIL_OAUTH_*`, `OPENAI_TUNNEL_*`) are injected only from GitHub Actions Secrets and never written to repo files or logs.
- Before launching `dev_runner.py` / `runner.py`, sensitive env vars are explicitly cleared (`''`) so child MCP stdio processes cannot inherit account or tunnel secrets (verified in `test_bridge.py::test_secret_environment_not_inherited`).
- StudioMCP local WebSocket token enforcement (`%LOCALAPPDATA%\Roblox\StudioMCP\auth.token`) is preserved intact via first-party priming (`bootstrap-studio-mcp-auth.ps1`), never disabled.

## 3. Operational Boundaries
- Official Roblox login and 2FA flows are respected; confirmed CAPTCHA (`exit 31`), rate limiting (`exit 32`), passkey/security key (`exit 34`), Quick Login (`exit 34`), and unclassified embedded iframes (`exit 35`) fail closed with zero bypass, zero CAPTCHA solving, and zero auth cookie/token copying.
- Quick Login 6-character codes grant full account access and are strictly prohibited from being logged in public GitHub Actions logs, Issues, or Artifacts.
- Read-only by default: automated verification uses only the pinned local `ci_only_baseplate_test` fixture; cloud Places open in `read_only=true` mode by default. Full official Studio MCP tool access (including edits, `execute_luau`, `save_place`, `open_cloud_invoke`, `http_get`, and all ~50 official Studio MCP tools) is enabled **only** via explicit owner opt-in (`dev_allow_all_tools=true` workflow dispatch input or owner-authenticated `/mcp` `set_studio_access_mode` live toggle when `dev_allow_runtime_mode_switch=true`), and automatically disables rolling handoff (`successor_payload=None`).
- Dual-layer duplicate login & retry protection: fixed workflow concurrency (`rs-dev-initial-0`) plus cross-workflow overlap lock and 60-minute consecutive-failure cooldown (`ci/https-mcp/auth_guard.py`) executed before any Roblox authentication. See [`docs/AUTH_ARCHITECTURE.md`](AUTH_ARCHITECTURE.md).
