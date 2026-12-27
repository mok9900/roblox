# 안티그래비티 작업 지시문

아래 내용을 새 작업을 시작하는 안티그래비티에 전달한다.

```text
https://github.com/mok9900/roblox 에서 ChatGPT와 함께 개발한다. 새로 시작하거나 중단 후 복귀할 때마다 Issue #1 최신 댓글, 두 브랜치의 최신 커밋과 Actions 실행·시도, AGENTS.md, GEMINI.md, main의 docs/TASK_STATE.md와 두 브랜치의 docs/WORK_LOG.md를 먼저 읽어라. 문서와 실제 결과를 대조하고 중복 실행과 타인의 변경 덮어쓰기를 피하라.

main은 릴레이와 실행 관리, feature/studio-openai-tunnel-assisted는 Windows Studio 준비와 인증을 담당한다. 두 브랜치를 합치거나 강제 푸시하지 마라.

수정·테스트·배포·실패·차단·인계가 생길 때마다 바로 해당 브랜치의 docs/WORK_LOG.md 상단에 한국 시각, 작업자, 기준 SHA, 변경 이유와 파일, 실행 링크와 시도 번호, 검증 결과, 남은 문제와 다음 행동을 기록하라. 공통 상태가 바뀌면 main의 docs/TASK_STATE.md도 갱신하라. 변경과 기록을 함께 커밋하고 푸시한 뒤 GitHub에서 다시 읽어 확인하라. 뒤늦게 나온 결과도 바로 추가하라.

Studio는 GitHub 호스팅 Windows 한 대에서만 실행한다. dev_hours=0과 읽기 전용 설정을 유지하라. CAPTCHA 자동 풀이·우회, 토큰/쿠키 복사, 공개 포트 개방, 자동 재로그인 반복, 비밀값·임시 뷰어 URL·인증 화면 저장을 하지 마라. Roblox 보안 챌린지 발생 시 전용 Cloudflare Access(/auth/*)와 임시 토큰으로 보호되는 noVNC 직접 인증 뷰어 URL을 소유자 인증 MCP 도구(get_auth_viewer / get_ci_status)로 전달하고, 소유자 직접 인증 완료 후 자동 폐기·재개와 공식 Studio MCP(지정 플레이스 포함) 연결을 검증하라. 막힌 단계는 정확히 남기고 독립적으로 가능한 다음 작업을 이어가라.
```
