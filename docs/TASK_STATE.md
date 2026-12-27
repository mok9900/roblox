# Roblox Studio MCP 진행 상황

**2026-12-27 KST · 실제 로그인 차단 · 지정 플레이스 MCP 미확인**

[진행 이력 #1](https://github.com/mok9900/roblox/issues/1) · [Actions](https://github.com/mok9900/roblox/actions) · [릴레이 작업 기록](WORK_LOG.md) · [Windows 작업 기록](https://github.com/mok9900/roblox/blob/feature/studio-openai-tunnel-assisted/docs/WORK_LOG.md) · [안티그래비티 지시문](ANTIGRAVITY_PROMPT.md)

## 무엇이 확인됐나

| 범위 | 확인된 결과 | 근거 |
| --- | --- | --- |
| 실제 로그인 | 1차는 인증 후 Studio 상태 확인 시간이 만료됐다. 2차는 `CAPTCHA_CHALLENGE_CONFIRMED` 코드 31로 12단계에서 중단됐다. 13단계 서비스는 시작되지 않았다. | [1차](https://github.com/mok9900/roblox/actions/runs/52063587979/attempts/1) · [2차 작업](https://github.com/mok9900/roblox/actions/runs/52063587979/job/160984262357) |
| 상태 전송 | Worker v11에 사전 점검과 종료가 전달됐다. 이 실행에서 Studio 작업은 건너뛰었다. `source=ci_status`, `verified=false`였다. | [상태 전용 실행](https://github.com/mok9900/roblox/actions/runs/52066389148) |
| HTTPS 릴레이 | `7478916` 기준 Python 55개와 Node 23개 통과 | [회귀 테스트](https://github.com/mok9900/roblox/actions/runs/52068435590) |
| Windows 준비 | `5e097a8` 기준 Python 197개, Windows 작업 6개 통과. 빈 Edge 프로필을 같은 작업에서 다시 여는 동작 확인 | [Windows 테스트](https://github.com/mok9900/roblox/actions/runs/52068293265) |
| 미확인 | 실제 계정 로그인 유지, 지정 플레이스 열기, 해당 인스턴스의 공식 MCP 읽기 | 새 Windows 머신으로 브라우저 인증 상태를 내보내지 않는다. [세션 동작](SAME_JOB_SESSION.md) |

## 다음 작업

1. [현재 실행](https://github.com/mok9900/roblox/actions)과 두 작업 기록을 대조한다. 대기 시간이 지났다는 이유로 보호 화면이 사라졌다고 판단하지 않는다. 같은 실패에 대해 로그인이나 워크플로를 반복하지 않는다.
2. 새로운 실행이 따로 허용돼 진행 중이라면 `get_ci_status` 또는 `verify_ci_studio`에서 실행 ID, 시도 번호, 최신 시각을 확인한다. `awaiting_device_approval`일 때에만 소유자에게 Roblox 공식 앱 요청과 남은 시간을 알린다. `next_check_seconds`에 맞춰 같은 작업을 관찰한다. 캡챠는 별도 상태이며 중단된 작업은 다른 기기 승인으로 재개할 수 없다.
3. 실행이 끝나거나 차단되면 중단 사유를 기록한다. 다음 작업자는 실제로 확인하지 못한 단계를 그대로 남긴다. 인증과 무관한 회귀 검증은 계속할 수 있다.
4. [공동 작업 규칙](../AGENTS.md)에 따라 의미 있는 작업마다 해당 브랜치 기록을 갱신하고 푸시 결과를 확인한다. 이 문서는 두 브랜치가 공유하는 최신 요약이다.

## 실행과 검증

- Studio는 GitHub 호스팅 Windows에서만 실행한다. 현재 경로는 `main`의 `roblox-workers-relay-dev.yml`과 HTTPS 릴레이다. `dev_hours=0`, `dev_allow_local_edits=false`로 한 머신에서 준비와 복구를 포함해 최대 358분을 쓴다. 취소와 종료 시각을 지키고 후속 머신을 자동으로 시작하지 않는다.
- 인증이 필요한 실행을 중복 시작하지 않는다. 인증 보호 화면에서 재로그인하지 않는다. [GitHub Actions 이용 조건](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features#actions)에 따라 러너의 원격 데스크톱을 제공하지 않는다. 인증 화면이나 입력을 중계하지 않는다. Roblox가 직접 제시한 기기 승인만 같은 실행에서 소유자의 확인을 기다린다.
- 기본 검증 대상은 로컬 `ci_only_baseplate_test`다. 사용자가 지정한 Universe `10754452512` / Place `111509469183927`는 읽기 전용이며 수정·게시하지 않는다. 해당 실행과 시도가 일치하는 최신 `verified=true`, `source=official_studio_mcp`, `selected_place.status=opened`, 두 ID와 `read_only=true` 및 읽기 전용 조회 결과를 대조해야 대상 연결을 보고할 수 있다. CI 성공 또는 상태 신호만으로 연결을 선언하지 않는다.

## 이전 자료

[이전 진행표와 Antigravity 작업 이력](https://github.com/mok9900/roblox/blob/74789162dd391304b3932179556beb9ce1a44b87/docs/TASK_STATE.md)은 당시의 테스트와 설정을 참고할 때 사용한다. 이전 버전의 재시작 순서는 폐기했다.
