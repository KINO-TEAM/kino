# ADR-010 공통 쓰기와 멱등 기록 보존

Status: accepted (합의 범위), 2026-12-17. 박성근이 전달한 팀 합의와 [계약 1절](../contracts/menu-orders-v1-draft.md)을 따른다. 아래 구현 선택은 코드 리뷰 대상이다.

## Context

주문이 저장된 뒤 전송이 끊겨도 단말은 같은 키로 결과를 확인할 수 있어야 한다. 품절이 풀린 경우에는 같은 주문을 다시 시도할 수 있어야 한다.

## Decision

- 모듈별 PostgreSQL 스키마를 사용한다. 공통 멱등 기록, 감사 기록, Outbox의 소유 스키마는 `shared`다.
- 매장·행위자·업무 안에서 키와 정규화한 입력의 해시를 연결한다. 같은 키에 다른 입력은 거부한다. 업무 거부 후에는 키와 해시를 보존해 같은 입력을 다시 검증한다. 성공 후에는 최초 성공 상태 코드와 본문을 재생한다.
- 실패는 최초 기록, 성공은 성공 시각부터 달력 기준 3개월을 보존한다. 성공 전환 시 한 번 다시 계산하며 반복 실패와 재생은 만료를 연장하지 않는다.
- 성공 본문은 개인정보를 제외하고 이벤트는 종류와 버전별 허용 필드만 저장한다. 감사 기록은 추가 전용이다. 멱등 기록 외의 보존 정책은 [D09](open-questions.md)에 남긴다.

## Alternatives and consequences

