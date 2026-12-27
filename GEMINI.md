# GEMINI.md — Antigravity Project Guide (`mok9900/roblox`)

[공동 작업 지침](AGENTS.md)과 [현재 진행 상황](https://github.com/mok9900/roblox/blob/main/docs/TASK_STATE.md)을 먼저 읽는다. 변경, 시험, 배포, 오류 또는 인계 직후 [이 브랜치의 작업 기록](docs/WORK_LOG.md)을 갱신하고 GitHub에 반영됐는지 확인한다.

## Purpose
Operate official Roblox Studio MCP on **GitHub-hosted Windows Actions runners** (`windows-2022` / `windows-2025`) and expose verified, owner-authenticated MCP access to both **Google Antigravity** and **ChatGPT** via the Cloudflare HTTPS MCP Relay (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`).

## Mandatory Rules
1. **GitHub-hosted Windows only**: Never rely on a personal PC, self-hosted runner, paid VPS, or persistent host.
2. **Branch discipline**:
   - `main`: HTTPS relay (`ci/https-mcp/*`), live dispatch workflows, `.agents/plugins/roblox-studio-mcp/`, `docs/*`.
   - `feature/studio-openai-tunnel-assisted`: Studio setup, official login/2FA, Assistant preference opt-in (`ci/assisted/*`).
   - Do **not** merge `main` and `feature/studio-openai-tunnel-assisted`.
   - Do **not** touch `aster-ai-les-test` or `experiment/roblox-studio-actions-20261116`.
   - Never force-push.
3. **Public repo & GitHub Pages hygiene**: `main` is public and published via GitHub Pages. Never commit or log passwords, cookies, OAuth client secrets, tokens, OTPs, personal email addresses, or credential-bearing screenshots.
4. **Authentic MCP only**: Never fabricate `mcp.bat`, StudioMCP binaries, or mock responses; never bypass login/2FA; never claim live success from HTTP 200, Tunnel Doctor, or synthetic fixtures.
5. **Read-only by default**: Automated tests open only the pinned local `ci_only_baseplate_test` fixture. Real cloud Places require explicit owner approval and remain read-only unless explicitly authorized; never publish or mutate existing games.
6. **Non-overlapping runs**: Always check active/queued GitHub Actions runs before dispatching any authenticated workflow, and never retry failed logins without a grounded code fix.

## Key Pointers
- Work queue & history: [GitHub Issue #1](https://github.com/mok9900/roblox/issues/1)
- Root handoff: [`AGENTS.md`](AGENTS.md)
- Feature runbook: `.github/AI_HANDOFF_ROBLOX_MCP.md` on `feature/studio-openai-tunnel-assisted`
- Architecture & state: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`docs/AUTH_ARCHITECTURE.md`](docs/AUTH_ARCHITECTURE.md), [`docs/TASK_STATE.md`](docs/TASK_STATE.md), [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md), [`docs/KNOWN_ISSUES.md`](docs/KNOWN_ISSUES.md)
- Antigravity MCP config & setup: [`.agents/plugins/roblox-studio-mcp/mcp_config.json`](.agents/plugins/roblox-studio-mcp/mcp_config.json), [`docs/ANTIGRAVITY_SETUP.md`](docs/ANTIGRAVITY_SETUP.md)
- Operations & security: [`docs/RECOVERY.md`](docs/RECOVERY.md), [`docs/SECURITY.md`](docs/SECURITY.md), [`docs/MCP_INVENTORY.md`](docs/MCP_INVENTORY.md)
