# Google Antigravity MCP Setup Guide

This guide configures Google Antigravity to connect directly to the owner-authenticated Cloudflare HTTPS MCP Relay (`https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp`).

## 1. Verified Config Paths & Schema (Antigravity App / CLI / IDE)
Official Antigravity MCP configuration paths:
- **Global (applies across all conversations, including `outside-of-project`):** `~/.gemini/config/mcp_config.json` (`C:\Users\PC\.gemini\config\mcp_config.json` on Windows)
- **Workspace standalone:** `<workspace>/.agents/mcp_config.json`
- **Workspace plugin:** `<workspace>/.agents/plugins/roblox-studio-mcp/mcp_config.json` (only discovered when the repository is opened as an active Antigravity Project)

Standard Streamable HTTP schema:
```json
{
  "mcpServers": {
    "roblox-studio-relay": {
      "serverUrl": "https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp"
    }
  }
}
```
(`serverUrl` is the primary field; `url` is also accepted. Legacy `httpUrl` and `sseUrl` are unsupported.)

### Current Machine Configuration (2026-12-26)
- **Global config (`~/.gemini/config/mcp_config.json`)**: Configured with `roblox-studio-relay` and refreshed via the running Antigravity Language Server (`RefreshMcpServers` HTTP 200) while preserving all existing plugins. This ensures `roblox-studio-relay` appears under **Plugins → Installed → MCP Servers** even when a conversation runs outside a project (`projectId: "outside-of-project"`).
- **Repository plugin (`.agents/plugins/roblox-studio-mcp/`)**: Kept in version control (`plugin.json`, `mcp_config.json`, `rules/AGENTS.md`) and verified discoverable via `GetAllPlugins` when `C:\Users\PC\.gemini\antigravity\scratch\roblox` is opened as a Project (namespaced as `roblox-studio-mcp_roblox-studio-relay`).

## 2. Authenticate via Cloudflare Access OAuth
1. In the Antigravity App, open **Plugins → Installed** (ensure **Settings → General → Interface Layout** is set to **Software Engineering** so the **MCP Servers** section is shown).
   - *Note:* Per official Antigravity App docs, a remote MCP server added directly to `~/.gemini/config/mcp_config.json` that requires sign-in may require a UI refresh or desktop app restart if it does not immediately appear under **MCP Servers**.
   - Alternatively, you can click **Add MCP Server (+)** → **+ Custom** and enter `https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp` (name `roblox-studio-relay`, OAuth client **Automatic**).
2. Under **MCP Servers**, click **Authenticate** next to **`roblox-studio-relay`**.
3. Complete sign-in in your browser using the **authorized account owner identity** in Cloudflare Access.
4. Copy the authorization code displayed after redirect (`https://antigravity.google/oauth-callback`), paste it into **Enter authorization code** in Antigravity, and click **Submit**.
5. Once authenticated, Antigravity caches discovered tool schemas under `~/.gemini/antigravity/mcp/roblox-studio-relay/` and tokens in `~/.gemini/antigravity/mcp_oauth_tokens.json`.

## 3. Verify Connection States

### When No GitHub-Hosted Runner Is Active (Auth Path Check Only)
- Expected discovered tools: `verify_ci_studio`, `list_studio_tools`, `call_studio_tool`.
- Calling `verify_ci_studio({})` returns:
  `"Live CI Studio verification unavailable; no connection claimed."`
- This verifies the Antigravity → Cloudflare Access → Worker authentication path (not live Studio connectivity).

### When a GitHub-Hosted Runner Session Is Active (Live Verification)
- `verify_ci_studio({})` returns `verified=true`, `source="official_studio_mcp"`, and either:
  - Local fixture: `matching_local_fixtures=1` (`ci_only_baseplate_test`, `persistedToCloud=false`), or
  - Approved cloud Place: `selected_place.status="opened"` matching the approved Place/Universe ID (`read_only=true`).
- `list_studio_tools({})` returns the live verified read-only Studio MCP catalog tools.
- Call one safe read-only catalog tool (such as `list_roblox_studios`) to confirm the exact Studio instance matches the active runner.

## 4. Troubleshooting & Fallbacks
- **OAuth redirect URIs:** Both official Antigravity redirect URIs (`https://antigravity.google/oauth-callback` for App/CLI/IDE and `https://antigravity.google.com/oauth/callback` for Remote Agents) are whitelisted in Cloudflare Access DCR `allowed_uris`.
- **Protected Resource & AS Metadata verified (2026-12-26):** Cloudflare Access exposes RFC 9728 `resource_metadata` matching `https://roblox-mcp.parcel-mcp-seojun.workers.dev/mcp` and RFC 7591 `registration_endpoint` with PKCE `S256`.
- **HTTP `403 Origin denied`:** Indicates an unexpected `Origin` header blocked by `ci/https-mcp/worker.mjs`; update the allowlist, run unit tests, and redeploy the Worker.
- **Tools not visible in an existing conversation:** After OAuth sign-in succeeds, either reload MCP servers or open a conversation in the `C:\Users\PC\.gemini\antigravity\scratch\roblox` Project so Antigravity exposes the newly cached tool schemas.
