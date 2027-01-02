# MCP Server & Plugin Inventory

> **Security notice:** This inventory omits all credentials, tokens, client secrets, and personal email addresses.

## 1. Antigravity MCP Servers

| Identifier | Server URL / Target | Transport | Auth Method | Config Location | Connection Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `roblox-studio-relay` | `https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp` | Streamable HTTP (JSON-RPC 2.0 `POST`) | Cloudflare Access Managed OAuth + DCR (`https://antigravity.google/oauth-callback` & `https://antigravity.google.com/oauth/callback` whitelisted 2026-12-26) | Global `~/.gemini/config/mcp_config.json` (active everywhere) + Workspace plugin `.agents/plugins/roblox-studio-mcp/mcp_config.json` | **Connected & Live Verified (Level 8 & 10)** — Run `#53270625706` (Worker v16 `0e56789d`, 12/12 parallel calls on Place `111509469183927`, `read_only=true`, `multi_edit` denied) |
| `cloudflare` (installed plugin) | `https://mcp.cloudflare.com/mcp` | Streamable HTTP | Cloudflare OAuth | Global Antigravity plugin (`cloudflare`) | Connected & verified (2026-12-26) |

## 2. ChatGPT Private Plugins (Legacy / Parallel Clients)

| Name | Version | Plugin ID (ChatGPT internal, not an MCP URL) | Transport / Backend | Status |
| :--- | :--- | :--- | :--- | :--- |
| `rstest` | 1.0.0 | `plugin_asdk_app_6b093db465288191bd730193801b9a9a` | Cloudflare HTTPS MCP Relay (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`), Access Managed OAuth | Historically verified end-to-end (Run `#46124366775`, 2026-11-28); Worker v16 (`0e56789d`) FIFO queue (`MAX_QUEUE=12`) + flexible `call_studio_tool` deployed for simultaneous Antigravity + ChatGPT use on live Run `#53270625706` (owner ChatGPT live check ready) |
| `roblox-studio-https` | 0.1.0 | `plugins_6b093c95b7848191afea3b2c733be5c4` | Same Cloudflare HTTPS MCP Relay endpoint (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`), DCR OAuth | Initial read-only HTTPS verification plugin; shares endpoint and OAuth configuration with `rstest` |
| `Roblox_Studio` | 1.0.0 | `plugin_asdk_app_6af977ff6cd8819197a693633993f550` | OpenAI Secure MCP Tunnel (`Roblox Studio MCP Auto Chatgpt with GitHub Action`) | **Blocked** — package exposes only `.app.json` and `.codex-plugin/plugin.json` aliases, not transport binding; returns `McpServerError: Tunnel-client has not been seen for 300 seconds` even during healthy runner control-plane polling. Requires signed-in ChatGPT/OpenAI Platform UI rebinding. |

## 3. Supporting Infrastructure Mapping (ChatGPT → Antigravity)

| Previous ChatGPT Component | Role | Antigravity Equivalent | Status |
| :--- | :--- | :--- | :--- |
| GitHub Connector | Repo edits, Actions runs/logs, Issue #1 updates | Local `git` + GitHub CLI (`gh` v2.108.0) + authenticated GitHub REST API | Active & verified |
| Cloudflare Connector | Workers deploy, Durable Objects, Access OAuth config | Installed Antigravity `cloudflare` MCP plugin (`cloudflare_cloudflare`) | Active & verified |
| Gmail Connector | Read-only OTP retrieval during Roblox 2FA | GitHub Actions secrets (`GMAIL_OAUTH_*`) consumed by `ci/assisted/gmail_otp.py` inside hosted runner | Preserved intact (verified in Run `#47607869216`) |
| OpenAI Secure MCP Tunnel | ChatGPT-specific stdio tunnel | Retained in repo for ChatGPT; parallel universal access provided via Cloudflare HTTPS MCP Relay | Relay active; OpenAI Tunnel blocked on UI binding |
| TinyFish Browser | Browser interaction | Antigravity built-in `browser` subagent | Available |
| Plugin Creator | ChatGPT plugin packaging | Antigravity workspace plugin (`.agents/plugins/roblox-studio-mcp/`) & `mcp_config.json` | Configured |

## 4. Tool Schemas
Static relay tool schemas are recorded in [`docs/MCP_TOOL_SCHEMAS.json`](MCP_TOOL_SCHEMAS.json). Dynamic Studio MCP catalog schemas will be appended only after actual `tools/list` / `list_studio_tools` observation during a live hosted run.
