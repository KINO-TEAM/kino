# KINO 서울 개발 서버와 Electron POS

2026-12-26 기준. 피자뉴스 데모에서 메뉴와 그룹을 등록·조회하고 포장 주문을 저장하는 경로다. 실고객 정보, 결제, 배달앱 접수, 프린터는 연결하지 않는다. 운영·베타의 개방 조건은 [AWS-01](architecture/aws-seoul.md)과 [ADR-017](decisions/ADR-017-release-operations.md)을 따른다. Windows 연습 패키지는 별도다.

## 연결 경로

1. Mac의 [Electron 실행기](../apps/web/aws-dev/connect.sh)가 전용 SSH 설정으로 서버의 루프백 8000 포트와 임시 Unix 소켓을 연결한다. 서버의 SSH는 승인된 접속지와 Lightsail 브라우저 접속에만 허용한다.
2. Electron 메인 프로세스가 서울 Cognito의 공개 앱 클라이언트로 비밀번호와 TOTP를 검증한다. 관리자 생성 전용 시험 계정과 이미 등록한 인증 앱이 필요하다. 가입이나 첫 MFA 등록은 POS에서 처리하지 않는다. 인증값, 자동 로그인 코드, 개인 키는 배포물에서 제외했다.
3. 렌더러는 기존 POS와 API 클라이언트를 쓴다. 메인 프로세스가 매장과 허용 경로를 확인하고 요청마다 메모리의 액세스 토큰을 붙인다. 로그인 세션이 바뀌면 이전 응답을 폐기한다. 로그아웃 시 갱신 토큰 폐기를 요청한다. 기존 액세스 토큰은 만료 전까지 유효할 수 있다. 창을 닫는 시점에 폐기 요청 완료를 보장하지 않는다. 시험 세션은 15분이며 자동 갱신하지 않는다. 만료 시 아래 절차로 주문서를 잠근다. 공개키 조회 연결 장애는 503으로 전달해 로그인 상태를 유지한다.
4. [인증 어댑터](../deploy/lightsail/cognito_api.py)가 Cognito 공개키로 RS256 서명, 발급자, 만료, 용도와 클라이언트를 확인한다. `sub`는 사용자 UUID다. [Core API](../apps/core-api/src/core_api/main.py)가 기존 매장 소속·권한·행 수준 보안과 멱등성 검사를 수행한다. 계정의 UUID로 `access.users`를 등록한 뒤 시험 매장 한 곳씩 소속을 명시한다. 앱이 보낸 매장 ID만으로 권한을 부여하지 않는다.
5. PostgreSQL 17이 주문 원본을 보관한다. Redis는 내부망의 휘발성 캐시로 준비했다. 이 거래 경로는 Redis, Agent Host, MCP, LLM에 의존하지 않는다.

## 세션 만료와 작성 중인 주문

- Cognito가 알려준 만료 시각 또는 API의 401 응답에 맞춰 로그인 창으로 화면을 잠근다. 앱이 다시 활성화될 때도 시각을 확인한다. 열린 주문과 아직 담지 않은 옵션을 같은 창의 메모리에만 유지한다.
- 비밀번호와 TOTP를 다시 확인한 뒤 메인 프로세스가 Cognito `GetUser`의 `sub`를 기존 사용자와 대조한다. 같은 사용자로 고정 매장의 주문 조회까지 성공해야 주문서를 다시 연다. 인증이나 조회가 실패하면 잠금을 유지한다.
- 보류한 조회와 견적은 재개한다. 저장 중 401을 받으면 주문을 자동으로 다시 보내지 않는다. 점주가 내역을 확인하고 같은 주문을 다시 저장하면 기존 멱등 키를 사용한다. 응답을 받기 전에 세션이 바뀌면 저장 결과를 미확인으로 처리한다.
- 로그아웃, 창 종료, 새로고침 후에는 복구할 수 없다. 주문서가 열려 있거나 잠금 상태이면 로그아웃 전에 삭제 여부를 확인한다. 로그아웃 응답이 유실돼도 새로 로그인할 때 남은 세션부터 정리한다. 잠금 해제 시에는 기존 사용자를 유지한다. 주문 초안을 파일, 로컬 저장소, Redis에 따로 기록하지 않는다.

