---
name: kino-dev-setup
description: 새 팀원·새 PC·새 AI 세션에서 개발 환경을 처음 갖추거나, doctor·check가 환경 문제로 실패할 때 사용한다.
---

1. 운영체제를 확인한다. macOS·Linux는 그대로, Windows는 [WSL2 절차](../../../docs/development.md#windows-wsl2)대로 WSL2 Ubuntu의 Linux 홈에서만 작업한다. 네이티브 Windows·`/mnt/c`는 쓰지 않는다.
2. 준비물: Git, Python 3.10 이상(런처용), Node 24.15 이상과 npm. 전역 PATH·셸 profile·운영 환경은 바꾸지 않는다.
3. 저장소 루트에서 `./kino bootstrap`을 실행한다. 고정 버전의 uv·pnpm·Python을 `.tools`에 설치하고, 커밋 직전 비밀값 검사 훅(`core.hooksPath=.githooks`, 이 저장소 설정만)을 켠다.
4. `./kino doctor`로 버전과 훅을 확인한다. 경고가 있으면 메시지의 안내를 따른다.
5. `./kino check`가 PASS인지 확인한다. 실패하면 [개발 가이드](../../../docs/development.md)와 [검증 보고](../../../docs/verification.md)의 알려진 문제부터 본다.
6. DB가 필요한 작업이면 Docker를 설치하고(macOS: Docker Desktop, WSL2: Docker Desktop WSL 통합 또는 WSL 안 Docker Engine) `./kino db up`을 실행한다. 절차는 [로컬 DB](../../../docs/development.md#local-database-docker).
7. 편집기는 VS Code를 권장한다. 저장소를 열 때 뜨는 추천 확장(`.vscode/extensions.json`)을 설치하면 저장 시 Prettier·Ruff로 자동 정리된다. Windows는 WSL 확장으로 WSL 안의 폴더를 연다.
8. Claude Code는 저장소 폴더에서 실행하고 context-mode [첫 설치 절차](../README.md#agent-plugins-project-default)를 따른다. 팀 기본 MCP(GitHub·Context7·Playwright)는 처음 열 때 승인 창에서 승인하고, 환경변수 `GITHUB_PAT`(필수)·`CONTEXT7_API_KEY`(선택)를 설정한 뒤 `/mcp`로 연결을 확인한다([MCP 정책](../../../docs/development.md#tool--mcp-policy)). 그 밖의 MCP·외부 Skills는 [허용 목록](../../tools.json)의 고정 버전만 쓴다.
9. GitHub 인증은 개인 `gh auth login` 또는 SSH 키로 한다. 비밀값은 팀 비밀번호 관리자에서 받아 로컬 `.env`에만 둔다([비밀값 규칙](../../../docs/development.md#secrets)).
10. 끝나면 실행한 명령과 결과만 보고한다. 제품 스키마는 아직 없으므로 환경 준비를 제품 검증이라고 표현하지 않는다.
