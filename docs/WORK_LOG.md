# Windows Studio 준비와 인증 작업 기록

최신 항목을 위에 추가한다. [진행 상황](https://github.com/mok9900/roblox/blob/main/docs/TASK_STATE.md) · [다른 브랜치](https://github.com/mok9900/roblox/blob/main/docs/WORK_LOG.md) · [작성 지침](../AGENTS.md)

## 2027-01-02 17:26 KST · Antigravity · `vnc_session.py` RFB 핸드셰이크 대기·로그·종료 신호 보강 (`b91f52a`)

- 기준은 [8ba4e04](https://github.com/mok9900/roblox/commit/8ba4e0417ce47c99c47c08f8f846d3317674d17e)다.
- 변경 이유: `Run #52099968910` 라이브 noVNC 접속 로그 분석에서 `VNC_VIEWER_ATTACHED` 직후 브라우저 WebSocket `101`/`onopen`과 RFB 배너 송신 간 경합 및 조용한 예외 종료 가능성을 확인했다.
- 변경 파일(`ci/assisted/vnc_session.py`): `bridge_rfb_stream` 시작 시 0.15초 대기 추가, 무비밀 상태 로그(`VNC_RFB_HANDSHAKE_STARTED`, `VNC_RFB_HANDSHAKE_VERIFIED`, `VNC_RFB_STREAM_ENDED`) 추가, 비정상 종료 시 릴레이에 `{"type":"rfb_ended"}` 제어 신호 전송.
- 검증 결과: 로컬 Python 201/201 통과 및 원격 [Windows 7-job CI #53270556260](https://github.com/mok9900/roblox/actions/runs/53270556260) 7/7 통과. 이어진 실전 [Run #53270625706](https://github.com/mok9900/roblox/actions/runs/53270625706)는 Gmail 2FA로 자동 통과해 단일 Studio 지정 Place(`10754452512`/`111509469183927`) 활성 유지 중.

## 2026-12-27 18:18 KST · Antigravity · Windows 로컬 전용 TightVNC 및 직접 인증 자동 재개 구현

- 기준은 [4adde85](https://github.com/mok9900/roblox/commit/4adde857184939a9c18723d193225b1523bcb132)다.
- 변경 이유: 소유자 지시에 따라 GitHub 호스팅 Windows 러너에서 외부 포트 개방 없이 `127.0.0.1` 전용 TightVNC + OIDC 아웃바운드 WebSocket 브리지로 임시 noVNC 직접 인증을 제공하고, 인증 완료 즉시 VNC 프로세스·레지스트리를 폐기한 뒤 Studio MCP 자동화를 재개한다.
- 변경 파일(`feature/studio-openai-tunnel-assisted`): `ci/assisted/install-vnc.ps1`(공식 TightVNC 2.8.85 MSI SHA-256 + GlavSoft Authenticode 서명 검증, 비서비스 `msiexec /a` 추출), `ci/assisted/rfb_des.py`(순수 Python RFC 6143 DES), `ci/assisted/vnc_session.py`(`LoopbackOnly=1`, 무작위 8자 메모리 VNC 암호, 투명 RFB 3.8 VncAuth 핸드셰이크, OIDC WSS 브리지, 자동 종료·레지스트리 삭제, `--local-loopback-test` / `--smoke` / `--cleanup`), `ci/assisted/login-ui.py`(보안 챌린지 시 `wait_for_interactive_auth` 실행 후 Studio 로그인·Gmail 2FA·opaque EditFile 자동 재개), `ci/assisted/session.ps1`(TightVNC 준비 및 `finally` 무조건 정리), `ci/assisted/tests/test_vnc_session.py`, `ci/assisted/tests/test-vnc-loopback.ps1`, `.github/workflows/test-roblox-auth-selector.yml`(7번째 무로그인 `vnc-loopback-smoke` 잡 추가).
- 검증 상태: 로컬 Python 단위 테스트 + PowerShell AST 통과 후 원격 Windows 7-job CI 및 무로그인 라이브 `vnc_smoke` 검증 예정.

## 2026-12-27 17:47 KST · ChatGPT · Windows 작업 인계

- 기준은 [5e097a8](https://github.com/mok9900/roblox/commit/5e097a804be93663f21fb2364f43bc969bca494c)다. `AGENTS.md`, `GEMINI.md`와 Windows 이력 문서에서 최신 공통 상태를 찾도록 연결했다.
- [Windows 6개 작업](https://github.com/mok9900/roblox/actions/runs/52068293265)이 통과했다. 같은 머신의 빈 Edge 프로필 재사용과 재실행을 확인했다. 로그인된 계정 재사용은 아직 검증하지 못했다.
- [실제 인증 시도](https://github.com/mok9900/roblox/actions/runs/52063587979/job/160984262357)는 `CAPTCHA_CHALLENGE_CONFIRMED` 코드 31로 종료됐다. 기기 승인과 구분해야 한다. 다음 작업은 인증 상태별 사용자 안내와 로그인 없는 테스트다.