## 개발 환경 재현

서울 Lightsail Ubuntu 24.04 한 대에 2 vCPU, RAM 2 GB, SSD 60 GB와 스왑 2 GB를 사용했다. [Compose](../deploy/lightsail/compose.yaml)는 기존 서버에서 별도였던 API 이미지와 인증 오버라이드를 한 빌드로 정리했다. Git 병합으로 실행 서버가 자동 교체되지는 않는다.

**새 전용 개발 호스트에서만** 아래 절차를 실행한다. 기존 호스트의 프로젝트 이름, 포트, 볼륨을 재사용하지 않는다. 저장소 루트 기준 Docker Compose v2와 BuildKit을 사용한다. 서버 관리자는 `deploy/lightsail/secrets/`를 권한 0700으로 만들고 다음 파일을 0600으로 준비한다. 값은 파일마다 한 줄에 하나씩 넣고, 서로 독립적인 암호를 쓴다.

| 파일        | 내용                                                                                                                                        |
| ----------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| db.env      | POSTGRES_PASSWORD                                                                                                                           |
| migrate.env | KINO_DB_MIGRATOR_PASSWORD                                                                                                                   |
| api.env     | KINO_DB_APP_PASSWORD                                                                                                                        |
| cognito.env | KINO_POOL, KINO_CLIENT_ID, KINO_INPUT_KEY. 마지막 값은 독립된 32바이트의 64자리 16진수다. 기존 DB를 복구할 때 같은 입력 해시 키를 복구한다. |
| redis.conf  | requirepass와 임의 암호 한 개. Linux에서 소유자를 컨테이너 UID 999, GID 1000으로 설정한다.                                                  |

```bash
(
set -euo pipefail
cfg=deploy/lightsail
compose_dev() { docker compose -p kino-pos-sandbox -f "$cfg/compose.yaml" "$@"; }
compose_dev --profile maintenance config -q
compose_dev build api
compose_dev up -d --wait db redis
{
  cat "$cfg/secrets/api.env" "$cfg/secrets/migrate.env"
  cat scripts/db_roles.sql
} | compose_dev exec -T -u postgres db sh -ec '
  read -r app
  read -r migrate
  export "$app" "$migrate"
  exec psql -X -q -v ON_ERROR_STOP=1 -U postgres -d kino_dev'
compose_dev run --rm -T migrate
compose_dev up --no-build -d --wait api
compose_dev ps
)
```

api.env와 migrate.env는 각각 줄바꿈으로 끝나는 단일 변수 파일로 준비한다. 위 역할 초기화는 빈 개발 DB에만 적용한다. 마이그레이션은 DB와 네트워크를 공유해 개발용 루프백 제한을 유지한다. DB 포트와 Redis 포트는 호스트에 게시하지 않는다. `/health/ready`는 DB 연결만 검사하므로 로그인과 매장 접근은 따로 확인한다.

Mac에서는 저장소 루트에서 `./kino bootstrap` 후 Node 24, 별도 설치한 Electron 45.8.2를 사용한다. 전용 SSH 설정에는 `Host kino-dev`, 접속 주소, 사용자, 개인 키, 고정한 호스트 키 파일과 `IdentitiesOnly yes`를 지정한다. 환경에는 해당 파일의 절대 경로 `KINO_SSH_CONFIG`, Electron 바이너리의 절대 경로 `KINO_ELECTRON`, 공개 클라이언트 ID `KINO_POS_CLIENT`, 소속 매장 UUID `KINO_POS_STORE`를 설정한다.

```bash
cd apps/web
node aws-dev/build.mjs
./aws-dev/connect.sh
```

