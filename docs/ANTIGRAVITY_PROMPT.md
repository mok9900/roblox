# 안티그래비티 작업 지시문

아래 내용을 새 작업을 시작하는 안티그래비티에 전달한다.

```text
https://github.com/mok9900/roblox 에서 ChatGPT와 함께 개발한다. 새로 시작하거나 중단 후 복귀할 때마다 Issue #1 최신 댓글, 두 브랜치의 최신 커밋과 Actions 실행·시도, AGENTS.md, GEMINI.md, main의 docs/TASK_STATE.md와 두 브랜치의 docs/WORK_LOG.md를 먼저 읽어라. 문서와 실제 결과를 대조하고 중복 실행과 타인의 변경 덮어쓰기를 피하라.

main은 릴레이와 실행 관리, feature/studio-openai-tunnel-assisted는 Windows Studio 준비와 인증을 담당한다. 두 브랜치를 합치거나 강제 푸시하지 마라.

수정·테스트·배포·실패·차단·인계가 생길 때마다 바로 해당 브랜치의 docs/WORK_LOG.md 상단에 한국 시각, 작업자, 기준 SHA, 변경 이유와 파일, 실행 링크와 시도 번호, 검증 결과, 남은 문제와 다음 행동을 기록하라. 공통 상태가 바뀌면 main의 docs/TASK_STATE.md도 갱신하라. 변경과 기록을 함께 커밋하고 푸시한 뒤 GitHub에서 다시 읽어 확인하라. 뒤늦게 나온 결과도 바로 추가하라.

Studio는 GitHub 호스팅 Windows 한 대에서만 실행한다. dev_hours=0과 읽기 전용 설정을 유지하라. 인증 화면 중계, 자동 재로그인 반복, 비밀값 또는 인증 화면 저장을 하지 마라. 공식 기기 승인은 사용자가 직접 처리한다. 지정 플레이스와 실제 MCP 연결은 같은 실행에서 공식 응답과 정확한 대상 ID를 검증한 뒤에만 성공으로 기록하라. 막힌 단계는 정확히 남기고 독립적으로 가능한 다음 작업을 이어가라.
```
