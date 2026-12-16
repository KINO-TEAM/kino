# Development workflow

## Environment

실행용 Python 3.10 이상, Node 24와 npm, Git을 먼저 설치한다. `./kino`는 `KINO_PYTHON`, `python3.12`, `python3` 순서로 실행용 Python을 찾는다. `./kino bootstrap`은 로컬 도구·의존성을 설치한다. `./kino doctor`는 버전·lockfile·Git 상태를 진단한다. `./kino check`는 동결 설치 확인, Ruff, 하네스 pytest, 문서/의존 검사, Prettier를 실행한다. `./kino format`은 포맷만 수정한다.

버전 정본: Python은 .python-version, Node는 .node-version, uv/pnpm은 harness/toolchain.json 및 package.json 일치 검사. 잠금 파일 uv.lock/pnpm-lock.yaml은 커밋한다. 버전 업데이트는 설정·잠금·CI 검증을 같은 PR에서 변경한다.

일반 셸의 깨진 pnpm 대신 `.tools/pnpm/node_modules/pnpm/bin/pnpm.cjs`를 현재 Node로 실행한다. 모든 CLI는 저장소 루트를 자동 탐지한다. 전역 PATH, 셸 profile, 운영 환경은 수정하지 않는다. 지원 환경은 macOS, Linux, Windows의 WSL2(Ubuntu)다. 네이티브 Windows(PowerShell, Git Bash/MSYS)는 지원하지 않는다. 최종 기준은 Linux CI다.

## Windows (WSL2)

윈도우 팀원은 WSL2 Ubuntu 안에서 저장소·Claude Code·하네스를 모두 실행한다. Windows 쪽 Python, Node, Git for Windows는 필요 없다.

