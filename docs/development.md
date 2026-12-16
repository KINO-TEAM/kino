# Development workflow

## Environment

실행용 Python 3.10 이상, Node 24와 npm, Git을 먼저 설치한다. `./kino`는 `KINO_PYTHON`, `python3.12`, `python3` 순서로 실행용 Python을 찾는다. `./kino bootstrap`은 로컬 도구·의존성을 설치한다. `./kino doctor`는 버전·lockfile·Git 상태를 진단한다. `./kino check`는 동결 설치 확인, Ruff, 하네스 pytest, 문서/의존 검사, Prettier를 실행한다. `./kino format`은 포맷만 수정한다.

버전 정본: Python은 .python-version, Node는 .node-version, uv/pnpm은 harness/toolchain.json 및 package.json 일치 검사. 잠금 파일 uv.lock/pnpm-lock.yaml은 커밋한다. 버전 업데이트는 설정·잠금·CI 검증을 같은 PR에서 변경한다.

일반 셸의 깨진 pnpm 대신 `.tools/pnpm/node_modules/pnpm/bin/pnpm.cjs`를 현재 Node로 실행한다. 모든 CLI는 저장소 루트를 자동 탐지한다. 전역 PATH, 셸 profile, 운영 환경은 수정하지 않는다. 기본 지원은 macOS/Linux이며 Windows는 WSL에서 실행한다.

## Collaboration

별도 branch/worktree로 작업한다. 계약을 먼저 리뷰하고 공개 계약 fake로 독립 개발한다. 공통 계약·migration 변경은 Issue에서 담당을 알린다. 제품 도입 후 Alembic 단일 head와 개발자별 DB 격리를 적용한다.
main 직접 push는 초기 저장소 업로드 이후 금지하는 정책이다. 필수 CI와 상대 개발자 리뷰를 권고한다. GitHub 보호 설정은 파일로 자동 활성화되지 않는다. 팀원 ID 확인 후 CODEOWNERS/보호 규칙을 설정한다. 가짜 사용자명을 넣지 않는다.

## Done

변경 목적·관련 정본·실제 실행 결과·남은 제한을 PR에 기록한다. 하네스 검사 통과를 제품 검증이라고 보고하지 않는다. 실데이터/비밀값 대신 fixture를 사용한다. 실패 재현 사례 → 회귀 검사 → 필요한 규칙 수정 순서로 개선한다.

## Tool / MCP policy

[harness/tools.json](../harness/tools.json)이 허용 도구 기록이다. 기본 활성 MCP 서버 없음(아래 context-mode 플러그인만 예외). 새 서버는 목적·버전·권한·네트워크·환경변수 이름·검증 명령을 리뷰한다. 비밀값은 개인 환경에만 둔다. 공유 Skills는 [목록](../harness/skills/README.md)에서 필요한 것만 읽는다.

개인 opt-in으로 승인된 개발용 MCP는 GitHub(읽기 전용 기본), Context7(문서 조회), Playwright(로컬 화면 검증)이다. Supabase MCP는 D06 결정 후 개발 프로젝트에만 `read_only=true`로 연결한다. 운영 DB·실매장 데이터에 연결하는 MCP와 Discord용 커뮤니티 MCP는 승인하지 않는다(공식 서버 없음, 봇 토큰 권한이 넓음). 외부 Skills는 [목록](../harness/skills/README.md#external-skills-personal-install-pinned)의 고정 버전만 쓴다.

예외로 컨텍스트 절약용 Claude Code 플러그인 context-mode(v2.2.20 고정)는 [.claude/settings.json](../.claude/settings.json)으로 팀 기본 활성화한다. 팀원 PC에는 Node 24.15 이상, 윈도우는 Git for Windows가 필요하고, 처음 한 번 설치 명령을 실행한다([절차](../harness/skills/README.md#agent-plugins-project-default)). 하네스와 CI는 이 플러그인에 의존하지 않고, 유료 Gateway는 쓰지 않는다.

프로젝트 테스트 Python은 uv가 .tools/python에 설치한 .python-version의 정확한 버전이다. 런처용 Python(3.10 이상)과 분리하여 Anaconda/시스템 확장 모듈 충돌을 피한다. bootstrap은 전역 Python 실행 링크를 만들지 않는다.
