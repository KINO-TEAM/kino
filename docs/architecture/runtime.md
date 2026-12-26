# Runtime flows

## Proposed order flow

[ADR-015](../decisions/ADR-015-order-transaction.md)의 주문 생성 경계는 StoreAccess 트랜잭션 시작 → 매장·권한 확인 → 멱등 잠금과 기록 확인 → SAVEPOINT 안에서 메뉴 확인과 주문 저장 → 감사 로그·Outbox·멱등 결과 → 커밋이다.

후속 설계안은 커밋 이후 Worker가 이벤트를 전달하고 주방·재고 소비자가 중복을 걸러 처리한 뒤 KDS가 최신 상태를 조회하는 흐름이다. D13에서 검토하기 전에는 재고 처리·주방 티켓 저장을 주문 생성 트랜잭션에 추가하지 않는다.

[ADR-033](../decisions/ADR-033-store-policies.md)에 따라 접수 시 예약하고 직원이 직접 완료했을 때만 소비한다. 부족하면 경고하고 자동 품절은 끈다. 모듈 간 트랜잭션의 구체적인 범위는 D13에서 검토한다. 함께 성공해야 하는 내부 변경만 원자화한다. 외부 API·LLM·화면 전송을 DB 트랜잭션에 넣지 않는다.

## 공통 쓰기

현재 [run_write](../../packages/business-core/src/restaurant/access/service/writes.py)는 권한을 확인한 후 같은 트랜잭션에서 키를 잠근다. 다른 입력은 거부하고 성공 기록은 재생한다. 신규 요청과 업무 거부 뒤의 재시도만 handler에 들어간다. 업무 거부는 SAVEPOINT를 되돌리고 키와 입력 해시를 커밋한다. 성공 시 업무 변경·결과·감사 기록·필요한 Outbox를 모두 커밋한다.

`If-Match`로 중복을 막는 수정·삭제는 같은 파일의 `run_change`를 쓴다. 멱등 키와 저장된 응답이 없을 뿐 권한 확인, SAVEPOINT, 감사 기록, Outbox는 같은 코드를 지난다. 커밋 결과를 모르면 재실행하지 않고 다시 조회하게 한다.

커밋 확인 중 연결이 끊기면 새 문맥에서 권한, 동일 키 잠금, 최신 기록 순으로 확인한다. 결과가 불명확하면 진행 중으로 둔다. [ADR-010](../decisions/ADR-010-shared-writes.md)과 [사용법](../../packages/business-core/README.md)을 따른다. 이벤트 전달과 정기 실행은 후속 작업이다.

## Cancellation

조리 전에는 기존 주문 키와 기존 항목 가격을 유지해 수정하고 취소 시 예약을 해제한다. 완료 전 취소에는 사유와 점주 PIN이 필요하다. 직원 완료 후에는 점주 승인을 유지하되 수정·취소 사유는 생략하고 취소 시 폐기 여부만 확인한다.
조리 시작 후 수정은 주방 확인을 거친다. 직원 완료 전에는 예약만 있다. 조리 전 취소는 예약 해제, 조리 중 취소는 폐기 여부 확인 후 대조까지 보류한다. 직원 완료 후 취소는 폐기 여부만 확인하고 사유 입력과 자동 복원은 없다. 금액 변경에는 점주 PIN을 요구하고 결제 후에는 차액 대조 전까지 막는다.
실제 환불은 MVP 제외. 외부 취소/결제 상태가 불명이면 확인 필요로 표현한다. 내부 취소를 외부 POS의 취소 완료로 표시하지 않는다.

화면 흐름은 접수 → 조리 대기 → 조리 중 → 조리 완료 → 배달 출발 또는 픽업 대기 → 완료다. 주문·주방·결제·배달 상태는 분리하고 세부 enum은 계약에서 검증한다.

## Events and jobs

영속 Outbox는 업무 변경과 같은 트랜잭션에 기록한다. event_id/type/schema_version/store_id/aggregate_id/aggregate_version/occurred_at/correlation_id/causation_id/payload를 계약 후보로 둔다.
전달은 at-least-once. 소비자 처리 ID·업무 유일성·버전 검사를 사용한다. 글로벌 순서나 exactly-once를 가정하지 않는다. 재시도 lease 만료와 실패 보관/수동 재처리가 필요하다.
정기 실행은 schedule_id + scheduled_for로 중복을 막고 시간대·누락 정책을 업무별로 정의한다. AI 판단 불필요한 작업은 일반 코드로 실행한다.

## Questions this architecture answers

- AI 중단: Core·DB가 정상이라면 GUI와 결정적 업무는 지속된다.
- 새 플랫폼: 기존 계약으로 표현 가능하면 Adapter·매핑·설정·계약 테스트 변경. 새 업무 의미는 계약 리뷰 필요.
- KDS 누락: 알림은 힌트, 최신 상태는 API 재조회. 재연결/주기 보정으로 복구.
