# Google Antigravity MCP Setup Guide

This guide configures Google Antigravity to connect directly to the owner-authenticated Cloudflare HTTPS MCP Relay (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`).

## 1. Workspace Configuration (Recommended — Already Included)
1. Clone or open the project repository at:
   `C:\Users\PC\.gemini\antigravity\scratch\roblox`
2. Set that directory as your **active Antigravity workspace**.
3. The repository provides a project-scoped Antigravity plugin so other workspaces remain unaffected:
   - [`.agents/plugins/roblox-studio-mcp/plugin.json`](../.agents/plugins/roblox-studio-mcp/plugin.json)
   - [`.agents/plugins/roblox-studio-mcp/mcp_config.json`](../.agents/plugins/roblox-studio-mcp/mcp_config.json)
   - [`.agents/plugins/roblox-studio-mcp/rules/AGENTS.md`](../.agents/plugins/roblox-studio-mcp/rules/AGENTS.md)

Configured server definition:
```json
{
  "mcpServers": {
    "roblox-studio-relay": {
      "serverUrl": "https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp"
    }
  }
}
```

## 2. Authenticate via Cloudflare Access OAuth
1. Open Antigravity Settings → **Customizations** → **MCP Servers** (or **Additional Options (...) → MCP Servers**).
2. Locate **`roblox-studio-relay`** and click **Authenticate**.
3. Sign in through Cloudflare Access using the **authorized account owner identity**.
4. Complete the OAuth redirect callback back into Antigravity.

## 3. Verify Connection States

### When No GitHub-Hosted Runner Is Active (Auth Path Check Only)
- Expected discovered tools: `verify_ci_studio`, `list_studio_tools`, `call_studio_tool`.
- Calling `verify_ci_studio({})` should return:
  `"Live CI Studio verification unavailable; no connection claimed."`
- This verifies the Antigravity → Cloudflare Access → Worker authentication path (not live Studio connectivity).

### When a GitHub-Hosted Runner Session Is Active (Live Verification)
- `verify_ci_studio({})` returns `verified=true`, `source="official_studio_mcp"`, and either:
  - Local fixture: `matching_local_fixtures=1` (`ci_only_baseplate_test`, `persistedToCloud=false`), or
  - Approved cloud Place: `selected_place.status="opened"` matching the approved Place/Universe ID.
- `list_studio_tools({})` returns the live verified read-only Studio MCP catalog tools.
- Call one safe read-only catalog tool (such as `list_roblox_studios`) to confirm the exact Studio instance matches the active runner.

## 4. Troubleshooting & Fallbacks
- **Workspace plugin not discovered:** If Antigravity does not load `.agents/plugins/roblox-studio-mcp/mcp_config.json` after opening the workspace, add the same `roblox-studio-relay` entry to global `~/.gemini/config/mcp_config.json` without removing any existing entries.
- **OAuth `redirect_uri` / DCR error:** Cloudflare Access currently whitelists `https://antigravity.google/oauth-callback`. If Antigravity uses a dynamic `http://localhost:<port>/...` or `127.0.0.1` callback, enable `allow_any_on_loopback` and `allow_any_on_localhost` on the `Roblox MCP private OAuth` Access app (the owner-email allowlist remains enforced) and re-authenticate.
- **HTTP `403 Origin denied`:** Indicates Antigravity sent an `Origin` header outside the Worker's allowlist (`ci/https-mcp/worker.mjs`); update the allowlist and redeploy the Worker after tests pass.
- **Tools not visible in an existing conversation:** Start a fresh conversation inside the `C:\Users\PC\.gemini\antigravity\scratch\roblox` workspace after authenticating so Antigravity refreshes discovered MCP tools.