1. 관리자 PowerShell에서 `wsl --install`(기본 Ubuntu) 실행 후 재부팅하고, Ubuntu를 열어 Linux 사용자를 만든다. `wsl -l -v`에서 VERSION이 2인지 확인하고, 1이면 `wsl --set-version Ubuntu 2`(오래된 WSL은 먼저 `wsl --update`). 가상화 오류가 나면 BIOS/UEFI 가상화와 Windows 기능 "Linux용 Windows 하위 시스템", "가상 머신 플랫폼"을 켠다. 이후 명령은 모두 Ubuntu 셸에서 실행한다.
2. 기본 도구: `sudo apt update && sudo apt install -y git curl ca-certificates python3 python3-pip`.
3. Node 24.15 이상(npm 포함). 예: `curl -fsSL https://deb.nodesource.com/setup_24.x | sudo -E bash - && sudo apt install -y nodejs`, 확인은 `node --version`.
4. Git 사용자(`git config --global user.name`, `user.email`)와 GitHub 인증을 WSL 안에서 설정한다. Windows 자격 증명은 공유되지 않는다. `sudo apt install -y gh && gh auth login && gh auth setup-git` 또는 SSH 키(`ssh-keygen -t ed25519`) 등록.
5. 저장소는 반드시 Linux 홈에 클론한다: `cd ~ && git clone https://github.com/KINO-TEAM/kino.git && cd kino`. `/mnt/c/...` 아래는 느리고 실행 권한·파일 감시가 깨진다.
6. `./kino bootstrap`, `./kino doctor`, `./kino check`. doctor가 네이티브 Windows면 오류, WSL1이나 `/mnt/c` 아래면 경고를 낸다.
7. Claude Code도 WSL 안에 설치한다: `curl -fsSL https://claude.ai/install.sh | bash`. 저장소 폴더에서 `claude`를 실행하고, context-mode는 [첫 설치 절차](../harness/skills/README.md#agent-plugins-project-default)를 따른다.

편집기는 Windows용 VS Code에 WSL 확장을 설치하고 Ubuntu 셸의 저장소에서 `code .`로 여는 것처럼 WSL 안의 파일을 직접 여는 방식을 쓴다. 줄바꿈은 [.gitattributes](../.gitattributes)가 LF로 고정하고 `./kino check`가 CRLF를 거부하므로, Windows 편집기로 `\\wsl$` 경로를 열 때도 LF를 유지한다.

## Collaboration

별도 branch/worktree로 작업한다. 계약을 먼저 리뷰하고 공개 계약 fake로 독립 개발한다. 공통 계약·migration 변경은 Issue에서 담당을 알린다. 제품 도입 후 Alembic 단일 head와 개발자별 DB 격리를 적용한다.
main 직접 push는 초기 저장소 업로드 이후 금지하는 정책이다. 필수 CI를 권고한다.

리뷰는 Codex 자동 리뷰로 한다(2026-12-16 결정). 저장소 관리자가 Codex 설정에서 이 저장소의 Review code > Automatic review를 켜면 PR마다 Codex가 [AGENTS.md의 Code Review Rules](../AGENTS.md#code-review-rules) 기준으로 P0/P1 문제만 코멘트한다. 수동 요청은 PR에 `@codex review` 코멘트. Codex 리뷰는 GitHub 승인으로 집계되지 않으므로 합치기 조건 후보는 PR과 CI 통과이며, Codex의 P0/P1 지적은 고치거나 PR에 남기는 이유를 적는다. 상대 개발자 리뷰를 필수로 할지와 브랜치 보호 설정은 D10에서 계속 정한다.

노션 정리는 PR이 main에 합쳐진 뒤 Claude가 한다: 바뀐 정본에 맞춰 노션 KINO의 해당 페이지(개발환경 가이드, 개발 도구, Decisions 등)와 개발 태스크 DB 상태를 갱신하고 PR 링크를 남긴다. 노션과 저장소가 다르면 저장소가 기준이다. Codex는 리뷰만 하고 노션을 고치지 않는다. GitHub 보호 설정은 파일로 자동 활성화되지 않는다. 팀원 ID 확인 후 CODEOWNERS/보호 규칙을 설정한다. 가짜 사용자명을 넣지 않는다.

## Done

변경 목적·관련 정본·실제 실행 결과·남은 제한을 PR에 기록한다. 하네스 검사 통과를 제품 검증이라고 보고하지 않는다. 실데이터/비밀값 대신 fixture를 사용한다. 실패 재현 사례 → 회귀 검사 → 필요한 규칙 수정 순서로 개선한다.

## Tool / MCP policy

[harness/tools.json](../harness/tools.json)이 허용 도구 기록이다. 기본 활성 MCP 서버 없음(아래 context-mode 플러그인만 예외). 새 서버는 목적·버전·권한·네트워크·환경변수 이름·검증 명령을 리뷰한다. 비밀값은 개인 환경에만 둔다. 공유 Skills는 [목록](../harness/skills/README.md)에서 필요한 것만 읽는다.

개인 opt-in으로 승인된 개발용 MCP는 GitHub(읽기 전용 기본), Context7(문서 조회), Playwright(로컬 화면 검증)이다. Supabase MCP는 D06 결정 후 개발 프로젝트에만 `read_only=true`로 연결한다. 운영 DB·실매장 데이터에 연결하는 MCP와 Discord용 커뮤니티 MCP는 승인하지 않는다(공식 서버 없음, 봇 토큰 권한이 넓음). 외부 Skills는 [목록](../harness/skills/README.md#external-skills-personal-install-pinned)의 고정 버전만 쓴다.

예외로 컨텍스트 절약용 Claude Code 플러그인 context-mode(v2.2.20 고정)는 [.claude/settings.json](../.claude/settings.json)으로 팀 기본 활성화한다. 팀원 PC(윈도우는 WSL2 안)에는 Node 24.15 이상이 필요하고, 처음 한 번 설치 명령을 실행한다([절차](../harness/skills/README.md#agent-plugins-project-default)). 하네스와 CI는 이 플러그인에 의존하지 않고, 유료 Gateway는 쓰지 않는다.

프로젝트 테스트 Python은 uv가 .tools/python에 설치한 .python-version의 정확한 버전이다. 런처용 Python(3.10 이상)과 분리하여 Anaconda/시스템 확장 모듈 충돌을 피한다. bootstrap은 전역 Python 실행 링크를 만들지 않는다.