## Supabase 데모 이전 기록

[기존 kino-demo](supabase-demo.md)의 업무 테이블 16개를 Alembic `42c716727c9d`로 준비한 개발 DB에 한 번 복사했다. 양방향 동기화는 없다. Supabase 원본과 AWS의 기존 시험 메뉴·주문은 원래 매장 ID로 보존했다. Supabase Auth 사용자와 Storage 객체는 모두 0건이었다. 서비스 관리 스키마와 자격 증명은 옮기지 않았다.

| 영역    | 복사 당시 구성                                                     |    행 |
| ------- | ------------------------------------------------------------------ | ----: |
| access  | 매장 2, 사용자 2, 소속 2                                           |     6 |
| catalog | 그룹 8, 메뉴 96, 옵션 그룹 16, 옵션 148, 메뉴와 옵션 그룹 연결 471 |   739 |
| orders  | 주문 14, 품목 22, 옵션 42, 금액 조정 0                             |    78 |
| shared  | 감사 134, 멱등성 135, 이벤트 110, 쓰기 가드 0                      |   379 |
| 합계    | 원본에 있는 업무 데이터                                            | 1,202 |

1. 대상 DB 전체를 `pg_dump -Fc`로 백업하고 원본 스키마, 대상 리비전, 기존 매장과 키 충돌 여부를 확인했다.
2. 생성 열을 제외한 원본을 PK 순으로 읽고 임시 테이블에서 타입을 복원했다. 단일 트랜잭션에서 매장·사용자, 메뉴, 주문, 감사와 이벤트 순으로 삽입했다. 덮어쓰기와 과거 이벤트 재발송은 하지 않았다.
3. 첫 실행은 전체 대조 뒤 롤백했다. 원본 불변을 확인한 뒤 같은 검사를 거쳐 커밋했다. AWS의 Cognito 시험 사용자에 피자뉴스 매장 소속 한 건만 추가했다. 원본 1,202행과 별개다.
4. [읽기 전용 대조 SQL](../deploy/lightsail/demo-manifest.sql)을 양쪽 DB의 읽기 권한이 있는 관리자 세션에서 실행해 테이블별 행 수와 SHA-256을 비교한다. 쿼리는 UTC로 설정하고 행 수준 보안이 일부 행을 숨기면 실패한다. 최초 건수가 위 표와 일치하는지도 확인한다. 원본 데모 매장 2개와 원본 사용자 2개에 한정한다. AWS 전용 계정과 추가 소속은 제외한다. 이전 직후 16개가 모두 일치했다. 이후 새 주문이나 메뉴 수정이 있으면 결과가 달라질 수 있다.

데이터 파일과 쓰기 권한은 Git에 보관하지 않는다. 오류가 있으면 커밋 전에는 롤백한다. 커밋 후에는 쓰기를 멈추고 이전 백업을 **별도 격리 DB**에 복원해 신규 주문과 비교한 뒤 전환 여부를 결정한다. 서버 안의 전후 백업은 목차만 확인했다. 외부 백업, 복구 실측과 자동 장애 전환은 남아 있다.

## 확인한 범위

- 기존 AWS 시험 매장에서 24,900원 포장 주문을 등록하고 앱 재실행 후 재조회했다. 다른 매장 접근은 404, ID 토큰 사용과 로그아웃 후 앱 조회는 401이었다.
- 피자뉴스 시험 매장에서 참고 메뉴 95개와 합성 메뉴 1개를 확인했다. 단품과 세트 전환은 [기존 연결표](../fixtures/seed/pizzanews-sets.json)와 서버가 돌려준 메뉴 ID를 사용한다. 연습용 주문 생성 기능을 켜지 않는다.
- 콤비네이션 L 23,900원에 치즈 토핑 3,000원을 더한 견적 26,900원을 확인했다. 이 검증에서는 주문을 추가하지 않았다.
