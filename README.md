# Kino

자체 POS GUI를 만들고 실제 매장에서 검증한 뒤 기존 POS를 대체하는 Restaurant AI Agent 프로젝트입니다.

공통 기반과 Python 계약, 연습용 POS가 있습니다. 메뉴·주문용 테이블과 실제 저장·조회 API 연결은 다음 작업입니다. [진행 근거](docs/project-status.md) · [로드맵](docs/roadmap.md) · [두 도구에서 작업 시작](tasks/README.md) · [마일스톤 실행](tasks/milestones.md)

[Orca에서 Codex·Claude Code 연결하기](docs/development.md#orca에서-처음-연결하기) · 새 Worktree에도 프로젝트 설정이 포함됩니다. 개인 로그인과 GitHub 읽기 토큰은 각자 준비합니다.

## 시작하기

Python 3.10 이상(실행용, `python3.12`를 먼저 찾고 `KINO_PYTHON`으로 지정 가능)과 Node.js 24 (npm 포함), Git이 필요합니다. 프로젝트 테스트용 Python 3.12는 bootstrap이 따로 설치합니다. macOS/Linux 기준(Windows는 아래 참고):

```sh
git clone https://github.com/KINO-TEAM/kino.git
cd kino
./kino bootstrap
./kino doctor
./kino check
```

`bootstrap`은 버전이 고정된 uv·pnpm을 `.tools/`에 설치하고 잠금 파일로 개발 의존성을 설치합니다. 전역 도구와 셸 설정을 변경하지 않습니다. 최초 실행에는 패키지 다운로드를 위한 인터넷 연결이 필요합니다.

**Windows**는 WSL2(Ubuntu) 안에서만 작업합니다. PowerShell이나 Git Bash에서 직접 실행하는 것은 지원하지 않습니다. `wsl --install` 후 Ubuntu에서 Python·Node 24.15+·Git을 설치하고, 저장소는 `/mnt/c`가 아닌 Linux 홈(`~/kino`)에 클론한 뒤 위 명령을 그대로 실행합니다. 자세한 절차는 [WSL2 설정](docs/development.md#windows-wsl2)에 있습니다. 줄바꿈은 [.gitattributes](.gitattributes)로 LF 고정입니다.

로컬 개발 DB(PostgreSQL 17)는 Docker로 띄웁니다: `./kino db up`. Docker 설치와 다른 명령은 [로컬 DB](docs/development.md#local-database-docker)에 있습니다.

- [AI 진입점](AGENTS.md)
- [지식 지도](docs/index.md)
- [개발·협업 가이드](docs/development.md)
- [결정이 필요한 사항](docs/decisions/open-questions.md)
- [검증 범위와 결과](docs/verification.md)

백엔드는 [ADR-006](docs/decisions/ADR-006-backend-stack-and-owners.md), 계약 생성은 [ADR-013](docs/decisions/ADR-013-python-api-contracts.md)을 따릅니다. 운영 환경은 [ADR-017](docs/decisions/ADR-017-release-operations.md)에 따라 AWS 서울로 정했습니다. 주방 실시간 전송 방식은 검증 후 결정합니다.
