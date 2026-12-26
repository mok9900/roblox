# System Architecture — Cloud Roblox Studio MCP

## Target & Active Architecture

The production path runs official Roblox Studio on ephemeral GitHub-hosted Windows Actions runners (`windows-2022` / `windows-2025`) and bridges its official `mcp.bat` stdio MCP server through an owner-authenticated Cloudflare Workers HTTPS MCP Relay (`roblox-mcp`).

```mermaid
flowchart LR
    AG["Google Antigravity\n(.agents/plugins/roblox-studio-mcp)"] -->|"HTTPS Streamable HTTP\n(Access Managed OAuth + DCR)"| CFA["Cloudflare Access\n(Roblox MCP private OAuth)"]
    CG["ChatGPT\n(rstest / roblox-studio-https)"] -->|"HTTPS Streamable HTTP\n(Access Managed OAuth + DCR)"| CFA
    CFA -->|"Verified Cf-Access-Jwt-Assertion"| W["Cloudflare Worker\n(roblox-mcp v10)\n/mcp & /development/*"]
    W -->|"SQLite-backed State\n& Request Serialization"| DO["Durable Object\n(Relay: development-v2)"]
    RUNNER["GitHub-hosted Windows Runner\n(windows-2022 / windows-2025)\nci/https-mcp/dev_runner.py"] -->|"Outbound HTTPS Poll/Result\n(GitHub OIDC JWT)"| W
    RUNNER -->|"Persistent stdio JSON-RPC\n(quote-free launcher)"| MCP["Official Roblox Studio MCP\n(%LOCALAPPDATA%\\Roblox\\mcp.bat)"]
    MCP -->|"Authenticated local WS\n(StudioMCP auth.token)"| STUDIO["Official Roblox Studio\n(ci_only_baseplate_test or\nowner-approved Place)"]

    CG_T["ChatGPT\n(Roblox_Studio app)"] -.->|"BLOCKED:\nApp-to-Tunnel binding\n(300s absent)"| OAI["OpenAI Secure MCP Tunnel\n(tunnel-client)"]
    OAI -.->|"Optional legacy path"| MCP
```

## Core Components

### 1. Clients & Multi-Client Mediation
- **Google Antigravity**: Connects via workspace plugin `.agents/plugins/roblox-studio-mcp/mcp_config.json` (`serverUrl`: `https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`) using Streamable HTTP + Cloudflare Access Managed OAuth (DCR).
- **ChatGPT (`rstest` / `roblox-studio-https`)**: Connects to the exact same Worker `/mcp` endpoint using Cloudflare Access Managed OAuth.
- **Session mediation**: Because the Durable Object (`development-v2` in `ci/https-mcp/development_broker.mjs`) serializes in-flight tool requests to the active verified runner and fences stale generations, both Antigravity and ChatGPT safely share a single active Studio MCP instance without concurrent stdio corruption.

### 2. Edge Relay & Auth (`ci/https-mcp/worker.mjs`, `development_broker.mjs`)
- Deployed as Cloudflare Worker `roblox-mcp` (v10) on `https://roblox-mcp.parcel-mcp-seojun.workers.dev`.
- `/mcp`: Requires verified Cloudflare Access JWT matching the configured owner email; accepts `POST` JSON-RPC 2.0 (`initialize`, `ping`, `tools/list`, `tools/call`, notifications→202). Exposes static tools (`verify_ci_studio`, `list_studio_tools`, `call_studio_tool`) plus the active runner's verified read-only catalog tools.
- `/development/*` and `/runner/*`: Authenticated via GitHub Actions OIDC JWT verified against GitHub JWKS, pinned to exact issuer, audience, repository ID (`911533556`), workflow path, `refs/heads/main`, and GitHub-hosted runner environment.
- Durable storage reconstructs active runner registration and generation fencing across DO evictions.

### 3. Dual-Branch GitHub Actions Execution Model
`main` and `feature/studio-openai-tunnel-assisted` are intentionally separated and **must not be merged**:
1. `.github/workflows/roblox-workers-relay-dev.yml` runs on `main` (`workflow_dispatch`, up to 360 min job ceiling / ~358 min active budget when `dev_hours=0`).
2. Step 1 checks out `feature/studio-openai-tunnel-assisted` for `ci/assisted/*` (display expansion to 1920x1080, Edge callback policy, official Roblox Studio installation, official login & Gmail read-only 2FA, pinned local `ci_only_baseplate_test` open, first-party `AssistantSettings/<userid>.json` `mcp-server.enabled=true` opt-in, Studio restart to generate official `mcp.bat`, and `StudioMCP/auth.token` priming).
3. Step 2 checks out `main` into `_relay/` and copies `ci/https-mcp/*.py` (`dev_runner.py`, `runner.py`, `studio_session.py`, `place_open.py`, `bridge.py`).
4. Before any Roblox login, `dev_runner.py --validate-only`, Worker `/development/preflight` (GitHub OIDC), and Gmail read-only token preflight must all succeed.
5. After `session.ps1` exits at `STUDIO_MCP_SETUP_AND_TUNNEL_DOCTOR_VERIFIED` (`ROBLOX_MCP_SETUP_ONLY=1`), secrets (`ROBLOX_USERNAME`, `ROBLOX_PASSWORD`, tunnel credentials) are cleared from the environment and `dev_runner.py` starts a persistent stdio bridge to official `mcp.bat`, verifies the exact target Studio instance (local Baseplate or owner-selected Place), registers with `development-v2`, and serves requests until the bounded deadline.

### 4. Legacy OpenAI Secure MCP Tunnel Path
- Retained intact (`roblox-studio-hosted-mcp.yml`, `roblox-tunnel-isolated-probe.yml`, `roblox-tunnel-metadata-check.yml`).
- Control-plane polling and runtime tunnel identity (`Roblox Studio MCP Auto Chatgpt with GitHub Action`) were independently verified, but ChatGPT's private `Roblox_Studio` custom app binding cannot be inspected or modified programmatically and currently fails with `Tunnel-client has not been seen for 300 seconds`.
