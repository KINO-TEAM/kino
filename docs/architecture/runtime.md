# Runtime flows

## Proposed order flow

StoreAccess 트랜잭션 시작 → 매장·권한 확인 → 멱등 잠금과 기록 확인 → SAVEPOINT 안에서 메뉴 확인과 주문 저장 → 재고 처리 → 주방 티켓 → 감사 로그/Outbox → 커밋 → Worker 알림 → KDS 최신 조회.

재고 예약 여부와 접수 시점은 미결정이다. 위 흐름을 확정 업무 정책으로 구현하지 않는다. 함께 성공해야 하는 내부 변경만 원자화한다. 외부 API·LLM·화면 전송을 DB 트랜잭션에 넣지 않는다.

## 공통 쓰기

현재 [run_write](../../packages/business-core/src/restaurant/access/service/writes.py)는 권한을 확인한 후 같은 트랜잭션에서 키를 잠근다. 다른 입력은 거부하고 성공 기록은 재생한다. 신규 요청과 업무 거부 뒤의 재시도만 handler에 들어간다. 업무 거부는 SAVEPOINT를 되돌리고 키와 입력 해시를 커밋한다. 성공 시 업무 변경·결과·감사 기록·필요한 Outbox를 모두 커밋한다.

`If-Match`로 중복을 막는 수정·삭제는 같은 파일의 `run_change`를 쓴다. 멱등 키와 저장된 응답이 없을 뿐 권한 확인, SAVEPOINT, 감사 기록, Outbox는 같은 코드를 지난다. 커밋 결과를 모르면 재실행하지 않고 다시 조회하게 한다.

커밋 확인 중 연결이 끊기면 새 문맥에서 권한, 동일 키 잠금, 최신 기록 순으로 확인한다. 결과가 불명확하면 진행 중으로 둔다. [ADR-010](../decisions/ADR-010-shared-writes.md)과 [사용법](../../packages/business-core/README.md)을 따른다. 이벤트 전달과 정기 실행은 후속 작업이다.

## Cancellation

조리 전: 주문·주방·미소비 예약의 일관된 취소를 검토한다.
조리 후: 중단 가능 여부와 승인·폐기 정책을 확인한다. 소비된 재고를 자동 복구하지 않는다.
실제 환불은 MVP 제외. 외부 취소/결제 상태가 불명이면 확인 필요로 표현한다. 내부 취소를 외부 POS의 취소 완료로 표시하지 않는다.

후보 주문 상태: Accepted → Completed 또는 CancelPending → Cancelled/Accepted. Kitchen 상태는 별도로 Queued/Preparing/Ready/Served/Stopped를 가진다. 부분 취소·수정·완료 조건 결정 전 enum을 확정하지 않는다.

## Events and jobs

영속 Outbox는 업무 변경과 같은 트랜잭션에 기록한다. event_id/type/schema_version/store_id/aggregate_id/aggregate_version/occurred_at/correlation_id/causation_id/payload를 계약 후보로 둔다.
전달은 at-least-once. 소비자 처리 ID·업무 유일성·버전 검사를 사용한다. 글로벌 순서나 exactly-once를 가정하지 않는다. 재시도 lease 만료와 실패 보관/수동 재처리가 필요하다.
정기 실행은 schedule_id + scheduled_for로 중복을 막고 시간대·누락 정책을 업무별로 정의한다. AI 판단 불필요한 작업은 일반 코드로 실행한다.

## Questions this architecture answers

- AI 중단: Core·DB가 정상이라면 GUI와 결정적 업무는 지속된다.
- 새 플랫폼: 기존 계약으로 표현 가능하면 Adapter·매핑·설정·계약 테스트 변경. 새 업무 의미는 계약 리뷰 필요.
- KDS 누락: 알림은 힌트, 최신 상태는 API 재조회. 재연결/주기 보정으로 복구.
