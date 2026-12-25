# POS와 비서가 같은 주문을 찾는 기준 v1

**확정 범위**는 [main b05a2b3](https://github.com/KINO-TEAM/kino/commit/b05a2b3eb8acbc67c80b947612d06640f8848725)의 주문 HTTP 계약과 현석 담당 데모의 소비 방식이다. DEMO-01~04는 이 기준으로 진행한다. [SIX-01 초안](https://github.com/KINO-TEAM/kino/pull/129)의 여섯 업무는 아래 기준으로 현석 측 검토를 마치고 성근의 동일 입력 확인을 기다린다. 이 문서로 새 HTTP 경로나 MCP 쓰기 권한을 열지 않는다.

## 주문 HTTP 계약

[Python 모델](../../packages/contracts/src/kino_contracts/orders.py)이 필드의 정본이다. [기존 HTTP 계약](../../packages/contracts/orders.md)과 [FastAPI 라우터](../../apps/core-api/src/core_api/rest/orders.py)가 경로와 상태 코드를 정의한다. 저장소의 생성 OpenAPI는 모델 스키마를 제공하며 경로는 라우터에서 확인한다. 타입 변경은 [ADR-013](../decisions/ADR-013-python-api-contracts.md)을 따른다.

모든 경로 앞에 `/v1/stores/{store_id}`가 붙는다. 데모 서버는 매장 A의 임시 Bearer 세션과 사장 권한을 확인한다. 현재 접수 범위는 POS 포장·미수다. 실매장 권한이나 Agent용 세션으로 전용하지 않는다.

| HTTP                     | 요청                                       | 성공             | 소비 규칙                                                                                                                  |
| ------------------------ | ------------------------------------------ | ---------------- | -------------------------------------------------------------------------------------------------------------------------- |
| POST `/orders/quote`     | OrderCreateRequest                         | 200 OrderQuote   | 서버 금액을 표시한다. 견적은 주문을 만들지 않는다.                                                                         |
| POST `/orders`           | OrderCreateRequest와 Idempotency-Key 한 개 | 201 OrderCreated | 최초 응답의 id·order_no·business_date·channel·version·total을 사용한다. 접수 후 상세 조회가 실패해도 새로 접수하지 않는다. |
| GET `/orders`            | OrderListQuery                             | 200 OrderPage    | 영업일과 조회 조건을 유지하며 next_cursor로 다음 쪽을 읽는다. items는 요약이며 summary는 집계다.                           |
| GET `/orders/{order_id}` | 주문 UUID                                  | 200 Order        | 상세의 id·business_date·channel과 선택을 대조한다. version은 상세에서 읽고 items의 수량과 selected_options를 표시한다.     |

- 표시 번호 `order_no`는 영업일별로 재사용된다. **인증된 매장 범위와 주문 UUID**로 연결한다. 목록의 `OrderSummary`에는 버전이 없다. 목록에 임의의 1을 채우지 않는다. 상세에서 다른 대상이나 기존 선택과 다른 버전이 돌아오면 이전 동작을 중단하고 다시 확인한다.
- 판정 예시로 “이 주문”은 같은 매장·영업일에서 선택한 UUID의 상세만 조회한다. 선택이 사라지거나 같은 번호가 여러 날에 있으면 다시 묻는다. 접수 상태 `accepted`로 조리 시작·완료나 배달앱 통지 성공을 유추하지 않는다. 주방용 읽기 화면에는 연락처와 메모 원문을 넘기지 않는다.
- 주문 UUID는 저장한 주문의 식별자다. `Idempotency-Key`는 한 번의 생성 시도를 식별한다. 같은 입력을 같은 키로 재시도하면 이미 성공한 결과에는 `Idempotent-Replayed: true`가 붙는다. 키 누락·중복은 400, 유효한 다른 입력으로 키 재사용은 422 `IDEMPOTENCY_KEY_REUSED`다. 409는 문제 코드에 따라 처리 중·결과 미확인·메뉴 변경을 구분한다. 응답을 잃으면 먼저 장부와 대조하고 새 키로 자동 재접수하지 않는다. [공통 쓰기 처리](../../apps/core-api/src/core_api/rest/keyed.py)의 입력 해시 키는 서버에만 둔다.
- 세션 누락·만료는 데모에서 401, 허용되지 않은 매장 경로는 404다. 타 매장 후보로 자동 전환하지 않는다. 권한이나 출처가 확인되지 않으면 조회를 멈춘다. 세션 종료 시 이전 화면과 보류 응답을 폐기한다.

## SIX-01 인계 기준

[동일 커밋의 Python 계약](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/packages/contracts/src/kino_contracts/six.py)과 [합성 입력 6건](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/fixtures/mvp/six.json)을 함께 확인한다. 아래는 Python 내부 비교 대상이다. 점주·POS가 전달한 `Reference(store_id, target, version)`와 인증된 Core가 별도로 조회한 `Evidence`를 구분한다. 버전은 해당 대상의 양의 정수다. 인증 매장과 확정 근거는 모델이나 클라이언트가 지정하지 않는다.

| target.kind | target의 나머지 필드           | Core의 확정 출처   | 비교하는 버전       |
| ----------- | ------------------------------ | ------------------ | ------------------- |
| kitchen     | order_id, channel              | accepted_order     | 접수 주문           |
| reservation | order_id, reservation_id       | reservation        | 예약 변경 차수      |
| price       | channel, menu_item_id, size_id | catalog            | 카탈로그 개정       |
| inventory   | business_date, recipe_version  | inventory          | 집계 개정           |
| toss        | order_id, transaction_ref      | direct_order_match | 직접 주문 대조 기록 |
| load        | business_date                  | kitchen_board      | 주방 관측 개정      |

1. 인증 매장 불일치는 `rejected/wrong_store`로 중단한다. 상대 매장 정보를 돌려주지 않는다.
2. 출력·재출력·팝업뿐이거나 근거가 없으면 `unknown/unconfirmed`다. 현재 대상이 확인될 때까지 재조회한다.
3. 대상 전체가 다르면 `rejected/wrong_target`, 같은 대상의 버전이 다르면 `rejected/stale_version`이다. 자동 대체나 자동 실행을 하지 않는다.
4. `matched/same_reference`는 참조 일치만 뜻한다. 변경·수금·발송은 업무 서비스에서 권한과 명시적 확인, 최신 입력, 멱등성과 감사 기록을 따로 검증한다.

현석은 POS 선택·표시·재조회와 위 오류 처리를 맡는다. 성근은 [#129 검토 절차](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/docs/contracts/six.md)에 따라 같은 예시에서 도구의 입력·확정 출처와 거부 처리를 확인한다. 검토 시점의 합성 버전은 실제 저장값으로 사용하지 않는다. 두 담당자의 확인이나 이견 해소 후 [ADR-026](../decisions/ADR-026-parallel-development.md) 절차로 기존 PR을 재개한다.
