# Security and reliability

인증 → 매장 소속/업무 권한 → 승인/현재 상태 검사 → 제한 DB 역할/RLS 순서로 방어한다. 요청 store_id와 AI의 주장을 신뢰하지 않는다. Runtime은 운영 DB 자격 증명을 갖지 않는다.

직접 SQLAlchemy 연결에서 JWT가 자동으로 RLS 문맥이 된다고 가정하지 않는다. 검증된 사용자/매장 문맥을 트랜잭션 범위로 설정하고 기본 거부한다. 연결 풀 재사용 시 문맥 누출을 테스트한다. 실행 역할은 소유자·superuser·BYPASSRLS가 아니어야 한다. migration 역할은 분리한다. FORCE RLS는 쓰지 않는다(이유는 ADR-008). 복합 참조 제약을 검토한다.

승인은 행위자·매장·업무·대상·입력 해시·만료와 연결한다. 실행 시 권한·상태를 재검사한다. 기억/외부 주문 메모는 비신뢰 데이터이지 실행 지시가 아니다. 임의 SQL/셸 Tool을 제품 AI에 노출하지 않는다.

실패: 응답 유실은 멱등 키로 결과 확인, 커밋 후 전달 실패는 Outbox 재개, 중복/역순은 소비자 키·버전 검사, 외부 결과 불명은 재조회/대사, 재시도 소진은 수동 처리. AI 자원·연결 예산을 Core와 분리한다.

인터넷/DB 장애 시 로컬 저장이 거래 확정을 의미하지 않는다. 오프라인 POS 동기화는 제외이며 기존 POS 복귀 절차를 현장 검증 전에 결정한다. 백업 복원 실험·RPO/RTO·보존 기간·로그 마스킹은 운영 전 필수다.

로컬 DB에서 실행 역할(`kino_app`)과 migration 역할(`kino_migrator`) 분리는 구현·테스트했다([역할 정의](../../scripts/db_roles.sql)). `./kino`는 프로그램마다 필요한 비밀번호만 넘긴다([표](../development.md#roles)). 매장 문맥과 RLS는 로컬 PostgreSQL에서 구현·테스트했다([ADR-008](../decisions/ADR-008-access-and-store-isolation.md)). 장애 복구와 운영 DB 역할은 설계이며 실행 검증되지 않았다.

RLS는 매장 조건을 빠뜨린 쿼리를 막는 장치다. 앱 계정으로 임의 SQL을 실행할 수 있게 된 공격자는 매장 문맥을 직접 바꿀 수 있으므로 RLS만으로 막지 못한다. SQL 삽입 방지와 자격 증명 보호가 따로 필요하다.

후속 안건(공통 오류 형식을 정하는 PR): DB 오류에서 SQLAlchemy의 파라미터는 숨겼지만, PostgreSQL 원문의 `DETAIL`에는 저장하려던 값이 남을 수 있다(예: 중복 키의 값). 공통 오류 처리는 DB 오류 원문을 응답이나 로그에 그대로 쓰지 않고 오류 종류와 SQLSTATE만 남겨야 한다. 그 전까지 `IntegrityError` 등을 `logger.exception`으로 남기지 않는다.

참고: [PostgreSQL RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html), [MCP security](https://modelcontextprotocol.io/docs/2025-11-25/tutorials/security/security_best_practices).
