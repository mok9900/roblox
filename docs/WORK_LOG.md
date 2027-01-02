# HTTPS 릴레이와 실행 관리 작업 기록

최신 항목을 위에 추가한다. [진행 상황](https://github.com/mok9900/roblox/blob/main/docs/TASK_STATE.md) · [다른 브랜치](https://github.com/mok9900/roblox/blob/feature/studio-openai-tunnel-assisted/docs/WORK_LOG.md) · [작성 지침](../AGENTS.md)

## 2027-01-02 18:47 KST · Antigravity · 소유자 승인 공식 Studio MCP 전체 도구 opt-in, 청크 DO 스토리지 및 실시간 `read_only ↔ full` 모드 전환 구현·Worker v17 무중단 배포

- 기준은 [main 093b0ca](https://github.com/mok9900/roblox/commit/093b0ca44762cbae706e97f55901daf65821ce21), [Windows 4e88ec4](https://github.com/mok9900/roblox/commit/4e88ec4), Worker **v17**(`a0c216c1-29b2-417d-a912-9b93581a7094`, 배포 `9f40a2f9-b372-450a-87a3-964b960cacb8`, 5개 모듈 SHA-256 검증·5개 바인딩 보존).
- 변경 이유 및 범위(소유자의 전체 도구 허용 및 향후 무재시작 전환 요구 반영):
  - `ci/https-mcp/studio_session.py`, `dev_runner.py`, `session_guard.py`, `bridge.py`, `runner.py`, `.github/workflows/roblox-workers-relay-dev.yml`:
    - `dev_allow_all_tools` opt-in(기본값 `false` 유지) 시 공식 `mcp.bat`이 노출하는 전체 Studio MCP 도구(~50개: `multi_edit`, `save_place`, `start_stop_play`, `execute_luau`, `open_cloud_invoke`, `http_get`, `insert_asset`, `generate_*` 등)를 지정 클라우드 Place 및 단일 머신 `dev_hours=0`(~358분)에서 허용(롤링 핸드오프 자동 비활성화).
    - `dev_allow_runtime_mode_switch`(기본 `true`) 시 향후 세션에서는 러너 재시작 없이 소유자 인증 `/mcp` 도구 `set_studio_access_mode`로 `read_only ↔ full` 실시간 전환 및 원자적 릴레이 재등록 지원.
    - `Child.send` 도구 호출 타임아웃 45초, `runner.py`/`dev_runner.py`/`studio_session.py` 대용량 입출력(인자 256KB, 응답 480KB) 지원.
  - `ci/https-mcp/development_broker.mjs`, `worker.mjs`:
    - 50개 전체 도구 카탈로그(~112KB)가 Cloudflare Durable Object 단일 키 128KiB 제한을 넘지 않도록 60KB 초과 시 자동 청크 저장(`development-state-v1:chunk:*`, 기존 v1 스냅샷 완전 호환), 본문/결과 한도 512KB/500KB 확장, `get_ci_status.access_mode` 노출, 중단 전체 권한 세션 120초 자동 대체 지원.
- 검증 결과:
  - 로컬 및 GitHub Actions 회귀 CI [Run #53280353102](https://github.com/mok9900/roblox/actions/runs/53280353102) **PASS** (Python 59/59 + Node 31/31 — 50개 도구 청크 DO 복원 및 무재시작 실시간 모드 전환 포함).
  - Worker v17 배포 직후 기존 활성 러너 [Run #53270625706](https://github.com/mok9900/roblox/actions/runs/53270625706) 무중단 확인(`get_ci_status`: `runner_active=true`, `access_mode="read_only"`, `verify_ci_studio`: `verified=true`).
- 미확인 및 다음 행동:
  - 현재 실행 중인 `#53270625706`은 메모리에서 이전 코드(`48f3b96`, `read_only` 고정)가 구동 중이므로 실제 클라우드 Place 전체 도구 활성화는 소유자 승인 후 `#53270625706`을 1회 재시작(`dev_allow_all_tools=true`)하여 적용·검증한다(이후 세션부터는 `set_studio_access_mode`로 재시작 없이 전환 가능).

## 2027-01-02 18:14 KST · Antigravity · 45분 경과 재검증(`Run #53270625706`) · Antigravity+ChatGPT 양쪽 동시 검증 완료 및 다음 세션 이어받기 준비

- 기준은 [main 73498b9](https://github.com/mok9900/roblox/commit/73498b982a7311392b672c2b738ce9e4463a2cee)(ChatGPT `rstest` 실조회 검증 반영), [Windows 4e88ec4](https://github.com/mok9900/roblox/commit/4e88ec4), Worker v16(`0e56789d`).
- 18:07 KST(기동 45분 경과) Antigravity 동시 4도구 재호출 검증: `verify_ci_studio`(`verified=true`, `matching_local_fixtures=0`, Place `10754452512`/`111509469183927`, `read_only=true`), `get_open_place_status`(`studio_id=030c7a67-...`), `get_studio_state`(`Edit`, `981MB`), `search_game_tree(ServerScriptService)`(`GDT_SummonServer`, `GDT_SummonTouch`, `GDT_ProfileStore`) 모두 정상 응답.
- 동일 활성 세션 [Run #53270625706](https://github.com/mok9900/roblox/actions/runs/53270625706)에서 ChatGPT `rstest`(16개 도구 · 11개 Studio 카탈로그, `73498b9`)와 Antigravity `roblox-studio-relay` **양쪽 동시 라이브 조회(Level 8 + Level 9 + Level 10 단일 Place)** 완료.
- 다음 세션 이어받기 준비:
  - 보안 정책상 Roblox 브라우저 쿠키·세션 토큰·Edge 프로필은 잡/머신 밖으로 내보내거나 저장하지 않음(동일 잡 내부에서만 `%RUNNER_TEMP%\RobloxMCP\BrowserProfile`과 비인증 `Checkpoint/relay.json` 유지).
  - [`docs/RECOVERY.md`](RECOVERY.md), [`docs/SAME_JOB_SESSION.md`](SAME_JOB_SESSION.md), [`docs/TASK_STATE.md`](TASK_STATE.md), [`docs/TEST_RESULTS.md`](TEST_RESULTS.md)를 Worker v16 롤백 정보, 120초 중단 세션 자동 대체, 단일 Studio 다음 세션 기동 프리셋(`dev_hours=0`, `10754452512`/`111509469183927`, `interactive_auth_on_challenge=true`, `resume_from_run_id=53270625706`) 및 Level 9 PASS 결과로 최신화.
  - 현재 활성 러너 [Run #53270625706](https://github.com/mok9900/roblox/actions/runs/53270625706)은 종료하지 않고 남은 최대 358분 예산까지 그대로 유지.

## 2027-01-02 KST · ChatGPT · rstest 도구 갱신 후 실제 조회 성공

- [실행 53270625706 · 1차](https://github.com/mok9900/roblox/actions/runs/53270625706)에서 ChatGPT의 rstest 도구 16개와 Studio 카탈로그 11개를 확인했다. 기록 기준 커밋은 2627317이다.
- 공식 MCP 검증에서 지정 플레이스가 읽기 전용으로 열렸고, 클라우드 Studio 한 개가 일치했다. 편집 모드 상태와 Workspace 및 ReplicatedStorage의 1단계 조회를 확인했다. 게임 수정 및 게시는 수행하지 않았다.
- 다음 호출 시 실행과 대상 ID를 다시 확인한다. 편집 권한은 활성화하지 않았다.

## 2027-01-02 17:26 KST · Antigravity · Worker v16 배포 및 단일 Studio 지정 Place(`10754452512`/`111509469183927`) 병렬·반복 라이브 검증 완전 통과 (`Run #53270625706` 활성 유지 중)

- 기준은 [main 48f3b96](https://github.com/mok9900/roblox/commit/48f3b9655615d44848a057be4656198dcf72a38a), [Windows b91f52a](https://github.com/mok9900/roblox/commit/b91f52af79fb14704ec8c8acdde5f8f0fb4b5cf0), Worker **v16**(`0e56789d-bdf4-4127-a2b1-22226600c363`, 배포 `4722634e-a205-4571-ab8a-32af27cfd95b`, 5개 모듈 SHA-256 검증·5개 바인딩 보존).
- 추가 수정 사항(이전 Run `#52099968910` noVNC 브라우저 테스트 로그 분석 기반):
  - `main` (`a82e01a`, `8bb784e`, `48f3b96`): 120초 이상 무응답한 중단 읽기 전용 세션을 신규 인증 러너가 안전 대체하도록 `development_broker.mjs` 보강, `auth_viewer_ui.mjs` 구형 `wsProtocols: ["binary"]` 제거 및 이전 소켓 `disconnect` 핸들러 가드(`if (rfb !== client) return;`), `vnc_broker.mjs` `persist()` 선행 및 `rfb_ended` 전파. GitHub CI [Run #53270111640](https://github.com/mok9900/roblox/actions/runs/53270111640) 통과(Python 57/57 + Node 30/30).
  - `feature` (`b91f52a`): `vnc_session.py` 브라우저 WS `101`/`onopen` 대기 0.15초, 무비밀 RFB 핸드셰이크 상태 로그(`VNC_RFB_HANDSHAKE_STARTED`/`VERIFIED`/`STREAM_ENDED`) 및 `rfb_ended` 송신 추가. Windows 7-job CI [Run #53270556260](https://github.com/mok9900/roblox/actions/runs/53270556260) 통과(Python 201/201).
- 실전 검증 [Run #53270625706 · 1차](https://github.com/mok9900/roblox/actions/runs/53270625706) (Job `164970179550`, `dev_hours=0`, 최대 ~358분 활성 유지 중):
  - Gmail OAuth 2FA 자동 통과 → `OPAQUE_STUDIO_UI_EDITFILE_VERIFYING` → `priming_official_mcp` → `opening_place` → `retire_prior_studios`로 부트스트랩 로컬 Baseplate 정리 → `registered`(`catalog_size=11`)까지 자동 완주.
  - **동시 병렬 호출(4개씩 3회, 총 12회) 100% 성공 / `409 Busy` 0건 / `wrong or stale studio ID` 0건**:
    - `verify_ci_studio` 반복 3회(등록 직후~2분+ 경과) 모두 `{"verified": true, "matching_local_fixtures": 0, "source": "official_studio_mcp", "selected_place": {"status": "opened", "universe_id": "10754452512", "place_id": "111509469183927"}, "read_only": true}` 유지(이중 Studio 슬롯 경합 완전 해소 확인).
    - `list_roblox_studios` 및 `get_open_place_status`: 단일 클라우드 Studio(`030c7a67-0ad7-4fe3-b549-453becedc141`, Place `111509469183927`, `mode="Edit"`, `persistedToCloud=true`)만 일관 반환.
    - `get_studio_state`, `search_game_tree(Workspace, datamodel_type="Edit", max_depth=1)`, `search_game_tree(ReplicatedStorage, datamodel_type="Edit", max_depth=1)`(`ReplicatedStorage.GDT_Summon` 확인), `get_console_output` 모두 실데이터 반환.
    - 읽기 전용 보호 실검증: `multi_edit` 호출 시 `Tool denied`로 차단 확인(원본 Place 미수정).
- 남은 미검증 항목: ① 지금 활성 상태인 Run `#53270625706` 세션에 대한 **소유자 ChatGPT `rstest` 라이브 호출(Level 9)**(Worker v16 FIFO 큐 덕분에 Antigravity와 동시 사용 가능), ② Worker v16 + `feature@b91f52a` 반영 후 실제 브라우저 noVNC 원격 화면 표시·입력 검증(이번 실행은 Gmail 2FA 자동 통과로 CAPTCHA 미발동; 추후 챌린지 발생 시 또는 별도 `vnc_smoke`로 검증). 러너 `#53270625706`은 종료하지 않고 계속 유지함.

## 2026-12-27 19:43 KST · Antigravity · 단일 Studio 인스턴스 전환(이전 로컬 창 정리) 및 Antigravity·ChatGPT 동시 호출 요청 큐(Worker v14) 구현

- 기준은 [main 2dff60a](https://github.com/mok9900/roblox/commit/2dff60aed23e407e76c630c4d1d77d5bdf071b71), [Windows 8ba4e04](https://github.com/mok9900/roblox/commit/8ba4e0417ce47c99c47c08f8f846d3317674d17e).
- 근본 원인 분석(Run `#52090513230` 후속 관찰):
  1. **이중 `RobloxStudioBeta.exe` 슬롯 경합**: 부트스트랩 로컬 Baseplate(`1c82670d-...`)를 닫지 않은 채 `--task EditPlace`(`ee9dde6b-...`, Place `111509469183927`)를 추가 실행하면, 공식 `StudioMCP.exe`의 단일 호스트 슬롯을 약 60초 뒤 로컬 Baseplate가 다시 점유하여 `verify_ci_studio`가 `verified=false`(`matching_local_fixtures=1`)로 떨어지고 지정 Place 도구 호출이 `wrong or stale studio ID`로 차단되며 `session_health.py` 창 개수(`len(windows)!=1`) 판정도 `unknown`이 된다.
  2. **동시 클라이언트 `409 Busy` 충돌**: Antigravity(`roblox-studio-relay`)와 ChatGPT(`rstest`)가 동시에 또는 병렬로 MCP 도구를 호출할 때 `DevelopmentBroker.request()`가 대기열 없이 즉시 `409 Busy`를 반환하고 러너 폴링 간격이 5초 고정이라 다중 호출이 실패했다.
- 수정 사항(`main`):
  - `ci/https-mcp/place_open.py`: `launch_place()` 실행 직전 기존 `RobloxStudioBeta.exe` `(pid, create_time)` 집합을 기록하고, 신규 지정 Place Studio가 `opened` 검증되는 즉시(또는 신규 Studio 프로세스 생존 확인 하에 35초 폴백 시) 이전 부트스트랩 Studio 프로세스만 안전 종료(`retire_prior_studios`)하여 단일 지정 Place Studio만 `StudioMCP.exe`에 연결되도록 보장.
  - `ci/https-mcp/studio_session.py`, `ci/https-mcp/dev_runner.py`: 라이브 세션 일시적 빈 스냅샷 재시도(최대 3회, 1.5초 간격), `verify_ci_studio` 라이브 `startup_wait=10`, 요청 직후 20초간 고속 폴링(`0.25s`, 유휴 `2.5s`) 적용.
  - `ci/https-mcp/development_broker.mjs`, `ci/https-mcp/worker.mjs`: 최대 12개 FIFO 요청 대기열(`MAX_QUEUE=12`) 추가로 Antigravity + ChatGPT 동시/병렬 요청을 `409 Busy` 없이 순서대로 직렬 처리(롤링 핸드오프·타임아웃·편집 격리 펜싱 유지), MCP `initialize`에 `2024-11-05` 호환 추가 및 `call_studio_tool` 무인자(`arguments` 생략 시 `{}`) 허용.
  - `ci/https-mcp/test_studio_session.py`, `ci/https-mcp/test_worker.mjs`: 이전 Studio 정리·라이브 스냅샷 재시도·동시 다중 클라이언트 FIFO 직렬화 단위 테스트 추가.

## 2026-12-27 19:09 KST · Antigravity · 실전 Studio MCP 연결 및 지정 Place(`10754452512`/`111509469183927`) Antigravity 라이브 검증 성공

- 기준은 [main a66ae3f](https://github.com/mok9900/roblox/commit/a66ae3fcad4a20c513be3d2bf283da59a6904cdf), [Windows 8ba4e04](https://github.com/mok9900/roblox/commit/8ba4e0417ce47c99c47c08f8f846d3317674d17e), Worker v13(`e0309e14`).
- 실전 실행 [Run #52090513230 · 1차](https://github.com/mok9900/roblox/actions/runs/52090513230) (Job `161067974040`, `dev_hours=0`, 최대 ~358분 유지 중):
  - 별도 CAPTCHA 없이 네이티브 로그인 + Gmail OAuth 2FA + `OPAQUE_STUDIO_UI_EDITFILE_VERIFYING`(exit 12 + 180초 타임아웃 수정) → 로컬 Baseplate 검증 → 공식 `mcp.bat`·`auth.token` 초기화 → Step 12 `success` → Step 13 `registered`(`catalog_size=11`)까지 자동 완주.
  - Antigravity `roblox-studio-relay` 실호출 검증(Level 8 & Level 10 부분):
    - `get_ci_status`: `runner_active=true`, `catalog_size=11`, `runner_id="52090513230:1"`, `stage="registered"`.
    - `verify_ci_studio`: `{"verified": true, "matching_local_fixtures": 0, "source": "official_studio_mcp", "selected_place": {"status": "opened", "universe_id": "10754452512", "place_id": "111509469183927"}, "read_only": true}` (동일 스냅샷에서 `get_studio_state` 읽기 성공 확인).
    - `get_open_place_status`: `status="opened"`, `studio_id="ee9dde6b-22b3-49aa-9838-315b53307a7b"`, `mode="Edit"`, Place `111509469183927`.
    - `list_studio_tools`: 공식 Studio MCP 11개 도구 실제 스키마 확보 → `docs/MCP_TOOL_SCHEMAS.json`에 반영(`live_catalog_observed=true`, `live_catalog_run_id="52090513230"`).
    - `list_roblox_studios` + `search_game_tree(path="Workspace", max_depth=1)` 읽기 전용 호출 성공(`CI_Only_Baseplate_Test.rbxlx`, `persistedToCloud=false`, `Workspace/Camera/Baseplate/Terrain` 실제 DataModel 반환).
- 새로 관찰된 현상: 로컬 Baseplate(`1c82670d-...`)와 클라우드 Place(`ee9dde6b-...`) 두 Studio 창이 동시에 떠 있을 때 `StudioMCP.exe`의 `list_roblox_studios` 스냅샷이 간헐적으로 한쪽 인스턴스만 노출하거나 일시적으로 빈 목록을 반환해, 직후 다른 `studio_id` 호출이 `wrong or stale studio ID`로 실패하는 경우가 관찰됨(후속 안정화 후보: 지정 Place 오픈 성공 후 불필요한 로컬 Baseplate 창 정리 또는 스냅샷 재시도).
- 남은 미검증 항목: ① 현재 살아 있는 Run `#52090513230` 세션에 대한 **ChatGPT `rstest` 라이브 호출(Level 9)**, ② 소유자 브라우저에서 실제 `/auth/viewer` 화면 표시·마우스/키보드 입력 및 CAPTCHA 발생 시 사용자 직접 인증 후 자동 재개(이번 실행은 Gmail 2FA로 자동 통과해 CAPTCHA 경로는 미발동; `vnc_smoke`로 브라우저 입력 검증 가능). 러너 `#52090513230`은 강제 종료하지 않고 계속 유지함.

## 2026-12-27 18:29 KST · Antigravity · Worker v13 배포, 7-job CI 및 라이브 무로그인 noVNC 스모크 통과

- 기준은 [main 6f095d0](https://github.com/mok9900/roblox/commit/6f095d04c2afd7dc01983e12ba88e9e3fdd0b9f8)과 [Windows 8ba4e04](https://github.com/mok9900/roblox/commit/8ba4e0417ce47c99c47c08f8f846d3317674d17e)다.
- Cloudflare Worker `roblox-mcp` **v13**(`e0309e14-208a-4b88-99cc-c39cd4f8dc17`, 배포 `d91c9480-9e8c-4fdb-810b-3e7d5dcec472`, 5개 ES 모듈 SHA-256 일치 확인) 배포 완료. 기존 4개 바인딩 보존 + 전용 `/auth` Access 앱(`Roblox MCP Direct Auth Viewer`)용 `CF_ACCESS_AUTH_AUD` 추가. 롤백 대상은 v11(`7888800e-c3e2-48c6-8c49-c78ba758c5d7`).
- 보안 게이트 실검증: 비인증 `GET /auth/viewer` → Cloudflare Access `302` 리다이렉트 차단, 비인증 `POST /runner-vnc/open` → `401 Unauthorized`, `novnc-rfb.min.js` GitHub Raw/Pages 양쪽 SHA-256 `682acb49...` 일치 확인(`.gitattributes`로 Windows LF 보존 수정).
- 클라우드 CI 통과:
  - [Windows 7-job CI #52086936668](https://github.com/mok9900/roblox/actions/runs/52086936668) (`feature@8ba4e04`): 7/7 통과 (신규 `vnc-loopback-smoke` Job `161056454316`에서 TightVNC 2.8.85 SHA-256·서명·로컬 RFB 3.8 인증·정리 5초 내 검증).
  - [HTTPS 회귀 #52087902755](https://github.com/mok9900/roblox/actions/runs/52087902755) (`main@6f095d0`): Python 55/55 + Node 28/28 통과.
  - [라이브 무로그인 RS noVNC smoke #52087866132](https://github.com/mok9900/roblox/actions/runs/52087866132) (Job `161059436447`): `1920x1080` 확장 → `VNC_SERVER_READY` → `VNC_LOOPBACK_RFB_VERIFIED` → `VNC_LOCAL_SERVER_VERIFIED(loopback_only=true, vnc_auth=true)` → `VNC_RELAY_SESSION_OPENED` → `VNC_RELAY_WS_CONNECTED` → 60초 정상 유지 → `VNC_SESSION_CLEANED_UP` + `VNC_FORCE_CLEANUP_COMPLETE`, 공개 로그 토큰 유출 `False` 확인.
- 미확인 항목 및 다음 행동: Antigravity `roblox-studio-relay` 24시간 OAuth 재인증 후 ① `get_auth_viewer` 실호출 및 브라우저 noVNC 화면/입력 검증, ② 실전 `roblox-workers-relay-dev.yml`(`dev_hours=0`, 지정 Place `10754452512`/`111509469183927`) 실행 → 필요 시 사용자 noVNC 직접 인증 → 자동화 재개 → Antigravity 및 ChatGPT `rstest` 공식 Studio MCP 실호출 검증.

## 2026-12-27 18:18 KST · Antigravity · Cloudflare Access + noVNC 사용자 직접 인증 릴레이 구현

- 기준은 [main 2bce667](https://github.com/mok9900/roblox/commit/2bce667a8cd350fc82a2fe39b34855f176d438e6)과 [Windows 4adde85](https://github.com/mok9900/roblox/commit/4adde857184939a9c18723d193225b1523bcb132)다.
- 변경 이유: 소유자 지시에 따라 기존 `/mcp` OAuth·Durable Object(`development-v2`, `single-ci`)를 훼손하지 않으면서, Roblox CAPTCHA/보안 챌린지 발생 시 소유자가 브라우저에서 직접 공식 인증을 완료하고 자동화를 재개할 수 있는 임시 noVNC 시스템을 구현했다.
- Cloudflare Access: 기존 `/mcp` 앱(`Roblox MCP private OAuth`)은 건드리지 않고, `/auth` 경로 전용 소유자 앱(`Roblox MCP Direct Auth Viewer`, 별도 `CF_ACCESS_AUTH_AUD`)을 분리 생성했다.
- 변경 파일(`main`): `ci/https-mcp/vnc_broker.mjs`(전용 DO `vnc-v1`, 256비트 임시 토큰, DO `alarm()` 자동 만료, 이진 RFB↔텍스트 제어 프레임 분리, 러너에 `viewer_token` 미전달), `ci/https-mcp/auth_viewer_ui.mjs`(한국어 상태/재개/즉시종료 UI, strict CSP), `ci/https-mcp/novnc_rfb_bundle.mjs`(공식 `@novnc/novnc@1.7.0` 번들), `ci/https-mcp/worker.mjs`(`/auth/*`, `/runner-vnc/*`, `get_auth_viewer` 도구 및 `statusResult` `interactive_auth` 통합), `ci/https-mcp/development_broker.mjs`, `ci/https-mcp/status_reporter.py`, `ci/https-mcp/runner.py`, `ci/https-mcp/auth_guard.py`, `ci/https-mcp/test_vnc_broker.mjs`, `.github/workflows/roblox-workers-relay-dev.yml`(`vnc_smoke`, `interactive_auth_on_challenge`, `if: always()` VNC 정리), `.github/workflows/roblox-https-mcp-test.yml`, 공동 작업 문서(`AGENTS.md`, `docs/TASK_STATE.md`, `docs/ANTIGRAVITY_PROMPT.md`, `docs/MCP_TOOL_SCHEMAS.json`, `.agents/plugins/roblox-studio-mcp/rules/AGENTS.md`).
- 검증 결과(로컬): `main` Python 55/55, Node 27/27(기존 23 + 신규 VNC 4) 통과. 클라우드 CI, Worker 배포, 무로그인 `vnc_smoke` 및 실제 사용자 인증/Studio MCP 연결은 다음 단계에서 실제 검증한다.

## 2026-12-27 17:49 KST · ChatGPT · 실행 결과 자동 정리

- [main 076ef01](https://github.com/mok9900/roblox/commit/076ef013c9fdf18890e67f386348b8370526d302)과 [Windows 4adde85](https://github.com/mok9900/roblox/commit/4adde857184939a9c18723d193225b1523bcb132)의 변경 목록과 11개 파일을 GitHub에서 다시 읽어 대조했다.
- 기존 `roblox-mcp-ai-handoff.yml`이 과거 Studio 실행만 기록하던 문제를 수정했다. 두 브랜치의 주요 검사와 Studio 실행이 완료되면 GitHub 호스팅 Windows에서 [Issue #1](https://github.com/mok9900/roblox/issues/1)의 봇 댓글 하나를 갱신한다. 최근 실행 100건 중 대상별 최신 시도를 모아 최대 15건 표시한다. 원본 기록은 각 실행에 남는다.
- 코드 체크아웃, 외부 액션, 인증 자료 접근 없이 GitHub 실행 정보만 읽는다. 작업자 댓글을 건드리지 않는다. 로컬에서 워크플로 구문, 실제 실행 정보 표본, 외부 브랜치 제외, 쓰기 대상 제한, 중복 방지와 페이지 처리를 확인했다.
- 다음 검증은 GitHub의 실제 표 생성과 Windows 회귀 테스트 완료 후 동일 댓글 갱신이다.

## 2026-12-27 17:47 KST · ChatGPT · 공동 작업 기준 정리

- 기준은 [main 7478916](https://github.com/mok9900/roblox/commit/74789162dd391304b3932179556beb9ce1a44b87)와 [Windows 5e097a8](https://github.com/mok9900/roblox/commit/5e097a804be93663f21fb2364f43bc969bca494c)다. 두 브랜치의 기록과 [Issue #1](https://github.com/mok9900/roblox/issues/1) 최신 댓글, Actions 실행 상태를 대조했다. 조회 시 실행·대기 중인 작업은 없었다.
- `AGENTS.md`, `GEMINI.md`, 플러그인 지침, 진행표와 복구 문서가 같은 기록을 읽도록 연결했다. 이전 실험과 설정은 고정된 커밋에서 확인할 수 있다.
- [실제 시도 2](https://github.com/mok9900/roblox/actions/runs/52063587979/attempts/2)는 인증 보호 단계에서 중단됐다. [상태 전송](https://github.com/mok9900/roblox/actions/runs/52066389148)과 [릴레이 검사](https://github.com/mok9900/roblox/actions/runs/52068435590)는 통과했다. 실제 Studio 연결은 미확인이다.
- [GitHub의 Actions 이용 조건](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions)을 검토했다. noVNC, 화면과 클릭 중계, 공개 포트는 추가하지 않았다. 인증 재시도 없이 실행 결과 자동 기록과 사용자가 직접 확인할 수 있는 안내를 점검한다.
