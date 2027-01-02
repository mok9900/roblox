# Roblox Studio MCP 공동 작업 안내

## 작업을 시작하거나 이어받을 때

1. [Issue #1](https://github.com/mok9900/roblox/issues/1)의 최신 댓글과 원격 두 브랜치의 HEAD, [진행 중인 실행과 최근 결과](https://github.com/mok9900/roblox/actions)를 먼저 확인한다. 다음으로 [현재 상태](https://github.com/mok9900/roblox/blob/main/docs/TASK_STATE.md), [main 기록](https://github.com/mok9900/roblox/blob/main/docs/WORK_LOG.md), [Windows 기록](https://github.com/mok9900/roblox/blob/feature/studio-openai-tunnel-assisted/docs/WORK_LOG.md)을 읽는다. 이전 지시와 실제 실행 결과가 다르면 실행 번호와 시도를 대조한다.
2. 다른 작업자가 진행 중인 내용과 로컬 미커밋 변경을 보존한다. `main`은 HTTPS 릴레이와 실행 관리, `feature/studio-openai-tunnel-assisted`는 Windows Studio 준비와 인증을 담당한다. 두 브랜치를 합치거나 강제로 푸시하지 않는다. 다른 브랜치는 건드리지 않는다.
3. 변경, 테스트, 배포, 실패, 차단 또는 인계가 발생하면 **그때마다** 작업한 브랜치의 `docs/WORK_LOG.md` 맨 위에 새 항목을 넣는다. 한국 시각, 작업자, 기준 SHA, 변경 이유와 파일, 실행 링크와 시도, 확인 결과, 미확인 사항, 다음 행동을 남긴다. 공통 상태가 바뀌면 `main`의 `docs/TASK_STATE.md`도 갱신한다.
4. 해당 변경과 기록을 같이 커밋해 GitHub에 푸시한다. 나중에 나온 검증 결과는 후속 항목으로 올린다. 원격에서 커밋과 기록을 다시 읽고 반영을 확인한다. 다른 변경이 먼저 올라왔으면 최신 기록을 보존해 조정한다. 푸시 실패는 명시하고 로컬 기록만으로 공유 완료라 하지 않는다.
5. 공개 저장소다. 비밀번호, 쿠키, 토큰, 인증 코드, 이메일 주소, 인증 화면, 원문 로그는 기록하지 않는다. 작업 기록은 새 로그인이나 배포를 실행할 권한을 부여하지 않는다.

## 실행과 검증

- Studio는 GitHub 호스팅 Windows에서만 실행한다. 현재 경로는 `main`의 `roblox-workers-relay-dev.yml`과 HTTPS 릴레이다. `dev_hours=0`, `dev_allow_local_edits=false`로 한 머신에서 준비와 복구를 포함해 최대 358분을 쓴다. 취소와 종료 시각을 지키고 후속 머신을 자동으로 시작하지 않는다.
- 인증이 필요한 실행을 중복 시작하지 않는다. CAPTCHA 자동 풀이·우회, 토큰/쿠키 복사, 공개 포트 개방, 비밀값 로깅은 절대 금지한다.
- 소유자 직접 인증(noVNC): 2026-12-27 소유자 지시에 따라, Roblox 보안 챌린지(CAPTCHA/추가 인증)가 감지되면 GitHub 호스팅 Windows의 로컬 전용(`127.0.0.1` + 세션별 무작위 VNC 암호) TightVNC와 전용 Cloudflare Access 앱(`/auth/*`) + 세션별 256비트 임시 토큰(`vnc-v1` Durable Object)으로 임시 noVNC 뷰어를 열어 소유자가 브라우저에서 직접 공식 인증을 완료한다. 임시 URL은 소유자 인증된 `/mcp` 도구(`get_auth_viewer` / `get_ci_status`)로만 반환되며 공개 GitHub 로그에는 절대 출력되지 않는다. 인증 완료·취소·만료 즉시 토큰 폐기, WebSocket 종료, `tvnserver.exe` 종료 및 레지스트리 삭제 후 자동화가 재개된다.
- 기본 검증 대상은 로컬 `ci_only_baseplate_test`다. 사용자가 지정한 Universe `10754452512` / Place `111509469183927`는 기본 읽기 전용이며, 소유자의 명시적 opt-in(`dev_allow_all_tools=true` 또는 소유자 인증 `/mcp` `set_studio_access_mode`의 `mode="full"`)이 있을 때만 공식 Studio MCP 전체 도구(편집·`execute_luau`·`save_place`·`open_cloud_invoke`·`http_get` 포함)를 허용한다. 해당 실행과 시도가 일치하는 최신 `verified=true`, `source=official_studio_mcp`, `selected_place.status=opened`, 두 ID 및 현재 `read_only` 상태와 실조회 결과를 대조해야 대상 연결을 보고할 수 있다. CI 성공 또는 상태 신호만으로 연결을 선언하지 않는다.

## 참고 문서

- [안티그래비티 작업 지시문](https://github.com/mok9900/roblox/blob/main/docs/ANTIGRAVITY_PROMPT.md) · [연결 설정](https://github.com/mok9900/roblox/blob/main/docs/ANTIGRAVITY_SETUP.md)
- [같은 Windows 머신에서의 세션 유지](https://github.com/mok9900/roblox/blob/main/docs/SAME_JOB_SESSION.md) · [복구 절차](https://github.com/mok9900/roblox/blob/main/docs/RECOVERY.md)
- [Windows 구현 이력](https://github.com/mok9900/roblox/blob/feature/studio-openai-tunnel-assisted/.github/AI_HANDOFF_ROBLOX_MCP.md) · [이 브랜치의 이전 지침과 실험 이력](https://github.com/mok9900/roblox/blob/74789162dd391304b3932179556beb9ce1a44b87/AGENTS.md)
- 과거 자료의 버전과 재실행 순서는 당시 상황을 설명한다. 현재 작업 순서는 원격 실행 결과와 최신 진행 문서를 따른다.
