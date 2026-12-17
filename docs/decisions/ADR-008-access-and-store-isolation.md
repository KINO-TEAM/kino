# ADR-008: Store access, roles and row-level security

Status: accepted, 2026-12-17. 모듈별 스키마 분리는 팀 합의([ADR-010](ADR-010-shared-writes.md)). 역할·영업일 등 나머지는 박성근의 구현 단계 선택으로 **오현석 리뷰 필요**.

## Context

메뉴·주문 API가 올라가기 전에 "누가, 어느 매장에서, 무엇을 할 수 있는가"를 한곳에서 확인해야 한다. 쿼리에서 매장 조건을 빠뜨려도 다른 매장 데이터가 보이지 않아야 한다([보안·신뢰성](../architecture/security-reliability.md)). 실제 로그인 제공자는 아직 정하지 않았다([D06](open-questions.md)).

## Decision

### 스키마

모듈마다 PostgreSQL 스키마를 나눈다(`access`, `catalog`, `orders` 등). 모듈의 첫 migration이 `CREATE SCHEMA`와 `GRANT USAGE ... TO kino_app`을 한다.

### 역할과 권한

역할은 사장(`owner`)과 직원(`staff`) 둘이다. 표에 없는 권한은 거부한다.

| 권한           | 사장 | 직원 |
| -------------- | ---- | ---- |
| 메뉴 조회      | 가능 | 가능 |
| 메뉴 등록·수정 | 가능 | 불가 |
| 주문 조회      | 가능 | 가능 |
| 주문 등록      | 가능 | 가능 |
| 매장 설정      | 가능 | 불가 |

토큰에는 사용자만 있다. 소속과 역할은 요청마다 DB에서 확인하므로 소속 해제와 역할 변경은 다음 요청부터 적용된다. 이미 시작한 트랜잭션은 끝까지 처리된다. 없는 매장과 소속이 아닌 매장은 같은 404로 답한다.

### 영업일 마감

매장마다 `business_day_cutoff`를 저장하고 기본값은 05:00이다. **기준 시간대는 항상 Asia/Seoul이다.** DB 세션이나 서버의 시간대(UTC)로 읽지 않는다. 분 단위만 허용한다. 한국 시간 04:59 주문은 전날, 05:00 주문은 당일 영업일이다. 값을 바꾸는 API와 과거 주문의 영업일을 다시 계산할지는 정하지 않았다.

### 매장 격리 (RLS)

- `StoreAccess.open()`이 트랜잭션 하나 안에서 소속 확인 → 권한 확인 → 매장 문맥 설정을 한다. 문맥(`kino.user_id`, `kino.store_id`)은 트랜잭션이 끝나면 사라진다.
- policy는 `public.current_store_id()`를 쓴다. 설정한 적 없는 연결의 NULL과 트랜잭션이 끝난 연결의 빈 문자열을 모두 NULL로 바꾸므로 문맥이 없으면 아무 행도 보이지 않는다. UUID가 아닌 값은 오류가 난다.
- `store_id`가 있거나 앱 계정에 열린 테이블은 모두 RLS와 정해진 policy가 있어야 한다. 통합 테스트가 전체 테이블을 검사한다.
- 허용(PERMISSIVE) policy끼리는 OR로 합쳐지므로 맞는 policy가 있어도 느슨한 policy가 하나 더 있으면 격리가 풀린다. 테스트는 허용 policy가 모두 정해진 조건인지, 앱 계정에 준 명령(SELECT·INSERT·UPDATE·DELETE)마다 실제로 적용되는 허용 policy가 있는지 본다. 범위를 좁히기만 하는 제한(RESTRICTIVE) policy는 더해도 된다.
- `kino_app`이 RLS를 피해 갈 수 있는 권한(BYPASSRLS, 다른 역할의 멤버, 객체 소유, 스키마 생성, TRUNCATE·REFERENCES·TRIGGER·MAINTAIN, SECURITY DEFINER 함수, 소유자 권한 뷰)이 없는지도 같은 테스트가 검사한다.
- `FORCE ROW LEVEL SECURITY`는 쓰지 않는다. 앱 계정은 테이블 소유자가 아니다. FORCE를 켜면 소유자인 migration 계정의 데이터 수정에서 행이 조용히 빠진다.

### 개발용 인증

인증은 `TokenVerifier` Port로 둔다. 개발용 구현(HS256 서명 토큰)은 개발 전용 서버 [scripts/dev_api.py](../../scripts/dev_api.py)에서만 켜지고 `./kino api`가 이 서버를 띄운다.

- 일반 서버(`core_api.main:create_app`)는 환경변수로 켜지지 않는다. 편집기나 배포 도구가 `.env`를 환경변수로 모두 넣어도 인증 요청은 401이다. 환경변수 하나로 켜는 방식은 이 경우를 막지 못해 쓰지 않는다.
- 개발 전용 서버도 `KINO_ENV=development`가 없거나, DB가 이 컴퓨터가 아니거나, 비밀키가 32바이트보다 짧으면 시작하지 않는다.
- 토큰 만료(`exp`)는 유한한 숫자만 받는다.

### 자격 증명 전달

`./kino`는 자식 프로세스마다 필요한 비밀번호만 환경변수로 넘긴다([표](../development.md#roles)). API는 앱 계정 비밀번호만, 토큰 발급은 서명 비밀키만 받는다.

## Consequences

- RLS는 매장 조건을 빠뜨린 실수를 막는다. 앱 계정으로 임의 SQL을 실행할 수 있는 공격자는 문맥 값을 직접 바꿀 수 있으므로 막지 못한다.
- 역할을 늘리려면 권한표와 `access.memberships`의 CHECK를 함께 바꾼다.
- 앱 계정은 매장·소속을 읽기만 한다. 매장 등록과 직원 초대 기능을 만들 때 쓰기 권한과 policy를 새로 정한다.

## Not decided

실제 로그인 제공자·운영 배포(D06), 매장·직원 관리 기능, 마감 시각 변경 API, 공통 오류 형식과 `correlation_id`(기반 PR 4).

## Alternatives

- 스키마 하나에 모든 테이블: 처음은 단순하지만 어느 모듈의 테이블인지 이름으로만 구분된다.
- 매장 조건을 코드로만 확인: 쿼리 하나를 빠뜨리면 바로 샌다.
- 토큰에 매장·역할을 담기: DB 조회가 줄지만 소속을 해제해도 토큰이 만료될 때까지 접근할 수 있다.

## Evidence

- 2026-12-17 기반 PR 2 작업 대화에서 박성근이 스키마 분리, 두 역할, 05:00 기본값을 골랐고 계획 승인 때 문맥의 NULL·빈 문자열 처리, 우회 권한 자동 검사, 개발 환경 한정 인증, 시간대 명시를 추가했다.
- 노션 "0단계 공통 기반과 계약" 논의안(2026-12-16)의 매장 문맥·RLS·인증 Port 후보와 방향이 같다.
- 실행한 검사는 [검증 보고](../verification.md)에 있다.