- 구현은 트랜잭션 잠금과 복합 UNIQUE를 함께 쓴다. 잠금 충돌 시 진행 중으로 처리하고 실제 조회는 원래 범위와 키로 한다. 잠금용 해시가 충돌해도 다른 업무의 결과를 반환하지 않는다.
- 실패 응답을 고정하면 재입고 후에도 주문할 수 없다. 키를 없애면 바뀐 입력도 수락하게 된다. SAVEPOINT로 업무 변경만 취소하고 바깥 트랜잭션에 입력 연결을 남긴다.
- 한국 시간 같은 시각에 3개월을 더하고 대상 월에 같은 날짜가 없으면 말일을 쓴다. 아직 정리되지 않은 만료 키는 `ExpiredKey`로 중단한다. 삭제 후에는 이전 키를 인식할 수 없으므로 오랜 요청은 결과를 먼저 대사한다.
- [계약 1절](../contracts/menu-orders-v1-draft.md)의 타임아웃 규칙([#28](https://github.com/KINO-TEAM/kino/pull/28))에 따라 커밋 여부를 모르면 재실행하지 않고 진행 중으로 답한다. 롤백과 성공 결과 없음을 확인하면 `WriteRolledBack`으로 알리고, 같은 키의 다음 요청이 처음처럼 처리한다. 단일 쓰기 DB와 READ COMMITTED를 전제한다. 복제 지연이나 장애 조치 후의 대사는 별도 검증 대상이다.

### 잠금을 푸는 시점

- 키 잠금은 트랜잭션과 함께 끝난다. 앱과 DB 사이가 끊겼는데 DB가 모르면 잠금이 남아 같은 키가 계속 진행 중이 된다. 앱 연결에 `idle_in_transaction_session_timeout`을 걸어 DB가 그 트랜잭션을 취소하게 한다. SQL을 실행하는 시간은 세지 않으며 migration 연결에는 걸지 않는다.
- 초기값은 **30초**다. 실측으로 정한 값이 아니다. handler는 외부 호출을 하지 않으므로 SQL 사이에 이만큼 쉴 일이 없다고 본다. `KINO_DB_IDLE_IN_TRANSACTION_SECONDS`로 5~300초 사이에서 조정한다. 제한 없음(0)은 설정 오류로 거부한다. 운영 지표가 생기면 다시 정한다.
- TCP 설정은 목적이 다르다. 응답 없는 DB를 **앱이** 알아채기 위한 것이다. 기본값으로는 COMMIT 응답을 기다리는 스레드가 길게 멈춘다(유휴 감지 2시간, 재전송 약 15분). keepalive 10초·5초·3회와 `tcp_user_timeout` 25초로 약 25초 안에 끊고 결과 확인 절차로 넘어간다. DB 쪽 잠금보다 먼저 알아채도록 30초보다 짧게 잡았다. `tcp_user_timeout`은 Linux에서만 동작한다.
- SQL 실행 자체가 길어지거나 다른 행 잠금을 기다리는 시간은 제한하지 않는다. `statement_timeout`·`lock_timeout`은 실제 업무 쿼리를 잰 뒤 정한다.

### 업무 변경만 남는 일 막기

- handler가 직접 COMMIT하면 감사·Outbox·멱등 기록 없이 업무만 저장된다. 커밋 뒤에 알아채면 늦으므로 DB가 COMMIT을 거부하게 한다. 공통 쓰기는 시작할 때 `shared.write_guards`에 표시를 넣고 기록을 마치면 지운다. 지연 제약 트리거가 COMMIT 때 닫혔는지 확인하고 아니면 트랜잭션 전체를 취소한다.
- SQLAlchemy 이벤트로 `commit()`만 막는 안은 SQL로 보낸 `COMMIT`과 드라이버 호출을 놓쳐 택하지 않았다. 대신 쓰기마다 SQL 두 번이 늘어난다(아래 SAVEPOINT를 더하면 세 번). 표시 테이블은 커밋된 행이 없어 UNLOGGED다.
- 같은 스레드에서 별개 트랜잭션을 여는 것은 `UnitOfWork`가 거부한다. 새 스레드나 별도 엔진, 공통 쓰기를 아예 쓰지 않는 코드는 막지 못해 리뷰에 맡긴다.
- COMMIT 검사만으로는 업무가 되돌려졌는데 성공 기록이 남는 일을 알 수 없다. handler가 끝나면 공통 SAVEPOINT가 그대로 열려 있는지 Session과 Connection에서 확인하고, 아니면 전체를 취소한다. handler가 스스로 열고 닫은 SAVEPOINT는 허용한다. DB 오류를 잡고 `BusinessRejected`로 거부하는 것도 정상이다.
- `flush()`가 실패하면 Session만 멈추고 먼저 얻은 Connection은 계속 쓸 수 있다. 그래서 업무 전체를 감싸는 SAVEPOINT를 SQL로 하나 더 만들고, 거부는 언제나 그 지점으로 되돌린다. SQLAlchemy가 모르는 지점이라 handler가 객체로 끝낼 수 없고, 지점이 사라졌으면 DB 오류로 전체가 취소된다. Connection의 `begin_nested()`로 만드는 안은 SQL이 한 번 더 들고 handler가 같은 Connection에서 끝낼 수 있어 택하지 않았다.
- SQLAlchemy가 안쪽 SAVEPOINT에 붙인 내부 이름으로 `ROLLBACK TO SAVEPOINT`를 직접 보내고 성공을 반환하는 코드는 알아채지 못한다. 실수로 쓸 수 있는 형태가 아니어서 리뷰에 맡긴다.

### 키 없는 수정·삭제

- 계약의 PATCH·DELETE는 `If-Match`로 중복을 막으므로 멱등 키를 새로 요구하지 않는다. `run_change`가 같은 권한 확인·SAVEPOINT·감사·Outbox 코드를 쓰고 멱등 기록만 남기지 않는다.
- 키가 필요한 업무의 우회로가 되지 않도록 계약 타입을 나누고 업무명 끝말(`.update`, `.delete`)로 종류를 고정한다. 버전 없는 요청은 만들 때 거부한다. 계약에 `If-Match`가 없는 업무만 명시적으로 예외를 선언한다.
- 저장한 응답이 없어 커밋 결과를 모르면 확인할 방법이 없다. 실패나 성공으로 추측하지 않고 `ChangeUnconfirmed`로 알린다.

### 응답 버전

- 저장한 응답은 저장 당시 버전의 허용 필드로 검사해 재생한다. 새 버전은 읽기를 먼저 배포하고 쓰기를 나중에 켠다. 그래야 배포 도중이나 되돌린 뒤의 서버도 새 기록을 읽는다.
- 지원을 끝낸 버전이나 나중에 개인정보로 분류한 필드가 있으면 `ResultUnavailable`로 중단한다. 필드만 빼고 주는 안은 화면이 온전한 응답으로 오해할 수 있어 택하지 않았다.

## Evidence

2026-12-17 박성근·오현석의 팀 논의 결과(모듈별 스키마 포함, 별도 GitHub 기록 없음), [계약 반영 #27](https://github.com/KINO-TEAM/kino/pull/27), [타임아웃 규칙 #28](https://github.com/KINO-TEAM/kino/pull/28), [쓰기 예시와 복구 절차](../../packages/business-core/README.md), [PostgreSQL 통합 테스트](../../packages/business-core/tests/shared/db/test_shared_writes_integration.py).
