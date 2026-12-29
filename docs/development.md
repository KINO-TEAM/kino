# Development workflow

## Environment

Git, Python 3.10 이상, Node 24.x(24.15 이상)와 npm을 설치한다. [OpenClaw 합성 비서](../apps/agent-runtime/README.md) 실행에는 Node 24.16 이상 24.x가 필요하다. Windows는 [WSL2 절차](#windows-wsl2)를 따른다. `./kino`는 `KINO_PYTHON`, `python3.12`, `python3` 순서로 실행용 Python을 찾는다. 저장소 루트에서 다음 순서로 준비한다.

1. `./kino bootstrap`으로 로컬 도구와 의존성을 설치하고 저장소의 비밀값 검사 훅(`.githooks`)을 설정한다.
2. `./kino doctor`로 버전·lockfile·Git 상태를 확인한다.
3. `./kino check`로 동결 설치, Ruff, DB가 필요 없는 pytest, 문서·의존 검사, Prettier, 웹 타입 검사와 테스트를 실행한다. PostgreSQL 통합 테스트는 `./kino db test`로 따로 실행하며 CI에서는 `database` job이 담당한다.

도구 인증은 [Orca 연결](#orca에서-처음-연결하기), 편집기 설정은 [Editor](#editor)를 참고한다. `./kino api`는 Core API를 `127.0.0.1:8000`에 띄운다(`/health/live`, `/health/ready`, API 문서 `/docs`). `./kino format`은 포맷만 수정한다.

버전 정본: Python은 .python-version, Node는 .node-version, uv/pnpm은 harness/toolchain.json 및 package.json 일치 검사. 잠금 파일 uv.lock/pnpm-lock.yaml은 커밋한다. 버전 업데이트는 설정·잠금·CI 검증을 같은 PR에서 변경한다.

일반 셸의 깨진 pnpm 대신 `.tools/pnpm/node_modules/pnpm/bin/pnpm.cjs`를 현재 Node로 실행한다. 모든 CLI는 저장소 루트를 자동 탐지한다. 전역 PATH, 셸 profile, 운영 환경은 수정하지 않는다. 지원 환경은 macOS, Linux, Windows의 WSL2(Ubuntu)다. 네이티브 Windows(PowerShell, Git Bash/MSYS)는 지원하지 않는다. 최종 기준은 Linux CI다.

## Orca 자동 검증 (선택)

각자 로컬 Orca에 KINO-TEAM/kino 기본 체크아웃을 열고 Codex Native Chat과 Claude Code CLI에 로그인한다. Claude에 변경분을 보내도 되는 개발용 저장소에서만 사용한다. macOS는 LaunchAgent, Linux는 systemd 사용자 타이머가 필요하다. Orca CLI와 Git이 같은 로컬 경로를 볼 수 있어야 한다. Windows 호스트와 WSL 간 원격 연결은 지원하지 않는다.

1. 신뢰하는 하네스 버전에서 컴퓨터별로 한 번 `python3 harness/orca_review.py install`을 실행한다. 삭제할 Worktree 안의 가상환경 대신 계속 유지할 Python 3.10 이상을 사용한다. Orca와 Claude CLI가 PATH에 있어야 한다(macOS 기본 Orca와 Kino 로컬 Claude도 탐색). 설치본 갱신은 기존 감시기를 Ctrl+C로 끝내고 같은 명령을 다시 실행한다.
2. Orca가 열려 있으면 약 15초 내에 기본 체크아웃에 **Kino Auto Review** 터미널이 하나 열린다. 새 로컬 Worktree는 약 30초 내에 탐색한다. 터미널에 해당 경로의 '준비'가 표시된 뒤 작업한다. 같은 Worktree에서 동시에 다른 작업을 하지 않는다.
3. Codex Native Chat에 `[자동검증] 주문 취소 시 표시 오류를 수정하고 테스트해줘. 검증 전에는 커밋하거나 푸시하지 마.`처럼 요청한다. 접두사가 없는 요청은 검증하지 않는다. 자동 검증은 첫 구현 요청의 Git 작업을 제어하지 않는다.
4. 감시기는 로컬 Kino 채팅에서 마지막 요청과 완료 상태를 확인한다. Claude Code에 시작 기준 이후 Git 변경분(새 파일 포함)을 전달한다. 기존 미추적 파일은 제외한다. 도구와 MCP 사용을 끈 정적 리뷰이며 양쪽 계정 사용량이 발생한다. 민감 경로와 알려진 키 패턴을 차단하지만 개인정보를 완전히 판별할 수 없으므로 실매장 데이터는 넣지 않는다.
5. P1은 원래 채팅에 재현·수정·테스트를 요청하고 최대 3회 재검증한다. 같은 파일·줄 반복, P0, 시작 전 추적 파일 수정, 기준점 누락, 60파일 또는 10만 자 초과, 바이너리, 검증 오류는 중단한다. P2는 보고만 한다. PASS는 CI나 제품 검증을 대체하지 않는다.

`python3 harness/orca_review.py status`로 실행 여부를 확인한다. Ctrl+C로 멈추면 다음 Orca 실행까지 중단된다. 수동 재시작은 Orca 터미널에서 `~/.local/share/kino-orca/review-loop/start`를 실행한다. `python3 harness/orca_review.py uninstall`은 자동 시작을 해제하고 감시기를 정지시킨다. 설치본과 상태 로그는 `~/.local/share/kino-orca/review-loop/`에 남는다. 재시작 시 진행 중인 검증은 이어받지 않는다.

## Development Orchestrator

각자 자신의 clone에서 이 하네스가 포함된 버전을 열고 `./kino bootstrap`, `./kino doctor`와 위의 Orca 자동 검증 설치를 한 번 수행한다. 로컬 Orca에 기본 checkout을 등록하고 Codex Native Chat, Claude Code CLI와 GitHub CLI에 본인 계정으로 로그인한다. origin은 KINO-TEAM/kino이며 Git push와 PR 생성 권한이 필요하다. Docker는 로컬 개발용으로만 사용한다. Windows 호스트와 WSL 사이의 원격 제어는 지원하지 않는다.

관리자 Codex 채팅에서 “주문 내역에 상태 필터를 추가해줘”처럼 기능을 설명한다. [관리자 스킬](../harness/skills/kino-orchestrator/SKILL.md)이 요청을 분석하고 계획 작성, 실행, 최종 인수 확인과 PR 게시까지 맡는다. 자동 탐색이 안 되면 `$kino-orchestrator`로 지정한다. 계획만 원하거나 게시를 원하지 않으면 요청에 명시한다.

- 실행은 origin/main에서 시작한다. 기존 개발 쌍을 점유하지 않고 단계마다 새 로컬 작업 브랜치를 사용한다. 작업자는 서버·DB를 시작하지 않는다. Claude Code의 도구 없는 정적 리뷰는 관리자가 직접 호출한다. 일반 감시기와 중복 호출하지 않는다. 각 단계는 작업별 리뷰 통과 후 통합 브랜치에 커밋되고 마지막에 전체 검사와 별도 로컬 DB 검사를 실행한다.
- 자동 배정 범위는 apps, packages, tests, docs, migrations, fixtures 하위의 제품 변경이다. 저장소 설정·CI·하네스 자체의 변경은 일반 Git 작업 절차를 따른다. 경로 검사는 보안 샌드박스가 아니다. 자동 게시 전에 관리자가 전체 변경과 사용자 시나리오를 확인한다. 승인과 병합은 사람의 별도 결정이다.
- 상태는 Git 공용 디렉터리의 kino-runs에 사용자별로 저장된다. `./kino orchestrate status`는 목록, `./kino orchestrate status ID`는 상세 상태를 출력한다. 동시에 한 clone에서 한 관리자 명령만 실행한다. 실행 결과와 프롬프트에는 민감정보를 넣지 않는다. 중단 시 작업과 로그를 임의로 버리지 않는다. 통합 DB는 검사 후 내리고 볼륨과 작업 폴더는 검토할 수 있게 남긴다.

## 두 Worktree 병렬 개발

새 clone이나 등록을 해제한 환경에서 `./kino parallel status`는 등록된 쌍이 없다고 안내하고 정상 종료한다. `probe` 등 등록이 필요한 명령은 이때 실패한다. Orchestrator만 쓸 때는 병렬 쌍을 만들 필요가 없다.

컴퓨터별로 하나의 로컬 clone에서 한 쌍을 관리한다. 각자 위의 Orca 자동 검증을 설치한다. 이전 설치본은 작업 종료 후 다시 설치한다. 도구·인증·DB를 공유하거나 동료의 .env를 복사하지 않는다. 두 작업의 선후 관계를 먼저 정하고 같은 계약, 마이그레이션, 공통 파일이 필요하면 해당 변경을 먼저 합친다. 자동으로 업무를 분해하지 않는다.

```sh
git fetch origin main
./kino parallel create --name pos-week --scope apps/web,tests/ui packages/business-core,tests/core
./kino parallel serve
```

- 기본 시작점은 origin/main이다. 하네스를 포함한 신뢰하는 로컬 커밋은 --base HEAD로 지정할 수 있다. 새 이름을 사용한다. scope는 두 작업의 허용 경로를 공백으로 나누고 각 작업 안에서는 쉼표로 구분한다. 경로가 겹치면 시작하지 않는다. 이 검사는 보안 샌드박스가 아니다.
- 첫 설치는 공유 Git 훅 설정 때문에 순차 실행한다. DB 마이그레이션과 가상 매장 시드는 동시에 실행한다. 첫 번째는 웹 5174, API 8001, PostgreSQL 54330이고 두 번째는 웹 5175, API 8002, PostgreSQL 54331이다. 기존 포트가 사용 중이면 생성 전에 중단한다. parallel check와 integrate의 Vitest 동시 실행 수는 작업별 2개로 제한한다. 각 DB는 별도 Compose 프로젝트와 볼륨을 쓴다. 원시 docker compose 대신 각 작업 폴더의 ./kino db 명령을 사용한다.
- 별도 터미널에서 아래 명령을 실행한다. probe는 실제 Core 프록시를 통해 자신의 개발 토큰은 허용되고 상대 토큰은 거절되는지 확인한다. 브라우저는 http://127.0.0.1:5174/?core 와 http://127.0.0.1:5175/?core 를 사용한다.
- 두 경로 모두 Kino Auto Review에 '준비'가 표시된 뒤 dispatch를 한 번만 실행한다. 각 Codex Native Chat이 독립적으로 진행된다. 자동 검증은 변경분이 있을 때만 실행된다. 실행 응답이 끊기면 기존 탭과 상태를 먼저 확인한다. 두 채팅에서 검증이 끝난 뒤 check와 integrate를 실행한다.

```sh
./kino parallel status
./kino parallel probe
./kino parallel dispatch --task 'POS 메뉴 표시 테스트 보강' '주문 도메인 경계 테스트 보강'
./kino parallel check
./kino parallel integrate
```

check는 기준 커밋 이후의 추적·미추적 경로 위반을 검사하고 두 작업의 ./kino check 및 ./kino db test를 병렬 실행한다. integrate는 별도 임시 clone에 두 작업의 파일 변경을 합쳐 DB 없는 검사를 실행한다. 결과를 커밋하거나 병합하지 않는다. 공유 계약 변경, 최신 main 재검증과 PR 승인은 별도로 처리한다.

- serve는 Ctrl+C로 종료하고 ./kino parallel down으로 두 DB를 중지한다. up은 같은 쌍을 다시 준비한다. release는 DB를 중지하고 등록을 보관해 다음 쌍을 허용한다. 브랜치, 작업 폴더와 볼륨은 유지된다. 이전 쌍과 새 쌍을 동시에 실행하지 않는다.
- 상태는 Git 공용 디렉터리의 kino-pair.json과 각 경로의 .env.lane에 저장된다. 생성 도중 중단되면 git worktree list와 등록 파일을 대조한다. 등록이 완전하면 up으로 재시도한다. 불완전하면 기존 생성 내역을 확인하고 등록 파일을 별도 이름으로 보관한 뒤 새 이름으로 생성한다.
- Orca가 같은 로컬 경로를 볼 수 없는 Linux/WSL2에서는 create에 --git을 추가해 Git Worktree로 실행한다. 이 경우 dispatch 대신 두 작업 폴더에서 직접 작업한다. 기존 개발 환경의 Docker·Node·Python 요구 사항이 동일하게 적용된다.

## Windows (WSL2)

윈도우 팀원은 WSL2 Ubuntu 안에서 저장소·Claude Code·하네스를 모두 실행한다. 일반 개발에는 Windows 쪽 Python, Node, Git for Windows가 필요 없다.

[ADR-025](decisions/ADR-025-windows-practice.md)의 예외는 전용 Windows 11 x64 빌드 VM의 검증된 소스·잠금 의존성 설치, 연습 패키징·시험 서명과 별도 비영업 Windows 11 x64 듀얼 모니터 PC의 패키지 실기 시험뿐이다. [시험 절차](architecture/desk-01-readiness.md)에 따라 시험 서명과 해시를 확인한다. 개발·Git·하네스는 기존 WSL2 경로를 유지한다.

1. 관리자 PowerShell에서 `wsl --install`(기본 Ubuntu) 실행 후 재부팅하고, Ubuntu를 열어 Linux 사용자를 만든다. `wsl -l -v`에서 VERSION이 2인지 확인하고, 1이면 `wsl --set-version Ubuntu 2`(오래된 WSL은 먼저 `wsl --update`). 가상화 오류가 나면 BIOS/UEFI 가상화와 Windows 기능 "Linux용 Windows 하위 시스템", "가상 머신 플랫폼"을 켠다. 이후 명령은 모두 Ubuntu 셸에서 실행한다.
2. 기본 도구: `sudo apt update && sudo apt install -y git curl ca-certificates python3 python3-pip`.
3. Node 24.x(24.15 이상, npm 포함). 예: `curl -fsSL https://deb.nodesource.com/setup_24.x | sudo -E bash - && sudo apt install -y nodejs`, 확인은 `node --version`.
4. Git 사용자(`git config --global user.name`, `user.email`)와 GitHub 인증을 WSL 안에서 설정한다. Windows 자격 증명은 공유되지 않는다. `sudo apt install -y gh && gh auth login && gh auth setup-git` 또는 SSH 키(`ssh-keygen -t ed25519`) 등록.
5. 저장소는 반드시 Linux 홈에 클론한다: `cd ~ && git clone https://github.com/KINO-TEAM/kino.git && cd kino`. `/mnt/c/...` 아래는 느리고 실행 권한·파일 감시가 깨진다.
6. `./kino bootstrap`, `./kino doctor`, `./kino check`. doctor가 네이티브 Windows면 오류, WSL1이나 `/mnt/c` 아래면 경고를 낸다.
7. Claude Code도 WSL 안에 설치한다: `curl -fsSL https://claude.ai/install.sh | bash`. 저장소 폴더에서 `claude`를 실행하고, context-mode는 [첫 설치 절차](../harness/skills/README.md#agent-plugins-project-default)를 따른다.

편집기는 Windows용 VS Code에 WSL 확장을 설치하고 Ubuntu 셸의 저장소에서 `code .`로 여는 것처럼 WSL 안의 파일을 직접 여는 방식을 쓴다. 줄바꿈은 [.gitattributes](../.gitattributes)가 LF로 고정하고 `./kino check`가 CRLF를 거부하므로, Windows 편집기로 `\\wsl$` 경로를 열 때도 LF를 유지한다.

## Local database (Docker)

[전용 PostgreSQL 합성 데모](supabase-demo.md)는 별도 초기화와 프로세스 내부 검증만 지원한다. 기존 로컬 명령과 개발 인증의 대상은 그대로 유지한다.

로컬 개발 DB는 Docker Compose로 띄우는 PostgreSQL 17이다([ADR-003](decisions/ADR-003-local-dev-database.md)). 개발자 PC 전용이며 운영 DB, 실매장 데이터, 공유 원격 DB와 연결하지 않는다. 운영은 [ADR-017](decisions/ADR-017-release-operations.md)에서 AWS 서울의 RDS PostgreSQL로 정했다. 이미지 버전은 [compose.yaml](../compose.yaml)과 [harness/toolchain.json](../harness/toolchain.json)의 `postgres`가 같아야 하며 `./kino check`가 확인한다.

### Docker 설치

- macOS: [Docker Desktop for Mac](https://docs.docker.com/desktop/setup/install/mac-install/)을 칩에 맞게(Apple silicon/Intel) 설치하고 한 번 실행해 둔다. 메뉴 막대 고래 아이콘이 실행 중이어야 한다.
- Windows(WSL2): 둘 중 하나를 고른다. (A) Windows에 [Docker Desktop](https://docs.docker.com/desktop/features/wsl/)을 설치하고 Settings > Resources > WSL integration에서 쓰는 Ubuntu를 켠다. (B) Docker Desktop 없이 WSL Ubuntu 안에 [Docker Engine](https://docs.docker.com/engine/install/ubuntu/)과 Compose 플러그인을 설치하고 `sudo usermod -aG docker $USER` 후 WSL을 다시 연다. 어느 쪽이든 명령은 Ubuntu 셸에서 실행한다.
- Linux: Docker Engine과 Compose 플러그인(`docker compose`).
- Docker Desktop은 직원 250명 이상이거나 연 매출 1천만 달러 이상인 조직에서는 유료 구독이 필요하다([조건](https://docs.docker.com/subscription/desktop-license/)). 지금 팀 규모는 무료 범위다.
- 확인: `./kino doctor`가 Docker CLI, Compose v2, 데몬 실행 여부를 보고 경고와 설치 안내를 낸다. Docker가 없어도 `./kino check`는 동작한다.

### Commands

| 명령                    | 하는 일                                                                                            |
| ----------------------- | -------------------------------------------------------------------------------------------------- |
| `./kino db up`          | `.env`가 없으면 `.env.example`로 만들고 임의 비밀번호를 채운 뒤, DB를 띄우고 준비될 때까지 기다림  |
| `./kino db migrate`     | DB를 띄우고 migration을 최신까지 적용                                                              |
| `./kino db test`        | 전용 DB `kino_test`를 새로 만들어 통합 테스트 실행. 개발 DB의 데이터는 바꾸지 않음                 |
| `./kino db status`      | 컨테이너 상태와 포트                                                                               |
| `./kino db psql`        | 컨테이너 안 `psql` 접속                                                                            |
| `./kino db down`        | DB 정지. 데이터(볼륨 `kino_db-data`)는 남김                                                        |
| `./kino db seed`        | 가짜 매장 2개와 사용자 3명을 넣음. 이미 있는 행은 바꾸지 않음                                      |
| `./kino db reset --yes` | 로컬 데이터를 모두 지우고 migration과 seed까지 적용한 DB로 다시 띄움. `--yes` 없이는 실행하지 않음 |
| `./kino token owner`    | 개발용 로그인 토큰 출력. `owner`·`staff`(매장 A), `other-owner`(매장 B)                            |

접속 정보는 `127.0.0.1:54329`, DB `kino_dev`이고 비밀번호는 각자 `.env`에 있다(커밋 금지, 기기마다 다름). 기존 `.env`에 새 비밀번호 이름이 없으면 `./kino db up`이 기존 줄은 그대로 두고 뒤에 추가한다. 포트가 겹치면 `.env`의 `KINO_DB_PORT`를 바꾼다. 포트는 127.0.0.1에만 열려 같은 네트워크의 다른 기기에서 접속할 수 없다. 팀원끼리 DB를 공유하지 않고 각자 PC에 따로 둔다.

`./kino` 명령은 `.env`의 값만 쓰고 주소는 항상 `127.0.0.1`이다. 셸에 export된 `KINO_DB_*`나 `PGHOSTADDR` 같은 PostgreSQL 변수는 무시한다. `.venv/bin/alembic`을 직접 실행할 때도 로컬이 아닌 주소나 접속 대상을 바꾸는 변수(`PGHOSTADDR`, `PGSERVICE` 등)가 있으면 접속 전에 멈춘다. 운영 DB 변경은 별도 배포 절차로 검토한다.

Codex 샌드박스 안에서는 Docker와 소켓을 쓸 수 없어 `./kino db test`가 실패하고 FastAPI `TestClient` 테스트가 멈춘다. 코드 문제가 아니므로 일반 터미널이나 샌드박스 밖 실행을 승인해 돌린다.

### Roles

| 계정            | 쓰는 곳               | 권한                                                              |
| --------------- | --------------------- | ----------------------------------------------------------------- |
| `kino`          | `./kino db` 명령만    | 로컬 superuser                                                    |
| `kino_migrator` | Alembic               | DB 소유자. superuser·BYPASSRLS 아님                               |
| `kino_app`      | API 서버, 통합 테스트 | migration이 GRANT한 것만. 테이블·스키마 생성 불가, BYPASSRLS 아님 |

[scripts/db_roles.sql](../scripts/db_roles.sql)이 계정을 만들고, `up`·`migrate`·`test`·`reset` 때마다 다시 적용한다. 적용할 때 두 계정에 남아 있는 역할 멤버십도 모두 회수한다. 운영에서도 앱과 migration 역할을 분리한다.

`./kino`는 실행하는 프로그램마다 필요한 값만 환경변수로 넘긴다. 셸에 있던 `KINO_*` 값(`KINO_PYTHON` 제외)과 `UV_ENV_FILE`은 넘기지 않고, Compose가 `.env`를 스스로 읽는 동작도 끈다.

| 프로그램                                       | 받는 비밀값                                                             |
| ---------------------------------------------- | ----------------------------------------------------------------------- |
| Docker Compose                                 | `KINO_DB_PASSWORD`                                                      |
| 계정 만들기(`db_roles.sql`)                    | 위 값, `KINO_DB_MIGRATOR_PASSWORD`, `KINO_DB_APP_PASSWORD`              |
| Alembic                                        | `KINO_DB_MIGRATOR_PASSWORD`                                             |
| 통합 테스트                                    | `KINO_DB_MIGRATOR_PASSWORD`, `KINO_DB_APP_PASSWORD`                     |
| `./kino api`                                   | `KINO_DB_APP_PASSWORD`, `KINO_DEV_AUTH_SECRET`, `KINO_DEV_INPUT_SECRET` |
| `./kino token`                                 | `KINO_DEV_AUTH_SECRET`                                                  |
| `check`·`format`·`doctor`·`bootstrap`의 도구들 | 없음                                                                    |

이 제한은 `./kino`로 실행할 때만 적용된다. 같은 사용자로 도는 프로그램은 `.env` 파일을 직접 읽을 수 있으므로 로컬의 계정 분리는 실수 방지용이다. VS Code의 `python.terminal.useEnvFile`을 켜면 터미널에 `.env` 값이 모두 들어가고, 그 터미널에서 직접 실행한 프로그램은 모든 비밀번호를 받는다.

### Schema and seed

migration은 [migrations/](../migrations/env.py)에 있다. 매장·사용자·소속은 `access`, 멱등 기록·감사·Outbox는 `shared` 스키마에 있다. 공통 쓰기 기록이 남아 있으면 해당 downgrade가 중단된다. 새 테이블을 만드는 방법은 [공통 기반 사용법](../packages/business-core/README.md)과 [DB 변경 Skill](../harness/skills/kino-db-migration/SKILL.md)을 따른다. 가짜 매장 2개는 [dev-access.sql](../fixtures/seed/dev-access.sql)에 있다. seed에는 실매장 데이터나 실제 개인정보를 넣지 않는다.

### 개발용 인증

```sh
./kino db migrate && ./kino db seed
./kino api
curl -H "Authorization: Bearer $(./kino token owner)" http://127.0.0.1:8000/v1/stores/00000000-0000-4000-8000-00000000d001/...
```

개발 서버는 메뉴 등록 요청을 구분할 때 별도 키 `KINO_DEV_INPUT_SECRET`을 쓴다. `./kino api`가 로컬 .env에 처음 만들며 토큰 발급 명령에는 전달하지 않는다. 기존 멱등 기록이 남아 있으면 이 키를 바꾸지 않는다. 일반 서버에서는 조립 시 InputHasher를 명시적으로 주입해야 한다. 없으면 쓰기는 503으로 거부한다.

토큰은 12시간 동안 쓸 수 있고 각자 `.env`의 `KINO_DEV_AUTH_SECRET`으로 서명한다. 이름이 없으면 `./kino`가 채운다. 개발용 인증은 `./kino api`가 띄우는 개발 전용 서버([scripts/dev_api.py](../scripts/dev_api.py))에서만 켜진다. 일반 서버(`core_api.main:create_app`)는 `KINO_ENV`가 `.env`나 셸에 있어도 인증이 필요한 요청을 모두 401로 거부한다.

### AWS 검증 환경과 로컬 분리

[AWS-01 서울 환경 설계](architecture/aws-seoul.md)에서 환경별 접근 권한, 월 비용 가정, 긴급 차단과 격리 복원 기준을 확인한다. 로컬 명령은 그대로 유지한다. 검증용 배포는 STAGE-01에서 승인된 대상에만 시행하며 운영 배포는 별도 승인한다.

## Web (POS 화면)

`apps/web`은 POS·KDS·사장님 폰 화면을 담는 반응형 웹 앱 하나다(React + TypeScript + Vite, pnpm 워크스페이스 `@kino/web`). POS는 기본 연습 모드에서 Mock을 쓴다. 로컬 Core로 주문을 저장하려면 [개발용 인증](#개발용-인증)을 준비하고 `/?core`에서 매장을 고르고 개발용 토큰을 입력한다.

- 실행: `./kino bootstrap` 뒤 `node .tools/pnpm/node_modules/pnpm/bin/pnpm.cjs run web:dev` → http://127.0.0.1:5173
- 검사: `./kino check`가 `@kino/web`의 `check`(타입 검사 + Vitest)를 함께 돈다.
- 화면은 가격·옵션 규칙을 계산하지 않고 서버 응답만 보여 준다. 자세한 규칙은 [apps/web/README.md](../apps/web/README.md).

### 검증·연습 빌드와 미리보기

`apps/web`에서 아래 명령을 실행한다. 로컬 pnpm은 `node ../../.tools/pnpm/node_modules/pnpm/bin/pnpm.cjs`로 호출할 수 있다.

| 대상 | 빌드                                                | 미리보기                    | 산출물                         |
| ---- | --------------------------------------------------- | --------------------------- | ------------------------------ |
| 검증 | `pnpm run build` 또는 `pnpm run build:verification` | `pnpm run preview`          | `dist/verification/index.html` |
| 연습 | `pnpm run build:practice`                           | `pnpm run preview:practice` | `dist/practice/`               |

연습 빌드는 POS 코드와 외부 라이브러리를 분리하고 첫 화면에서 함께 불러온다. 빌드 검사에서 외부 라이브러리 파일에 연습용 토큰이 포함되지 않았는지, 각 JavaScript 파일이 전송 압축 전 500,000바이트 이하인지 확인한다. 미리보기에는 `dist/practice/` 전체를 사용한다.

검증에는 검증 디렉터리만 사용한다. 상위 `dist`에는 연습 파일이나 과거 빌드가 남을 수 있다. [ADR-025](decisions/ADR-025-windows-practice.md)에 따라 승인된 주소와 인증 계약이 없는 동안 검증 화면은 모든 연결을 차단한다. URL이나 환경 변수로 열 수 없다. 두 preview 모두 Core 프록시를 쓰지 않는다. 연습은 세션마다 한 번 만든 Mock과 API를 창에 주입한다.

`tests/test_preview_build.py`는 실제 빌드와 오염된 입력을 검사한다. `apps/web/src/test/verification-rehearsal.test.ts`의 인증과 매장 응답 표식은 격리 시험 전용이다. 운영 연동 전에는 승인된 대상·인증 계약에 맞춰 매장 소속과 만료, 응답 순서, 리다이렉트 차단을 다시 검증한다. 실패 시 검증 산출물을 폐기하고 로컬 개발 모드만 사용한다.

## Collaboration

두 도구에서 다음 작업 선택과 인계에는 [공통 작업표](../tasks/README.md)를 사용한다. 여러 PR에 걸친 목표는 [마일스톤 실행 절차](../tasks/milestones.md)를 따른다.

팀 작업 규칙의 결정 배경은 [ADR-002](decisions/ADR-002-team-workflow.md)다. 계약을 먼저 리뷰하고 공개 계약 fake로 독립 개발한다. 공통 계약·migration 변경은 Issue에서 담당을 알린다. 제품 도입 후 Alembic 단일 head와 개발자별 DB 격리를 적용한다. 단계별 절차는 [Git 작업 흐름 Skill](../harness/skills/git-workflow/SKILL.md)에 있다.

### Branch, commit, PR

- main에 직접 push하지 않는다. 최신 main에서 `<type>/<짧은-영문-설명>` 브랜치(예: `feat/order-accept`) 또는 별도 worktree로 작업한다.
- 커밋 메시지와 PR 제목은 `type(scope): 요약`이다. type은 feat, fix, docs, refactor, test, chore, ci. scope는 선택, 요약은 한국어 가능.
- 합치기는 squash만 쓴다. PR 제목이 main의 최종 커밋 제목이 되고, 합친 뒤 브랜치는 자동 삭제된다.
- 합치기 조건은 PR과 CI(Verify의 `harness`) 통과다. 사람 리뷰는 권장이며 필수가 아니다. 제품 코드가 들어오기 시작하면 상대 개발자 승인 1명 필수로 올릴지 다시 정한다.

### 구현과 PR 리뷰

[ADR-009](decisions/ADR-009-ai-roles.md)에 따라 PR마다 구현과 리뷰를 맡을 도구를 선택한다. 개인별 기본값은 각자 KINO 작업을 시작할 때 아래 예시 중 하나로 지정한다.

- `구현은 Codex, 리뷰는 Claude Code로 진행해 줘.`
- `구현은 Claude Code, 리뷰는 Codex로 진행해 줘.`

PR 양식에 실제 조합을 기록한다. 작업 중 도구를 바꾸면 이 항목도 갱신한다. 양쪽 모두 [공통 지침](../AGENTS.md)과 [공유 스킬](../harness/skills/README.md)을 사용한다. 예를 들어 주문 저장을 바꾸면 양쪽이 계약 변경, DB 변경, 매장 격리, 멱등성·감사 기록, 테스트 작성 지침을 함께 확인한다.

1. 구현 담당은 변경 목적·영향 범위·실제 검사 결과·미검증 항목을 PR에 남기고, 인계할 때 PR 링크와 최신 커밋 SHA를 알려 준다.
2. 같은 SHA의 자동 리뷰가 있으면 먼저 확인한다. 이전 지적의 처리 여부는 별도로 대조한다. 수동 검토가 필요하면 지정한 리뷰 도구에서 아래처럼 요청한다.

   > PR #번호를 리뷰해 줘. 대상 브랜치와 최신 커밋 SHA를 확인하고 AGENTS.md와 변경 영역의 공유 스킬을 적용해 줘. 파일 수정 없이 문제와 검증 결과를 한국어로 정리해 줘.

3. 리뷰 담당은 실제 PR 대상 브랜치와의 차이, 호출부, 계약, 테스트를 대조한다. 검토한 SHA와 함께 심각도 순으로 파일·줄, 발생 조건, 영향, 수정 방향을 적는다. 지적이 없으면 그 사실과 검증하지 못한 범위를 적는다. GitHub 게시가 필요한 경우 명시적으로 요청한다.
4. 구현 담당은 지적을 확인하고 버그는 재현 테스트부터 추가한다. P0/P1은 수정하거나 반영하지 않은 근거를 PR에 남긴다. 수정 커밋을 올린 뒤 리뷰 담당에게 새 SHA로 재검토를 요청한다.
5. 최신 커밋의 리뷰 결과와 CI를 확인하고 아래의 개별 또는 일괄 병합 지시를 따른다. AI 리뷰 결과는 GitHub 승인으로 집계하지 않는다.

### Claude Pro 자동 리뷰

[Claude review](../.github/workflows/claude-review.yml)는 KINO-TEAM/kino의 내부 브랜치에서 `5bottle`이 작성한 PR을 열거나 다시 열 때, 초안을 리뷰 가능 상태로 바꿀 때, 커밋을 추가할 때 실행된다. PR 본문에 별도 줄로 `- 리뷰 도구 — Codex` 또는 `- 리뷰 도구 — 미사용`을 적으면 Claude가 건너뛴다. 빈칸이나 다른 형식은 기본값인 Claude Code로 처리한다. 본문만 편집하면 새 실행은 시작되지 않으므로 커밋을 올리기 전에 선택한다. 재실행 시 현재 PR 본문을 확인하며 이전 SHA는 건너뛴다.

[코드 리뷰 설정](https://chatgpt.com/settings/code-review)에서 KINO-TEAM/kino의 자동 리뷰 대상을 **개인 설정 따르기**로 맞춘다. **팀 PR**을 선택하면 개인 설정과 무관하게 팀 PR에 Codex 리뷰가 붙을 수 있다. PR 본문의 리뷰 도구 선택은 Codex 자동 리뷰를 제어하지 않는다.

- `5bottle`의 기본 조합은 Codex 구현과 Claude Code 단독 리뷰다. 개인 선호 설정에서 **자동 검토**를 끈다. 이 선택은 개인 설정을 따르는 다른 저장소에도 적용된다. 수정 커밋을 올린 뒤 Claude의 새 리뷰를 확인한다.
- Claude Code로 구현하고 Codex 리뷰를 받을 때는 해당 작성자가 본인의 자동 검토를 켜거나 PR 댓글에 `@codex review`를 입력한다.

- 구독 소유자가 신뢰하는 로컬 터미널에서 `claude setup-token`을 실행하고 [Actions secrets](https://github.com/KINO-TEAM/kino/settings/secrets/actions)에 `CLAUDE_CODE_OAUTH_TOKEN`으로 등록한다. 토큰을 채팅·코드·로그에 넣지 않는다. 저장소에 워크플로를 추가할 수 있는 팀원을 신뢰할 수 있을 때만 개인 토큰을 등록한다.
- 토큰이 없으면 경고를 남기고 검토를 건너뛴다. 등록한 뒤 해당 PR의 Claude review 작업을 다시 실행한다. 성공 여부는 최신 SHA에 게시된 GitHub Actions 봇의 리뷰로 확인한다.
- Claude Code CLI는 PR diff와 관련 파일을 Anthropic으로 전송하며 개인 구독 사용량을 소모한다. Git에서 추출한 지침·변경 내역과 관련 참조 일부를 입력한다. Claude의 내장 도구와 MCP를 끄며 전체 호출부를 검토하지 못할 수 있다. 민감정보 패턴과 응답 크기를 검사한 뒤 별도 작업에서 최신 커밋에만 COMMENT로 게시한다. 자동 승인은 하지 않는다.
- 중지하려면 해당 secret을 삭제한다. 자세한 인증 절차는 [Claude Code 문서](https://code.claude.com/docs/en/github-actions)를 참고한다.

### AI agents

- AI는 명시적인 병합 지시가 있는 PR만 합친다. [현석 가상 매장 44건](../tasks/release-loop.md#현석-가상-매장-44건)의 일괄 구현·병합은 현재 실행·재개 요청에서 사용자가 직접 지시했을 때만 해당 절차를 따른다. AI는 PR 승인, 브랜치 보호·저장소 보안 설정 변경을 하지 않는다.
- 공통 지침은 [AGENTS.md](../AGENTS.md) 하나다. Claude Code는 CLAUDE.md가 없으면 AGENTS.md를 읽으므로 저장소에 CLAUDE.md를 만들지 않는다. 개인 취향은 각자 `~/.claude/CLAUDE.md` 같은 개인 설정에 둔다.
- PR이 main에 합쳐진 뒤 Claude가 바뀐 정본에 맞춰 노션 KINO의 해당 페이지(개발환경 가이드, 개발 도구, Decisions 등)와 개발 태스크 DB를 갱신하고 PR 링크를 남긴다. 노션과 저장소가 다르면 저장소가 기준이다.

### Secrets

- 비밀값(API 키, DB 비밀번호, 토큰)은 팀 공용 비밀번호 관리자(1Password, Bitwarden 등 중 팀이 고른 것)에만 보관하고, 각자 로컬 `.env`로 가져와 쓴다. 메신저·이슈·PR·노션·AI 대화에 붙여넣지 않는다.
- 저장소에는 변수 이름과 설명만 담은 [.env.example](../.env.example)을 둔다(지금은 로컬 DB 변수만 있다. 로컬 DB 비밀번호는 팀 공유 비밀값이 아니라 `./kino db up`이 PC마다 만든다). `.env`, `.env.*`, 키 파일은 .gitignore로 막혀 있다.
- `./kino bootstrap`이 커밋 직전 훅(`.githooks/pre-commit`)을 켠다. 훅은 올리려는 파일에서 비밀값 모양과 `.env`·키 파일을 찾아 커밋을 막는다. `--no-verify`로 우회하지 않는다. 일부러 넣은 가짜 값만 줄 끝에 `kino-secret-scan: allow`를 단다. `./kino check`와 CI도 같은 검사를 전체 파일에 돌린다. GitHub 쪽 비밀값 검사·푸시 보호는 저장소 설정에서 켠다.
- 훅의 포맷 정리는 강제하지 않는다. 편집기 저장 시 자동 정리나 `./kino format`을 쓰고, 최종 확인은 CI가 한다.

### Editor

VS Code를 권장한다. `.vscode/extensions.json`의 추천 확장(EditorConfig, Prettier, Ruff, Python, WSL)을 설치하면 `.vscode/settings.json`대로 저장 시 Prettier·Ruff로 정리되고 LF가 유지된다. 다른 편집기는 `.editorconfig`와 `./kino format`을 따른다.

### Not now

devcontainer와 mise/.tool-versions는 쓰지 않는다. macOS·WSL2 표준과 uv·`.node-version` 고정이 같은 역할을 해서 이중 관리가 된다. 로컬 DB는 devcontainer 없이 Docker Compose로 붙였다([ADR-003](decisions/ADR-003-local-dev-database.md)). devcontainer 도입은 별도 검토한다.

## Done

변경 목적·관련 정본·실제 실행 결과·남은 제한을 PR에 기록한다. 하네스 검사 통과를 제품 검증이라고 보고하지 않는다. 실데이터/비밀값 대신 fixture를 사용한다. 실패 재현 사례 → 회귀 검사 → 필요한 규칙 수정 순서로 개선한다.

## Tool / MCP policy

[harness/tools.json](../harness/tools.json)이 허용 도구 기록이다. 팀 기본 MCP는 [.mcp.json](../.mcp.json)의 세 서버뿐이다. 새 서버는 목적·버전·권한·네트워크·환경변수 이름·검증 명령을 리뷰한다. 비밀값은 개인 환경에만 둔다. 공유 Skills는 [목록](../harness/skills/README.md)에서 필요한 것만 읽는다.

### Orca에서 처음 연결하기

1. 이 변경이 들어 있는 브랜치에서 Worktree를 만든다. 기존 폴더는 변경을 보존한 채 해당 커밋을 먼저 반영한다. 저장소 루트에서 `./kino bootstrap`과 `./kino doctor`를 실행한다. 두 CLI와 Chrome은 각 컴퓨터에 설치하고 Codex와 Claude Code에 각자 로그인한다. Windows에서는 WSL2 내부에 준비한다.
2. 개인 비밀 관리자를 통해 Orca가 여는 셸에 `GITHUB_PAT`를 제공한다. KINO-TEAM/kino만 선택하고 Contents, Issues, Pull requests, Actions 읽기 권한만 준다. `CONTEXT7_API_KEY`는 선택이다. 저장소의 .env에 넣지 않는다. gh 로그인만으로 공유 HTTP 설정에 인증이 전달되지는 않는다.
3. 새 터미널에서 저장소 루트를 열고 신뢰할 설정인지 확인한다. Codex는 [프로젝트 설정](../.codex/config.toml), Claude는 [.mcp.json](../.mcp.json)과 [검증 설정](../.claude/settings.json)을 읽는다. 요청되는 프로젝트 신뢰·서버 승인은 각자 확인한다. 별도 홈 설정 복사나 전역 MCP 등록은 필요 없다. 기존 세션은 다시 시작한다.
4. `codex mcp list`로 등록을, `claude mcp list`로 연결을 본다. 각 세션에서 아래 요청으로 실제 호출 결과를 확인한다. GitHub 조회가 실패하면 토큰 범위와 조직 승인, 중복된 개인 서버 설정을 확인한다. 키 값은 출력하지 않는다.

> Context7에서 FastAPI Depends 문서를 찾고 GitHub에서 KINO-TEAM/kino main 최신 커밋을 한 건 조회해 줘. Playwright로 http://127.0.0.1:5173/ 제목을 확인한 뒤 닫아 줘. 다른 도구로 대체하지 말고 실패도 보고해 줘.

Playwright는 로컬 연습 서버가 실행 중일 때 확인한다. `node .tools/pnpm/node_modules/pnpm/bin/pnpm.cjs run web:dev`로 시작한다. 같은 포트를 쓰는 다른 Worktree가 없는지 먼저 확인한다. 서버는 격리된 headless 세션을 사용한다. 허용 주소는 보안 경계가 아니다. 실매장·결제 페이지를 열지 않는다.

기본 역할은 Codex 구현과 [Claude 검증](../.claude/agents/kino-verifier.md)이다. Claude는 파일·문서·GitHub 조회와 화면 관찰을 맡는다. 파일 쓰기와 셸은 차단하며 테스트 실행은 Codex 또는 CI가 맡는다. [ADR-009](decisions/ADR-009-ai-roles.md)에 따라 역할을 바꾸기로 했다면 개발자가 직접 새 터미널에서 `claude --agent kino-implementer`로 [구현 세션](../.claude/agents/kino-implementer.md)을 시작한다. 이때 변경은 기본 승인 절차를 따르고 독립 리뷰는 Codex가 맡는다. 기존 개인 설정이 셸·편집을 차단하는 경우에는 해당 제한이 유지된다. 검증 세션에서 .env.example도 읽지 않는다. 작업표 실행이나 병합 후 Notion 갱신 등 별도 권한이 필요한 업무는 담당자가 명시적으로 구현 세션에서 수행한다. 개인 설정, 조직 정책과 기존 동일 이름의 MCP가 우선할 수 있다. 이 설정은 OS 수준의 격리가 아니다.

`./kino check`는 두 설정의 일치와 검증 권한을 오프라인으로 검사한다. 실제 로그인과 네트워크 연결은 위 절차로 확인한다.

### 기타 개발 도구

Claude에서 개인별로 서버를 끄려면 `/mcp`를 사용한다. 로컬 허용 주소는 .mcp.json과 .codex/config.toml 및 대응 검사에서 함께 갱신한다.

AWS 운영 결정에 따라 Supabase MCP를 공통 구성에 추가하지 않는다. 운영 DB·실매장 데이터에 연결하는 MCP와 Discord용 커뮤니티 MCP는 승인하지 않는다(공식 서버 없음, 봇 토큰 권한이 넓음). 외부 Skills는 [목록](../harness/skills/README.md#external-skills-personal-install-pinned)의 고정 버전만 쓴다.

컨텍스트 절약용 Claude Code 플러그인 context-mode(v2.2.20 고정)는 [.claude/settings.json](../.claude/settings.json)으로 팀 기본 활성화한다. 팀원 PC(윈도우는 WSL2 안)에는 Node 24.15 이상이 필요하고, 처음 한 번 설치 명령을 실행한다([절차](../harness/skills/README.md#agent-plugins-project-default)). 하네스와 CI는 이 플러그인에 의존하지 않고, 유료 Gateway는 쓰지 않는다.

프로젝트 테스트 Python은 uv가 .tools/python에 설치한 .python-version의 정확한 버전이다. 런처용 Python(3.10 이상)과 분리하여 Anaconda/시스템 확장 모듈 충돌을 피한다. bootstrap은 전역 Python 실행 링크를 만들지 않는다.
