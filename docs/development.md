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

팀 작업 규칙의 결정 배경은 [ADR-002](decisions/ADR-002-team-workflow.md)다. 계약을 먼저 리뷰하고 공개 계약 fake로 독립 개발한다. 공통 계약·migration 변경은 Issue에서 담당을 알린다. 제품 도입 후 Alembic 단일 head와 개발자별 DB 격리를 적용한다. 단계별 절차는 [Git 작업 흐름 Skill](../harness/skills/git-workflow/SKILL.md)에 있다.

### Branch, commit, PR

- main에 직접 push하지 않는다. 최신 main에서 `<type>/<짧은-영문-설명>` 브랜치(예: `feat/order-accept`) 또는 별도 worktree로 작업한다.
- 커밋 메시지와 PR 제목은 `type(scope): 요약`이다. type은 feat, fix, docs, refactor, test, chore, ci. scope는 선택, 요약은 한국어 가능.
- 합치기는 squash만 쓴다. PR 제목이 main의 최종 커밋 제목이 되고, 합친 뒤 브랜치는 자동 삭제된다.
- 합치기 조건은 PR과 CI(Verify의 `harness`) 통과다. 사람 리뷰는 권장이며 필수가 아니다. 제품 코드가 들어오기 시작하면 상대 개발자 승인 1명 필수로 올릴지 다시 정한다.

### Review (Codex)

PR 리뷰는 Codex 자동 리뷰로 한다. 저장소 관리자가 ChatGPT의 Codex 설정에서 이 저장소를 연결하고 Review code > Automatic review를 켜면, PR마다 Codex가 [AGENTS.md의 Code Review Rules](../AGENTS.md#code-review-rules) 기준으로 P0/P1 문제만 코멘트한다. 다시 받으려면 PR에 `@codex review`를 코멘트한다. Codex 리뷰는 GitHub 승인으로 집계되지 않는다. Codex의 P0/P1 지적은 고치거나 PR에 남기는 이유를 적는다. Codex는 리뷰만 하고 코드·노션을 고치지 않는다.

### AI agents

- AI는 브랜치·커밋·PR까지 한다. 합치기 결정은 사람이 하며, 사람이 특정 PR을 합치라고 명시적으로 요청한 경우에만 AI가 대신 합친다. AI는 PR 승인, 브랜치 보호·저장소 보안 설정 변경을 하지 않는다.
- 공통 지침은 [AGENTS.md](../AGENTS.md) 하나다. Claude Code는 CLAUDE.md가 없으면 AGENTS.md를 읽으므로 저장소에 CLAUDE.md를 만들지 않는다. 개인 취향은 각자 `~/.claude/CLAUDE.md` 같은 개인 설정에 둔다.
- PR이 main에 합쳐진 뒤 Claude가 바뀐 정본에 맞춰 노션 KINO의 해당 페이지(개발환경 가이드, 개발 도구, Decisions 등)와 개발 태스크 DB를 갱신하고 PR 링크를 남긴다. 노션과 저장소가 다르면 저장소가 기준이다.

### Secrets

- 비밀값(API 키, DB 비밀번호, 토큰)은 팀 공용 비밀번호 관리자(1Password, Bitwarden 등 중 팀이 고른 것)에만 보관하고, 각자 로컬 `.env`로 가져와 쓴다. 메신저·이슈·PR·노션·AI 대화에 붙여넣지 않는다.
- 저장소에는 변수 이름과 설명만 담은 `.env.example`을 둔다(첫 기능에서 실제 변수가 생길 때 만든다). `.env`, `.env.*`, 키 파일은 .gitignore로 막혀 있다.
- `./kino bootstrap`이 커밋 직전 훅(`.githooks/pre-commit`)을 켠다. 훅은 올리려는 파일에서 비밀값 모양과 `.env`·키 파일을 찾아 커밋을 막는다. `--no-verify`로 우회하지 않는다. 일부러 넣은 가짜 값만 줄 끝에 `kino-secret-scan: allow`를 단다. `./kino check`와 CI도 같은 검사를 전체 파일에 돌린다. GitHub 쪽 비밀값 검사·푸시 보호는 저장소 설정에서 켠다.
- 훅의 포맷 정리는 강제하지 않는다. 편집기 저장 시 자동 정리나 `./kino format`을 쓰고, 최종 확인은 CI가 한다.

### Editor

VS Code를 권장한다. `.vscode/extensions.json`의 추천 확장(EditorConfig, Prettier, Ruff, Python, WSL)을 설치하면 `.vscode/settings.json`대로 저장 시 Prettier·Ruff로 정리되고 LF가 유지된다. 다른 편집기는 `.editorconfig`와 `./kino format`을 따른다.

### Not now

devcontainer와 mise/.tool-versions는 쓰지 않는다. macOS·WSL2 표준과 uv·`.node-version` 고정이 같은 역할을 해서 이중 관리가 된다. devcontainer는 로컬 DB를 붙일 때(D06) 다시 검토한다.

## Done

변경 목적·관련 정본·실제 실행 결과·남은 제한을 PR에 기록한다. 하네스 검사 통과를 제품 검증이라고 보고하지 않는다. 실데이터/비밀값 대신 fixture를 사용한다. 실패 재현 사례 → 회귀 검사 → 필요한 규칙 수정 순서로 개선한다.

## Tool / MCP policy

[harness/tools.json](../harness/tools.json)이 허용 도구 기록이다. 기본 활성 MCP 서버 없음(아래 context-mode 플러그인만 예외). 새 서버는 목적·버전·권한·네트워크·환경변수 이름·검증 명령을 리뷰한다. 비밀값은 개인 환경에만 둔다. 공유 Skills는 [목록](../harness/skills/README.md)에서 필요한 것만 읽는다.

개인 opt-in으로 승인된 개발용 MCP는 GitHub(읽기 전용 기본), Context7(문서 조회), Playwright(로컬 화면 검증)이다. Supabase MCP는 D06 결정 후 개발 프로젝트에만 `read_only=true`로 연결한다. 운영 DB·실매장 데이터에 연결하는 MCP와 Discord용 커뮤니티 MCP는 승인하지 않는다(공식 서버 없음, 봇 토큰 권한이 넓음). 외부 Skills는 [목록](../harness/skills/README.md#external-skills-personal-install-pinned)의 고정 버전만 쓴다.

예외로 컨텍스트 절약용 Claude Code 플러그인 context-mode(v2.2.20 고정)는 [.claude/settings.json](../.claude/settings.json)으로 팀 기본 활성화한다. 팀원 PC(윈도우는 WSL2 안)에는 Node 24.15 이상이 필요하고, 처음 한 번 설치 명령을 실행한다([절차](../harness/skills/README.md#agent-plugins-project-default)). 하네스와 CI는 이 플러그인에 의존하지 않고, 유료 Gateway는 쓰지 않는다.

프로젝트 테스트 Python은 uv가 .tools/python에 설치한 .python-version의 정확한 버전이다. 런처용 Python(3.10 이상)과 분리하여 Anaconda/시스템 확장 모듈 충돌을 피한다. bootstrap은 전역 Python 실행 링크를 만들지 않는다.
