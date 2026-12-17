# ADR-003: Local development database (Docker PostgreSQL)

Status: accepted, 2026-12-16. 사용자(오현석) 결정: 개발 환경 규격화 Q5(로컬 DB)는 Docker로 먼저 설정한다. D06(Supabase·인증·리전·백업·비용)은 닫지 않는다.

## Context

첫 DB 기능 전에 두 개발자가 같은 버전의 DB를 각자 PC(macOS, Windows WSL2)에서 같은 명령으로 띄울 수 있어야 한다. 운영 인프라 공급자(D06)는 아직 정하지 않았고, 하네스 규칙상 미결정 정책을 구현 편의로 확정하지 않는다.

## Decision

- 로컬 개발 DB는 저장소의 [compose.yaml](../../compose.yaml)로 띄우는 공식 `postgres` 이미지다. 버전은 [harness/toolchain.json](../../harness/toolchain.json)의 `postgres`(17.12)로 고정하고 `./kino check`가 일치를 검사한다. 17을 고른 이유는 Supabase 기본 버전과 같아 D06 결과와 관계없이 옮기기 쉽기 때문이다.
- 명령은 `./kino db up|down|reset|status|psql`. 포트는 127.0.0.1에만 연다. `reset`은 `--yes`가 있어야 데이터를 지운다.
- 비밀번호는 저장소에 두지 않는다. `.env.example`에는 이름만 있고, `./kino db up`이 각 PC의 `.env`(커밋 금지)에 임의 값을 만든다.
- Docker 설치: macOS는 Docker Desktop, WSL2는 Docker Desktop의 WSL 통합 또는 WSL 안 Docker Engine. `./kino doctor`는 Docker가 없으면 경고만 하고, 하네스 검사(`./kino check`)는 Docker 없이 돈다.
- 제품 테이블·migration·seed(가짜 매장 2개)는 첫 DB 기능 PR에서 추가한다. 지금은 빈 DB다. (2026-12-16 기반 PR에서 migration과 계정 분리를 추가했다. seed는 매장 테이블 PR 몫이다. 현재 상태는 [개발 가이드](../development.md#local-database-docker).)
- devcontainer는 이번에도 도입하지 않는다(ADR-002 Q7 재검토 결과). DB만 컨테이너로 두면 충분하고 편집기·AI 도구는 호스트에서 그대로 쓴다. D06 결정 뒤 다시 본다.

세부 절차의 정본은 [개발 가이드](../development.md#local-database-docker)다.

## Alternatives and consequences

- Supabase CLI(`supabase start`)를 지금 쓰면 D06을 사실상 정하게 되고 컨테이너가 많아 무겁다. D06이 Supabase로 결정되면 `./kino db` 이름을 유지한 채 교체를 검토한다.
- PC에 PostgreSQL을 직접 설치(Homebrew, apt)하면 버전·설정이 사람마다 달라진다.
- 공유 원격 개발 DB는 비밀값 공유와 데이터 충돌이 생기고 오프라인 작업이 안 된다.
- 결과: 팀원은 Docker를 설치해야 한다. Docker Desktop은 큰 조직(직원 250명 이상 또는 연 매출 1천만 달러 이상)과 정부 기관에서 유료다. 운영 DB 구성, RLS, 백업·복구는 이 결정의 범위가 아니며 검증되지 않았다.

## Evidence

[Docker Hub postgres 공식 이미지](https://hub.docker.com/_/postgres), [Docker Desktop WSL 2 backend](https://docs.docker.com/desktop/features/wsl/), [Docker Desktop license](https://docs.docker.com/subscription/desktop-license/), [Supabase self-hosting Postgres 17](https://supabase.com/docs/guides/self-hosting/postgres-upgrade-17). 2026-12-16 클라우드 Linux에서 `./kino db up/psql/down/reset` 실제 실행 결과는 [검증 보고](../verification.md#local-database-2026-12-16-cloud-linux-x86_64)에 있다.
