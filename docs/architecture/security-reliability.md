# Security and reliability

인증 → 매장 소속/업무 권한 → 승인/현재 상태 검사 → 제한 DB 역할/RLS 순서로 방어한다. 요청 store_id와 AI의 주장을 신뢰하지 않는다. Runtime은 운영 DB 자격 증명을 갖지 않는다.

직접 SQLAlchemy 연결에서 JWT가 자동으로 RLS 문맥이 된다고 가정하지 않는다. 검증된 사용자/매장 문맥을 트랜잭션 범위로 설정하고 기본 거부한다. 연결 풀 재사용 시 문맥 누출을 테스트한다. 실행 역할은 소유자·superuser·BYPASSRLS가 아니어야 한다. migration 역할은 분리한다. FORCE RLS는 쓰지 않는다(이유는 ADR-008). 복합 참조 제약을 검토한다.

승인은 행위자·매장·업무·대상·입력 해시·만료와 연결한다. 실행 시 권한·상태를 재검사한다. 기억/외부 주문 메모는 비신뢰 데이터이지 실행 지시가 아니다. 임의 SQL/셸 Tool을 제품 AI에 노출하지 않는다.

실패: 응답 유실은 멱등 키로 결과 확인, 커밋 후 전달 실패는 Outbox 재개, 중복/역순은 소비자 키·버전 검사, 외부 결과 불명은 재조회/대사, 재시도 소진은 수동 처리. AI 자원·연결 예산을 Core와 분리한다.

[ADR-017](../decisions/ADR-017-release-operations.md)에 따라 매장 계정 하나에 최초 MFA·등록 기기 세션·원격 로그아웃을 적용한다. 취소·금액이나 메뉴 가격 변경·매출 및 마감 조회에는 점주 PIN, 계정 설정과 내보내기에는 점주 재인증이 필요하다. AI 도구도 같은 검사를 거치며 PIN과 연락처를 전달받지 않는다.

점주 PIN은 서버에서 단방향 해시로 검증하고 시도 제한·기기 잠금을 적용한다. 성공과 실패만 감사하고 PIN 원문은 로그에 남기지 않는다. Windows KINO Bridge는 등록된 매장의 출력 작업만 Core API로 받아 처리한다. 기기별 자격 증명은 OS 보안 저장소에 두고 원격 철회를 지원한다. DB에 직접 연결하지 않는다.

인터넷·AWS 장애 시 미확인 거래를 보류하고 기존 POS로 돌아간다. 오프라인 확정 쓰기 없이 복구 후 대조한다. RDS 자동 백업 14일과 PITR로 RPO 5분 이하, RTO 30분 이하를 목표로 한다. 격리 복원·거래 대조 3회 연속 성공을 검증한다. 별도 개인정보 보존 기한, 자동 삭제와 로그 원문 제거를 실자료 처리 전에 확인한다.

로컬 DB에서 실행 역할(`kino_app`)과 migration 역할(`kino_migrator`) 분리는 구현·테스트했다([역할 정의](../../scripts/db_roles.sql)). `./kino`는 프로그램마다 필요한 비밀번호만 넘긴다([표](../development.md#roles)). 매장 문맥과 RLS는 로컬 PostgreSQL에서 구현·테스트했다([ADR-008](../decisions/ADR-008-access-and-store-isolation.md)). 장애 복구와 운영 DB 역할은 설계이며 실행 검증되지 않았다.

RLS는 매장 조건을 빠뜨린 쿼리를 막는 장치다. 앱 계정으로 임의 SQL을 실행할 수 있게 된 공격자는 매장 문맥을 직접 바꿀 수 있으므로 RLS만으로 막지 못한다. SQL 삽입 방지와 자격 증명 보호가 따로 필요하다.

후속 안건(공통 오류 형식을 정하는 PR): DB 오류에서 SQLAlchemy의 파라미터는 숨겼지만, PostgreSQL 원문의 `DETAIL`에는 저장하려던 값이 남을 수 있다(예: 중복 키의 값). 공통 오류 처리는 DB 오류 원문을 응답이나 로그에 그대로 쓰지 않고 오류 종류와 SQLSTATE만 남겨야 한다. 그 전까지 `IntegrityError` 등을 `logger.exception`으로 남기지 않는다.

## 공통 쓰기 보안

- 매장과 사용자 문맥은 매 요청마다 새로 확인한다. `kino_app`은 자기 매장·자기 사용자 키만 읽고 실패를 성공으로 한 번 전환할 수 있다. 감사·Outbox는 INSERT만 가능하다.
- 입력은 HMAC-SHA-256으로 비교한다. 조립 계층에서 버전별 독립 비밀키를 주입하고 이전 버전의 마지막 기록 만료까지 유지한다. JWT 키를 재사용하지 않는다. 키가 없으면 기존 요청을 진행하지 않는다. 서비스 환경의 비밀키 배포는 업무 API 연결 시 준비한다.
- 멱등 키는 개인정보 없는 임의 식별자로 생성한다. 업무명과 대상 종류는 서버 상수만 사용한다. 응답과 이벤트는 허용한 경로만 저장한다. 필드 검사로 문자열의 의미까지 구분할 수 없으므로 업무 DTO 리뷰가 필요하다. 요청 원문·DB 오류 원문을 로그에 남기지 않는다.
- 성공 응답은 저장 당시 버전의 허용 필드로 다시 검사해 재생한다. 지원을 끝낸 버전이나 나중에 금지한 필드가 있으면 내용 없이 중단하고 업무를 재실행하지 않는다.
- 업무 변경만 남는 일을 막기 위해 공통 쓰기가 기록을 끝내기 전의 COMMIT은 DB 트리거가 거부한다([ADR-010](../decisions/ADR-010-shared-writes.md)).
- [만료 정리](../../packages/business-core/src/restaurant/shared/db/cleanup.py)는 매장 단위다. 운영 정리 역할과 정기 실행은 미구현이다. 앱에 DELETE나 소유자 권한을 주지 않는다. 정리 역할을 만들 때는 아래를 함께 준비한다. policy가 빠지면 PostgreSQL이 오류 없이 0행을 주므로 정리 함수가 먼저 확인하고 중단한다.
  - `shared` 스키마 USAGE, `shared.idempotency_records`의 SELECT·DELETE와 `UPDATE (expires_at)`(행 잠금에 필요), `BYPASSRLS` 없음
  - 그 역할에만 적용되는 policy. `USING (expires_at <= now())`처럼 만료된 행으로 좁힌다

참고: [PostgreSQL RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html), [MCP security](https://modelcontextprotocol.io/docs/2025-11-25/tutorials/security/security_best_practices).
