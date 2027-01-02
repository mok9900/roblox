# Roblox Studio MCP 진행 상황

**2027-01-02 18:47 KST · Worker v17 배포 완료(무중단 · 공식 Studio MCP 전체 도구 opt-in + 실시간 `read_only ↔ full` 핫픽스 전환 + 청크 DO 스토리지, `Run #53270625706`은 읽기 전용 활성 유지 중)**

[진행 이력 #1](https://github.com/mok9900/roblox/issues/1) · [Actions](https://github.com/mok9900/roblox/actions) · [릴레이 작업 기록](WORK_LOG.md) · [Windows 작업 기록](https://github.com/mok9900/roblox/blob/feature/studio-openai-tunnel-assisted/docs/WORK_LOG.md) · [안티그래비티 지시문](ANTIGRAVITY_PROMPT.md)

## 무엇이 확인됐나

| 범위 | 확인된 결과 | 근거 |
| --- | --- | --- |
| 실제 로그인 · 단일 공식 Studio MCP · 지정 Place (Antigravity + ChatGPT 동시) | **PASS (Level 8 + Level 9 + 45분 경과 재검증 통과)** — `Run #53270625706` (Job `164970179550`, `dev_hours=0`, 최대 ~358분 활성 유지 중). `retire_prior_studios`로 부트스트랩 로컬 Baseplate 정리 후 단일 클라우드 Studio(`030c7a67-...`, Place `111509469183927`, `matching_local_fixtures=0`, `read_only=true`) 유지. **Antigravity**(`roblox-studio-relay`, 45분 경과 포함 병렬 16/16 성공: `Workspace`/`ReplicatedStorage`/`ServerScriptService`/`get_console_output`, `multi_edit` 차단)와 **ChatGPT**(`rstest`, 도구 16개·Studio 카탈로그 11개, `Workspace`/`ReplicatedStorage` 실조회, [73498b9](https://github.com/mok9900/roblox/commit/73498b982a7311392b672c2b738ce9e4463a2cee)) 양쪽 동시 라이브 조회 완료. | [실전 실행 #53270625706](https://github.com/mok9900/roblox/actions/runs/53270625706) |
| HTTPS 릴레이 & Worker v17 | `093b0ca` Python 59/59 + Node 31/31 통과; Worker **v17**(`a0c216c1`) 무중단 배포 — 소유자 opt-in 공식 Studio MCP 전체 도구(`dev_allow_all_tools`, 최대 128도구/256KB 카탈로그), 60KB 초과 시 자동 청크 DO 저장(`development-state-v1:chunk:*`), 512KB 본문·결과 한도, 재시작 없는 실시간 권한 전환(`set_studio_access_mode`), `get_ci_status.access_mode` 추가. `#53270625706` 무중단 유지 검증 완료 | [회귀 테스트 #53280353102](https://github.com/mok9900/roblox/actions/runs/53280353102) |
| Windows 준비 & TightVNC | `b91f52a` Python 201/201, Windows 7-job CI 통과(TightVNC 2.8.85 SHA-256·서명·`127.0.0.1` RFB 3.8 + VncAuth + 150ms 브라우저 오픈 대기·안전 RFB 로그·정리) | [Windows 7-job #53270556260](https://github.com/mok9900/roblox/actions/runs/53270556260) |
| 라이브 무로그인 noVNC 릴레이 | GitHub 호스팅 `windows-2022`(`1920x1080`) → TightVNC → OIDC `/runner-vnc/open` → `VNC_RELAY_WS_CONNECTED` → 자동 정리(`PUBLIC_LOG_TOKEN_LEAK=False`) + Access `/auth/viewer` 브라우저 UI 로드 및 만료 자동 폐기 확인(`#52098213865`, `#52099968910`) | [RS noVNC smoke #52087866132](https://github.com/mok9900/roblox/actions/runs/52087866132) |
| 미확인 (남은 항목) | ① Worker v16 + `feature@b91f52a` 수정 후 실제 브라우저 noVNC 화면 렌더링·입력 및 CAPTCHA 직접 인증 후 자동화 재개(이번 실행은 Gmail 2FA로 자동 통과), ② OpenAI Tunnel `Roblox_Studio` 외부 UI 바인딩(HTTPS `rstest`로 대체 완료) | `#53270625706` 종료 후 필요 시 `vnc_smoke`로 브라우저 noVNC 화면 1회 검증; 다음 세션 기동 프리셋은 `docs/RECOVERY.md`에 정리 완료(쿠키/토큰 잡 간 내보내기 금지 유지) |

## 다음 작업

1. [현재 실행](https://github.com/mok9900/roblox/actions)과 두 작업 기록을 대조한다. 대기 시간이 지났다는 이유로 보호 화면이 사라졌다고 판단하지 않는다. 같은 실패에 대해 로그인이나 워크플로를 반복하지 않는다.
2. 새로운 실행이 따로 허용돼 진행 중이라면 `get_ci_status` 또는 `verify_ci_studio`에서 실행 ID, 시도 번호, 최신 시각을 확인한다. `awaiting_device_approval`일 때에만 소유자에게 Roblox 공식 앱 요청과 남은 시간을 알린다. `next_check_seconds`에 맞춰 같은 작업을 관찰한다. 캡챠는 별도 상태이며 중단된 작업은 다른 기기 승인으로 재개할 수 없다.
3. 실행이 끝나거나 차단되면 중단 사유를 기록한다. 다음 작업자는 실제로 확인하지 못한 단계를 그대로 남긴다. 인증과 무관한 회귀 검증은 계속할 수 있다.
4. [공동 작업 규칙](../AGENTS.md)에 따라 의미 있는 작업마다 해당 브랜치 기록을 갱신하고 푸시 결과를 확인한다. 이 문서는 두 브랜치가 공유하는 최신 요약이다.

## 실행과 검증

- Studio는 GitHub 호스팅 Windows에서만 실행한다. 현재 경로는 `main`의 `roblox-workers-relay-dev.yml`과 HTTPS 릴레이다. `dev_hours=0`, `dev_allow_local_edits=false`로 한 머신에서 준비와 복구를 포함해 최대 358분을 쓴다. 취소와 종료 시각을 지키고 후속 머신을 자동으로 시작하지 않는다.
- 인증이 필요한 실행을 중복 시작하지 않는다. CAPTCHA 자동 풀이·우회, 쿠키/토큰 복사, 공개 포트 개방은 절대 금지한다. Roblox 보안 챌린지 발생 시 전용 Cloudflare Access(`/auth/*`)와 세션별 256비트 임시 토큰으로 보호되는 임시 noVNC 뷰어 URL을 소유자 인증 `/mcp` 도구(`get_auth_viewer` / `get_ci_status`)로 전달하며, 소유자 직접 인증 완료 즉시 원격 세션 폐기·VNC 종료 후 자동화를 재개한다.
- 기본 검증 대상은 로컬 `ci_only_baseplate_test`다. 사용자가 지정한 Universe `10754452512` / Place `111509469183927`는 읽기 전용이며 수정·게시하지 않는다. 해당 실행과 시도가 일치하는 최신 `verified=true`, `source=official_studio_mcp`, `selected_place.status=opened`, 두 ID와 `read_only=true` 및 읽기 전용 조회 결과를 대조해야 대상 연결을 보고할 수 있다. CI 성공 또는 상태 신호만으로 연결을 선언하지 않는다.

## 이전 자료

[이전 진행표와 Antigravity 작업 이력](https://github.com/mok9900/roblox/blob/74789162dd391304b3932179556beb9ce1a44b87/docs/TASK_STATE.md)은 당시의 테스트와 설정을 참고할 때 사용한다. 이전 버전의 재시작 순서는 폐기했다.
