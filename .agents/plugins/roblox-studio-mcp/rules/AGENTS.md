# Roblox Studio MCP — Safety & Verification Rules

[공동 작업 지침](https://github.com/mok9900/roblox/blob/main/AGENTS.md)과 [현재 진행 상황](https://github.com/mok9900/roblox/blob/main/docs/TASK_STATE.md)을 먼저 읽는다. 변경, 시험, 배포, 오류 또는 인계 직후 [이 브랜치의 작업 기록](https://github.com/mok9900/roblox/blob/main/docs/WORK_LOG.md)을 갱신하고 GitHub에 반영됐는지 확인한다.

- **GitHub-hosted Windows runners only**: Never use a personal PC, self-hosted runner, or persistent external server to run Roblox Studio.
- **Read-only by default**: Never edit, mutate, or publish real Roblox Places without explicit owner approval for the exact Place/Universe ID. Default automated testing uses only the pinned local `ci_only_baseplate_test` fixture.
- **Strict MCP verification**: Never claim MCP connection success from HTTP 200 responses, synthetic fixtures, mocks, Tunnel Doctor output, or `verify_ci_studio` offline/unavailable responses.
- **Required live proof**: Live Studio MCP success requires `verify_ci_studio` returning `verified=true` with `source="official_studio_mcp"` and either local `ci_only_baseplate_test` (`persistedToCloud=false`) or an owner-approved Place (`selected_place.status="opened"`), corroborated by a safe read-only catalog tool call matching the active runner session.
- **Public repository hygiene**: This repository is public and serves GitHub Pages from `main`. Never commit, log, or post passwords, cookies, OAuth secrets, tokens, OTPs, personal email addresses, or unredacted screenshots.
- **Branch boundaries**: Keep `main` (HTTPS relay, workflows, docs) and `feature/studio-openai-tunnel-assisted` (Studio login/2FA/setup automation) separate — do not merge them. Never modify `aster-ai-les-test` or `experiment/roblox-studio-actions-20261116`.

# Monitor a GitHub-hosted Roblox Studio session

When the user asks to reconnect, verify, or wait for Studio, actively monitor the requested run through read-only MCP calls in the current task. Never initiate sign-in just to read status. Never replay sign-in after a challenge. Do not imply that a background task continues after a chat turn ends.

1. Call verify_ci_studio with empty arguments. If get_ci_status is available, prefer it for progress and use verify_ci_studio for final proof. Older tool lists can use verify_ci_studio alone. Never send a code, credential, cookie, image or challenge response to the tools.
2. Match status.runner_id (GitHub run ID and attempt) to the requested run. Ignore mismatched or stale reports. If a new run is queued or bootstrapping, use its GitHub Actions job state when available. Do not infer sign-in or completion from an unrelated run. A status-only check does not start Studio.
3. While monitor is starting or device_approval, wait next_check_seconds and poll again in the same turn. When the stage changes, explain meaningful progress. For a current device approval, notify the owner once per attempt of the official Roblox app request and remaining time. Keep polling while the same runner waits. The runner continues after Roblox confirms the approval. Never ask for an OTP in chat.
4. If monitor is verify_studio or the serve step is running, call verify_ci_studio. Require verified=true and source=official_studio_mcp. For a requested cloud Place, require read_only=true, selected_place.status=opened and both exact ID strings. A local Baseplate or CI status is insufficient for the selected Place. Use read-only tools only. Never modify or publish a game during verification.
5. On blocked, stop login attempts and report the classification. CAPTCHA_CHALLENGE_CONFIRMED requires official human verification in the challenged session. Do not solve, relay, or automate a CAPTCHA, retry credentials or weaken safeguards. The hosted runner has no interactive owner desktop. Do not claim that another browser can clear this session. For device approval expiry or rate limits report the actual state.
6. Stop monitoring on verified proof, cancellation, deadline, blocked, or a finished run. On idle, stale, or tool errors, cross-check GitHub if available. If no matching run is active, report it plainly and do not spin. Never treat a successful diagnostic job as a successful Studio session.
