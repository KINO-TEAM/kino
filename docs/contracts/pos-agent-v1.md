# POS와 비서가 같은 주문을 찾는 기준 v1

주문 HTTP 계약은 [main b05a2b3](https://github.com/KINO-TEAM/kino/commit/b05a2b3eb8acbc67c80b947612d06640f8848725)을 따른다. DEMO-01~04는 기존 HTTP 경로만 사용한다. 여섯 업무에서 쓰는 Python 내부 참조 계약 v1도 확정했다. 이 결정으로 새 HTTP 경로나 MCP 쓰기 권한을 열지 않는다.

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

## SIX-01 내부 참조 계약 v1

아래 링크는 #129 병합 전의 검증용 SHA를 가리킨다. 병합 후에는 main의 `packages/contracts/src/kino_contracts/six.py`와 `fixtures/mvp/six.json`을 참조한다.

[확정 모델](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/packages/contracts/src/kino_contracts/six.py)과 [합성 입력 6건](https://github.com/KINO-TEAM/kino/blob/a2f9f3878d49798c3e1e6e0566f91f51f4ffa583/fixtures/mvp/six.json)이 적용 기준이다. 주방·예약·가격·재고·토스·혼잡에서 매장과 업무 대상 전체, 버전을 Core의 근거와 대조한다. 근거 부족은 미확인, 매장·대상·버전 불일치는 거부다. 일치 판정만으로 쓰기나 발송을 실행하지 않는다.

현석이 확정하고 성근에게 알렸다. [확정·공유 기록](https://github.com/KINO-TEAM/kino/pull/129#issuecomment-8061136189)에 따라 별도 회신은 필요 없다. [ADR-026](../decisions/ADR-026-parallel-development.md)의 절차로 기존 #129를 마친 뒤 의존 작업에서 사용한다.
