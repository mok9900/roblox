# Roblox Studio MCP — Safety & Verification Rules

- **GitHub-hosted Windows runners only**: Never use a personal PC, self-hosted runner, or persistent external server to run Roblox Studio.
- **Read-only by default**: Never edit, mutate, or publish real Roblox Places without explicit owner approval for the exact Place/Universe ID. Default automated testing uses only the pinned local `ci_only_baseplate_test` fixture.
- **Strict MCP verification**: Never claim MCP connection success from HTTP 200 responses, synthetic fixtures, mocks, Tunnel Doctor output, or `verify_ci_studio` offline/unavailable responses.
- **Required live proof**: Live Studio MCP success requires `verify_ci_studio` returning `verified=true` with `source="official_studio_mcp"` and either local `ci_only_baseplate_test` (`persistedToCloud=false`) or an owner-approved Place (`selected_place.status="opened"`), corroborated by a safe read-only catalog tool call matching the active runner session.
- **Public repository hygiene**: This repository is public and serves GitHub Pages from `main`. Never commit, log, or post passwords, cookies, OAuth secrets, tokens, OTPs, personal email addresses, or unredacted screenshots.
- **Branch boundaries**: Keep `main` (HTTPS relay, workflows, docs) and `feature/studio-openai-tunnel-assisted` (Studio login/2FA/setup automation) separate — do not merge them. Never modify `aster-ai-les-test` or `experiment/roblox-studio-actions-20261116`.
