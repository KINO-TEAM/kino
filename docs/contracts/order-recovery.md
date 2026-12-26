# ORD-05 최초 접수 결과 조회

**기본 비활성.** 승인된 격리 시험에서만 서버 조립 시 `create_app(..., order_recovery=True)`로 조회 경로를 등록한다. 기본 서버와 AWS 배포는 이 경로를 열지 않는다. D09의 복구 참조 보존·조회 권한 승인과 DATA-01·AUTH-01의 격리 검증은 남아 있다. 운영 배포, 기기 보관 정책, 재접수 허용 여부를 이 경로에서 결정하지 않는다.

## 요청과 결과

`POST /v1/stores/{store_id}/orders/recover`는 읽기 전용이다. 본문에는 최초 접수 때의 [OrderCreateRequest](../../packages/contracts/orders.md)를 그대로 보낸다. 키와 입력이 URL에 남지 않도록 쿼리 매개변수를 받지 않는다.

- 기존 Bearer 인증과 `StoreAccess.open`으로 매 요청마다 소속과 `ORDER_READ`를 확인한다. 같은 매장의 점주도 다른 계정의 접수 키를 조회할 수 없다.
- `Idempotency-Key` 헤더 하나에 최초 접수 키를 넣는다. 매장·행위자·가격·키를 본문으로 받지 않는다. 생성과 같은 JSON 직렬화로 생략한 필드와 명시한 기본값을 구별한다.
- 성공은 `200 Order`와 `Cache-Control: no-store`다. 주문 UUID, 번호, 영업일, 접수 시각, 개정 1, 당시 품목·옵션과 가격을 돌려준다. 현재 지원하는 포장·미수 주문에서만 가능하며 연락처·고객 ID·메모·요청사항은 항상 null이다. 생성 재시도용 `Idempotent-Replayed` 헤더는 없다.

## 확인 순서

1. [OrderService.recover](../../packages/business-core/src/restaurant/workflows/public.py)가 인증된 매장·사용자와 고정 업무 `orders.order.create`로 [inspect_key](../../packages/business-core/src/restaurant/shared/db/writes.py)를 호출한다. 기존 READ COMMITTED 트랜잭션에서 접수·정리와 같은 키 잠금을 얻고, 저장 당시 버전의 입력 해시와 만료 시각을 확인한다. [expires_at](../../packages/business-core/src/restaurant/shared/idempotency.py)은 성공 시점부터 한국 시각 달력 3개월이며 조회로 연장하지 않는다.
2. 성공 기록의 응답 버전 1과 상태 201, 허용 필드를 확인한다. 같은 트랜잭션에서 [주문 저장소](../../packages/business-core/src/restaurant/orders/repository/orders.py)의 매장별 상세를 읽고 작성자와 접수 응답 전체를 대조한다. 요청 순서대로 메뉴·옵션 ID와 수량을 비교하고 저장된 기본가·옵션가로 단가와 합계를 검산한다. 현재 메뉴를 참조하지 않는다.
3. 현 DB에는 별도 개정 이력이 없다. 원본이 없거나 개정 1이 아니면 조회를 중단한다. 합성 [개정 이력](order-reconciliation.md)으로 보완하지 않는다. 주문·멱등 기록·감사·Outbox를 쓰거나 재접수하지 않는다. 기존 앱 역할에 감사·Outbox 조회 권한을 추가하지 않는다.

## 실패

오류는 공통 `Problem` 형식이며 주문 정보나 재접수 허가를 포함하지 않는다. 클라이언트는 미확인 상태를 유지하고 장부와 대조한다. 키·본문·저장 응답·토큰·DB 오류 원문을 로그에 남기지 않는다.

| HTTP            | 조건                                                                                                                                                         |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 400             | 키 누락·중복·형식 오류, 쿼리 매개변수                                                                                                                        |
| 401 / 403 / 404 | 인증 실패 / 조회 권한 부족 / 소속 매장 아님                                                                                                                  |
| 422             | 입력 계약 오류 또는 같은 키의 다른 입력(`IDEMPOTENCY_KEY_REUSED`)                                                                                            |
| 409             | 잠금 경합(`IDEMPOTENCY_IN_PROGRESS`), 만료(`IDEMPOTENCY_KEY_EXPIRED`), 성공 미확인·과거 해시 키 부재·응답 또는 원본 불일치(`IDEMPOTENCY_RESULT_UNAVAILABLE`) |
| 503             | 입력 해시 설정 없음(`WRITE_UNAVAILABLE`)                                                                                                                     |
