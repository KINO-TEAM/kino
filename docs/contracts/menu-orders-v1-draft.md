# 메뉴·주문 계약 초안 v1 (리뷰용)

상태: 초안, 2026-12-16. 역할 B(메뉴·주문, 오현석) 1차 목표 "메뉴 등록 → 주문 → DB 저장 → 화면 조회"의 API 형식이다. 확정이 아니며 리뷰 후 고친다. [D08](../decisions/ADR-013-python-api-contracts.md)에 따라 리뷰한 계약을 `packages/contracts`의 Python 모델로 옮긴다. 그때까지 이 문서는 메뉴·주문 API 논의용 초안으로 유지한다.

범위: 메뉴 등록·목록·단건 조회, 메뉴 그룹, 옵션 그룹·옵션(2026-12-16 추가 초안, [2-1절](#2-1-메뉴-그룹옵션-추가-초안)), 주문 생성·목록·상세. 범위 밖: 메뉴·옵션 수정·삭제, 주문 수정·취소, 주방 티켓, 결제·영수증, 외부 플랫폼 주문, MCP Tool. 이 항목들은 다음 버전에서 다룬다.

표기: ⚠️ = 미결정 항목에 걸려 있어 임시값을 쓴 곳. 임시값은 결정을 대신하지 않는다.

## 1. 공통 규칙

| 항목            | 규칙                                                                                                                                                                                  |
| --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 경로            | `/v1/stores/{store_id}/...`. 경로의 `store_id`는 인증된 사용자의 매장 문맥과 일치하는지 검사만 한다. 다르거나 소속이 없으면 `404 STORE_NOT_FOUND`(존재 여부를 숨김)                   |
| 인증            | `Authorization: Bearer <token>`. ⚠️ 실제 공급자는 [D06](../decisions/open-questions.md). 1차는 개발용 토큰                                                                            |
| ID              | UUID 문자열 ([ADR-005](../decisions/ADR-005-id-money-time.md))                                                                                                                        |
| 금액            | `{ "amount": 12000, "currency": "KRW" }`. `amount`는 0 이상 정수 원. 금액 계산은 서버만 한다 (ADR-005)                                                                                |
| 시각            | 서버가 찍는다. 시간대가 붙은 ISO-8601 (`2026-12-16T13:05:00+09:00` 또는 `Z`). 클라이언트가 보낸 시각은 기록 근거로 쓰지 않는다 (ADR-005)                                              |
| 멱등성          | 쓰기(POST)는 `Idempotency-Key` 헤더 필수(UUID 권장, 1~64자). 키는 (매장, 행위자, 업무) 범위에서 유일. 아래 "멱등성 동작" 참고                                                         |
| 동시 수정       | 리소스마다 `version`(정수, 1부터). 수정 API가 생기면 `version` 비교로 충돌을 막는다 (이번 범위엔 수정 없음)                                                                           |
| 목록            | 커서 페이지. 요청 `?limit=50&cursor=...`(limit 1~100, 기본 50), 응답 `{ "items": [...], "next_cursor": "..." \| null }`                                                               |
| 오류            | `application/problem+json`. 본문 `{ "type", "title", "status", "code", "detail", "errors"?, "correlation_id" }`. `code`는 화면·에이전트가 분기하는 값이고 `detail`은 사람이 읽는 문장 |
| 추적            | 모든 응답 헤더에 `X-Correlation-Id`. 단일 UUID 요청값은 이어 쓰고 누락·중복·형식 오류면 서버가 새 UUID를 만든다                                                                       |
| 감사 기록       | 모든 쓰기는 같은 트랜잭션에 감사 기록을 남긴다: 행위자 종류(user/ai/system)·행위자 ID·매장·업무·대상 ID·입력 해시·correlation_id·시각. 조회는 남기지 않는다                           |
| 알 수 없는 필드 | 요청 본문의 모르는 필드는 `422 VALIDATION_FAILED`로 거부한다(오타가 조용히 무시되지 않게)                                                                                             |

목록의 `Page[T]`는 위의 커서 페이지 형식이며 `items`에 T 타입의 항목을 담는다. 첫 요청에는 `cursor`를 생략한다. `cursor`와 `next_cursor`에 빈 문자열은 허용하지 않는다. 다음 요청은 같은 필터로 응답의 `next_cursor`를 해석하거나 바꾸지 않고 `cursor`로 보낸다. `next_cursor`가 `null`이면 마지막 페이지다.

### 멱등성 동작

| 상황                                    | 응답                                                                                                                                                                                                                           |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 처음 보는 키                            | 정상 처리, 결과 저장                                                                                                                                                                                                           |
| 같은 키 + 같은 본문, 처음 요청 완료됨   | 처음과 같은 상태 코드·본문. 헤더 `Idempotent-Replayed: true`                                                                                                                                                                   |
| 같은 키 + 같은 본문, 처음 요청 처리 중  | `409 IDEMPOTENCY_IN_PROGRESS` (잠시 후 같은 키로 재시도)                                                                                                                                                                       |
| 같은 키 + 다른 본문                     | `422 IDEMPOTENCY_KEY_REUSED`                                                                                                                                                                                                   |
| 헤더 없음                               | `400 IDEMPOTENCY_KEY_REQUIRED`                                                                                                                                                                                                 |
| 처음 요청이 업무 검증으로 실패(품절 등) | 실패 응답은 저장하지 않고 키·입력 해시만 남긴다. 같은 키 + 같은 본문은 다시 처리한다(그사이 품절이 풀리면 성공). 같은 키 + 다른 본문은 `422 IDEMPOTENCY_KEY_REUSED`                                                            |
| 처음 요청이 서버 오류·타임아웃으로 끝남 | 타임아웃만으로는 커밋 여부를 알 수 없다. 서버가 멱등 기록을 조회해 성공 결과가 있으면 그대로 돌려주고, 롤백이 확인되고 성공 결과가 없을 때만 처음처럼 다시 처리한다. 커밋 여부가 아직 불명확하면 `409 IDEMPOTENCY_IN_PROGRESS` |

"같은 본문"은 정규화한 JSON의 해시로 비교한다.

멱등 규칙 (2026-12-17 결정, 박성근 제안·오현석 확인):

- **입력이 바뀌면 화면이 새 키를 만든다.** 품절 뒤 장바구니를 고치면 본문이 달라지므로 같은 키는 `422 IDEMPOTENCY_KEY_REUSED`로 거부된다. 본문이 그대로인 재시도(연결 끊김, 응답 유실)만 같은 키를 쓴다.
- **업무 실패와 서버 오류를 나눈다.** 품절·없는 메뉴 같은 업무 실패는 결과가 정해진 실패이고, 서버 오류·타임아웃은 결과를 아직 모르는 상태다. 주문이 커밋된 뒤 응답만 끊겼을 수 있으므로 타임아웃을 "커밋 안 됨"으로 보지 않는다. 다시 처리는 롤백이 확인되고 저장된 성공 결과가 없을 때로 한정하고, 그 밖에는 멱등 기록을 조회해 성공 결과를 재생하거나 확인될 때까지 진행 중으로 둔다([보안·신뢰성](../architecture/security-reliability.md): 응답 유실은 멱등 키로 결과 확인). 처리 중인 키는 "진행 중"으로 잠가 두고 같은 키가 동시에 오면 `409 IDEMPOTENCY_IN_PROGRESS`로 답한다. 잠금은 업무와 같은 트랜잭션에 걸고 그 트랜잭션이 끝나면 풀린다. 연결이 끊겨 방치된 트랜잭션은 DB가 제한 시간 뒤 취소한다([ADR-010](../decisions/ADR-010-shared-writes.md)).
- **저장하는 성공 응답에는 개인정보를 넣지 않는다.** 그래서 쓰기 API의 성공 응답은 ID·번호·상태·금액·시각 같은 업무 필드만 담고, 손님 이름·전화번호·주소는 조회 API로만 준다(주문 생성은 3절 `OrderCreated`). 재요청 때는 저장된 응답만으로 처음과 같은 본문을 돌려준다.
- **보존 기간은 달력 기준 3개월.** 실패 기록은 처음 기록한 때부터, 성공 기록은 성공한 때부터 센다. 재시도나 저장된 결과 반환으로는 기간을 늘리지 않는다. 지난 기록은 `core-worker`의 정기 작업이 지운다. 주문 복구는 [ADR-033](../decisions/ADR-033-store-policies.md)에 따라 동일한 접수 멱등 기록의 유효기간을 따른다. 주문 원장의 보관 기한은 바뀌지 않으며, 손님 개인정보 보관 기간([D09](../decisions/open-questions.md))과는 따로 정한다.

## 2. 메뉴 (catalog)

2절과 2-1절의 HTTP 데이터 형식은 [Python 계약 모델](../../packages/contracts/src/kino_contracts/catalog.py)에서 관리한다. [POS 대조표](../../packages/contracts/README.md)에 화면별 사용처와 3-4절 제안의 적용 범위를 기록했다.

### MenuItem

| 필드               | 타입         | 규칙                                                                                                |
| ------------------ | ------------ | --------------------------------------------------------------------------------------------------- |
| `id`               | UUID         | 서버 생성                                                                                           |
| `name`             | 문자열       | 앞뒤 공백 제거 후 1~40자. 같은 매장 안 중복 허용 여부 ⚠️ 임시: 허용                                 |
| `price`            | Money        | 0 이상 정수 원                                                                                      |
| `sale_status`      | 문자열       | `on_sale`(판매 중) \| `sold_out`(품절). ⚠️ `hidden`(숨김)은 메뉴 수정 API와 함께 다음 버전에서 검토 |
| `sort_order`       | 정수         | 화면 표시 순서. 생략하면 마지막                                                                     |
| `menu_group_id`    | UUID \| null | 속한 메뉴 그룹(2-1절). 생략하면 그룹 없음                                                           |
| `option_group_ids` | UUID 배열    | 이 메뉴에 붙는 옵션 그룹, 화면 표시 순서대로. 생략하면 빈 배열(2-1절)                               |
| `version`          | 정수         | 서버 관리                                                                                           |
| `created_at`       | 시각         | 서버 시각                                                                                           |
| `updated_at`       | 시각         | 서버 시각                                                                                           |

### API

| 메서드·경로                                 | 설명      | 성공                 | 주요 오류                            |
| ------------------------------------------- | --------- | -------------------- | ------------------------------------ |
| `POST /v1/stores/{store_id}/menu-items`     | 메뉴 등록 | `201` MenuItem       | `422 VALIDATION_FAILED`, 멱등성 오류 |
| `GET /v1/stores/{store_id}/menu-items`      | 메뉴 목록 | `200` Page[MenuItem] | `422 VALIDATION_FAILED`(잘못된 필터) |
| `GET /v1/stores/{store_id}/menu-items/{id}` | 메뉴 단건 | `200` MenuItemDetail | `404 MENU_ITEM_NOT_FOUND`            |

- 등록 요청 본문: `name`, `price`, `sale_status`(생략 시 `on_sale`), `sort_order`(선택), `menu_group_id`(선택), `option_group_ids`(선택). 같은 매장의 그룹·옵션 그룹이 아니면 `422 VALIDATION_FAILED`.
- 단건 조회는 주문 화면이 바로 쓸 수 있게 `option_groups`(OptionGroup 전체, `option_group_ids` 순서)를 펼쳐서 준다. 목록은 ID만 준다.
- 목록 필터: `?sale_status=on_sale`. 정렬은 `sort_order`, 같으면 `created_at` 오름차순.
- 다른 매장 메뉴 ID는 `404`로 응답한다(존재 여부를 숨김).

```http
POST /v1/stores/0193f0c2-.../menu-items
Idempotency-Key: 5f1c...
Content-Type: application/json

{ "name": "김치찌개", "price": { "amount": 9000, "currency": "KRW" } }
```

```json
{
  "id": "0193f0c3-4567-7890-8234-56789abcdef0",
  "menu_group_id": null,
  "option_group_ids": [],
  "name": "김치찌개",
  "price": { "amount": 9000, "currency": "KRW" },
  "sale_status": "on_sale",
  "sort_order": 1,
  "version": 1,
  "created_at": "2026-12-16T04:05:00Z",
  "updated_at": "2026-12-16T04:05:00Z"
}
```

### 주문 모듈에 주는 공개 서비스 (모듈 간 계약, HTTP 아님)

`get_orderable_items(store_ctx, menu_item_ids) -> {id: (name, price, sale_status, option_groups)}`. `option_groups`는 그 메뉴에 붙은 OptionGroup(옵션 이름·추가 금액·판매 상태 포함)이다. 주문 모듈은 catalog 테이블을 직접 읽지 않고 이 서비스만 부른다([도메인](../architecture/domains.md)). 주문 생성과 같은 트랜잭션 안에서 부른다.

## 2-1. 메뉴 그룹·옵션 (추가 초안)

2026-12-16 추가. 참고 매장(피자뉴스)의 배달의민족 메뉴 구조를 읽어 만든 초안이다. 배민도 같은 모양(옵션 그룹을 매장 단위로 만들고 여러 메뉴에 연결, 그룹마다 최소·최대 선택 수)이라 외부 플랫폼 Adapter 변환이 단순해진다. 플랫폼 구조를 그대로 복제하지 않고, 플랫폼 ID는 integrations 모듈이 매핑한다(ADR-005). 개발용 예시 데이터는 [`fixtures/seed/pizzanews-menu.json`](../../fixtures/seed/README.md).

### MenuGroup

| 필드                                  | 타입           | 규칙                            |
| ------------------------------------- | -------------- | ------------------------------- |
| `id`                                  | UUID           | 서버 생성                       |
| `name`                                | 문자열         | 1~40자                          |
| `description`                         | 문자열 \| null | 0~200자                         |
| `sort_order`                          | 정수           | 화면 표시 순서. 생략하면 마지막 |
| `version`, `created_at`, `updated_at` |                | MenuItem과 같음                 |

메뉴 하나는 그룹 하나에만 속한다. ⚠️ 한 메뉴를 여러 그룹에 보이게 할지는 필요해지면 검토한다.

### OptionGroup

| 필드                                  | 타입        | 규칙                                                                                                                                      |
| ------------------------------------- | ----------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                                  | UUID        | 서버 생성                                                                                                                                 |
| `name`                                | 문자열      | 1~40자. 예: "도우 선택", "토핑 추가"                                                                                                      |
| `min_select`                          | 정수        | 0 이상. 1 이상이면 필수 그룹                                                                                                              |
| `max_select`                          | 정수        | 1 이상, `min_select` 이상, 옵션들의 `max_quantity` 합 이하. 고른 옵션 수량의 합으로 센다                                                  |
| `price_rule`                          | 문자열      | 이 그룹이 더하는 금액 계산법. `sum`(기본): 고른 옵션의 `price_delta × 수량` 합. `max`: 고른 옵션 중 가장 큰 `price_delta` 하나(수량 무관) |
| `options`                             | Option 배열 | 1개 이상, `sort_order` 순                                                                                                                 |
| `sort_order`                          | 정수        | 매장 옵션 그룹 목록 순서                                                                                                                  |
| `version`, `created_at`, `updated_at` |             | MenuItem과 같음                                                                                                                           |

예: 하나 꼭 고르기 `1-1`, 안 골라도 되고 하나까지 `0-1`, 여러 개 추가 `0-17`, 정확히 두 개(반반 피자) `2-2`.

`price_rule: max`는 반반 피자용이다(2026-12-16 오현석: 피자뉴스 반반은 두 맛 중 비싼 쪽 기준). 예: 반반(R) 20,900원에 포테이토베이컨(+1,000)·불고기(+0)를 고르면 21,900원. 배달의민족 옵션은 항상 합으로 계산하므로 외부 플랫폼과 금액이 다를 수 있고, 변환은 Adapter가 맡는다.

### Option

| 필드           | 타입   | 규칙                                                                                              |
| -------------- | ------ | ------------------------------------------------------------------------------------------------- |
| `id`           | UUID   | 서버 생성                                                                                         |
| `name`         | 문자열 | 1~40자                                                                                            |
| `price_delta`  | Money  | 메뉴 가격에 더하는 금액. 0 이상 정수 원                                                           |
| `sale_status`  | 문자열 | `on_sale` \| `sold_out`                                                                           |
| `max_quantity` | 정수   | 한 주문 항목에서 이 옵션을 고를 수 있는 최대 개수. 1~10, 기본 1. 예: "치즈 추가" 2면 치즈 ×2 가능 |
| `sort_order`   | 정수   | 그룹 안 순서                                                                                      |

옵션은 옵션 그룹 안에서만 만든다. 같은 옵션을 여러 개 고르는 일은 실제로 있다(2026-12-16 오현석: 피자뉴스 토핑 중복 주문)라서 `max_quantity`로 허용한다. 배달의민족 옵션에는 수량이 없다. ⚠️ 상한 10은 임시값이다. ⚠️ 옵션 안의 하위 옵션, 단독 메뉴와 같은 상품인 옵션(예: 스파게티 메뉴와 "스파게티 추가" 옵션)을 한 상품으로 묶을지는 재고([D03](../decisions/open-questions.md))와 함께 검토한다. 지금은 따로 둔다.

### API

| 메서드·경로                                    | 설명                      | 성공                    | 주요 오류                                                    |
| ---------------------------------------------- | ------------------------- | ----------------------- | ------------------------------------------------------------ |
| `POST /v1/stores/{store_id}/menu-groups`       | 메뉴 그룹 등록            | `201` MenuGroup         | `422 VALIDATION_FAILED`, 멱등성 오류                         |
| `GET /v1/stores/{store_id}/menu-groups`        | 메뉴 그룹 목록            | `200` Page[MenuGroup]   |                                                              |
| `POST /v1/stores/{store_id}/option-groups`     | 옵션 그룹 등록(옵션 포함) | `201` OptionGroup       | `422 VALIDATION_FAILED`(min·max 규칙 위반 포함), 멱등성 오류 |
| `GET /v1/stores/{store_id}/option-groups`      | 옵션 그룹 목록            | `200` Page[OptionGroup] |                                                              |
| `GET /v1/stores/{store_id}/option-groups/{id}` | 옵션 그룹 단건            | `200` OptionGroup       | `404 OPTION_GROUP_NOT_FOUND`                                 |

- 메뉴 그룹 등록은 `name`과 선택 필드 `description`을 받고 맨 뒤에 추가한다.
- 옵션 그룹 등록 본문: `name`, `min_select`, `max_select`, `price_rule?`(기본 `sum`), `options: [{ name, price_delta, sale_status?, max_quantity? }]`, `sort_order?`. 옵션 순서는 배열 순서.
- 메뉴와 옵션 그룹 연결은 메뉴 등록 때 `option_group_ids`로 정한다. 연결 변경·옵션 품절 처리는 메뉴 수정 API와 함께 다음 버전에서 다룬다.
- 다른 매장의 그룹 ID는 없는 것으로 다룬다(목록에 섞이지 않고 단건은 404).

### 주문에서 옵션 고르기

주문 요청 항목에 `options: [{ "option_id": "...", "quantity": 1 }]`(선택, 기본 빈 배열, `quantity` 기본 1)를 더한다. 같은 메뉴 줄에서 `option_id`가 중복되거나 수량이 1~10 범위 밖이면 요청 검증에서 `422 VALIDATION_FAILED`로 거절한다. 같은 옵션 여러 개는 `quantity`로 보낸다. 형식을 통과한 요청은 서버가 한 트랜잭션 안에서 아래와 같이 검사한다.

| 검사                                                                               | 실패 응답                      |
| ---------------------------------------------------------------------------------- | ------------------------------ |
| 옵션이 그 메뉴에 연결된 옵션 그룹의 옵션인가                                       | `422 OPTION_SELECTION_INVALID` |
| 그룹마다 고른 수량의 합이 `min_select`~`max_select` 안인가(안 고른 필수 그룹 포함) | `422 OPTION_SELECTION_INVALID` |
| 옵션마다 `quantity`가 1~`max_quantity` 안인가                                      | `422 OPTION_SELECTION_INVALID` |
| 고른 옵션이 품절이 아닌가                                                          | `409 OPTION_SOLD_OUT`          |

`errors`에는 문제 항목의 `menu_item_id`와 `option_group_id`(있으면 `option_id`)를 담는다. 하나라도 실패하면 주문 전체를 저장하지 않는다.

OrderItem에 스냅샷을 더한다.

| 필드               | 타입  | 규칙                                                                                                                                                                                                                                       |
| ------------------ | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `selected_options` | 배열  | `[{ option_group_id, option_group_name, price_rule, option_id, name, price_delta, quantity }]`. 주문 시점 값, 옵션 그룹 순서·그룹 안 순서로 정렬. 외부 주문은 `option_group_id`·`option_id`가 `null`일 수 있고 `price_rule`은 `sum`(3-1절) |
| `unit_price`       | Money | 메뉴 가격 + 그룹별 옵션 금액의 합. 그룹 금액은 `price_rule`대로(`sum`: `price_delta × quantity` 합, `max`: 가장 큰 `price_delta`). 서버 계산                                                                                               |
| `line_total`       | Money | `unit_price × quantity`. 서버 계산                                                                                                                                                                                                         |

옵션이 다르면 같은 메뉴라도 다른 줄이다(3절 여러 줄 결정과 같음). 옵션 금액 계산은 TDD 필수 영역이다.

## 3. 주문 (orders)

[주문 Python 모델](../../packages/contracts/src/kino_contracts/orders.py)과 [POS 대조 결과](../../packages/contracts/orders.md)를 참고한다. 아래 예시는 3-2·3-3절의 연습 화면용 확장 필드를 포함한다. 해당 제안의 운영 정책은 아직 미정이다.

### Order

| 필드            | 타입           | 규칙                                                                                                                                                                                                 |
| --------------- | -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`            | UUID           | 서버 생성                                                                                                                                                                                            |
| `status`        | 문자열         | ⚠️ 이번 범위는 `accepted`(접수됨) 하나. 완료·취소 등 나머지 상태와 전이는 [D02](../decisions/open-questions.md) 결정 후 추가                                                                         |
| `channel`       | 문자열         | 주문이 들어온 곳. `pos`(POS 화면 입력, 전화 주문 포함) \| `baemin` \| `coupang_eats` \| `yogiyo` \| `ddangyo`. 이 API로 만드는 주문은 항상 `pos`. 배달 플랫폼 값은 3-1절의 외부 주문 저장에서만 쓴다 |
| `items`         | OrderItem 배열 | 1개 이상                                                                                                                                                                                             |
| `total`         | Money          | 항목 `line_total`의 합에 3-3절의 비용과 할인을 적용한 서버 계산값                                                                                                                                    |
| `memo`          | 문자열 \| null | 0~200자. 비신뢰 데이터로 다루고 실행 지시로 해석하지 않는다([보안](../architecture/security-reliability.md))                                                                                         |
| `ordered_at`    | 시각           | 서버가 주문을 저장한 시각                                                                                                                                                                            |
| `business_date` | 날짜           | 이 주문이 속한 영업일(한국 시간, 매장 마감 시각 기준). 서버 계산                                                                                                                                     |
| `created_by`    | 객체           | `{ "actor_type": "user", "actor_id": "..." }`                                                                                                                                                        |
| `version`       | 정수           | 서버 관리                                                                                                                                                                                            |

### OrderItem (주문 당시 스냅샷)

| 필드           | 타입         | 규칙                                                                                                                                       |
| -------------- | ------------ | ------------------------------------------------------------------------------------------------------------------------------------------ |
| `id`           | UUID         | 서버 생성                                                                                                                                  |
| `menu_item_id` | UUID \| null | 원래 메뉴. 메뉴가 나중에 바뀌어도 아래 스냅샷은 그대로 둔다. `pos` 주문은 항상 있다. 외부 주문은 우리 메뉴와 연결하지 못하면 `null`(3-1절) |
| `name`         | 문자열       | 주문 시점 메뉴 이름                                                                                                                        |
| `unit_price`   | Money        | 주문 시점 가격                                                                                                                             |
| `quantity`     | 정수         | 1~99 (2026-12-16 결정, 단체 주문 필요 시 늘림)                                                                                             |
| `line_total`   | Money        | `unit_price × quantity`. 서버 계산                                                                                                         |

### API

| 메서드·경로                             | 설명      | 성공               | 주요 오류                                                                                 |
| --------------------------------------- | --------- | ------------------ | ----------------------------------------------------------------------------------------- |
| `POST /v1/stores/{store_id}/orders`     | 주문 생성 | `201` OrderCreated | `422 VALIDATION_FAILED`, `422 MENU_ITEM_NOT_FOUND`, `409 MENU_ITEM_SOLD_OUT`, 멱등성 오류 |
| `GET /v1/stores/{store_id}/orders`      | 주문 목록 | `200` OrderPage    | `422 VALIDATION_FAILED`                                                                   |
| `GET /v1/stores/{store_id}/orders/{id}` | 주문 상세 | `200` Order        | `404 ORDER_NOT_FOUND`                                                                     |

주문 생성 규칙:

- 기본 요청은 `items: [{ menu_item_id, quantity, options? }]`와 선택 입력 `memo`다. 연습 화면의 추가 필드는 3-3절에 정리했다. 가격·이름·합계·시각·상태를 보내면 `422 VALIDATION_FAILED`로 거부한다(서버만 정한다).
- 같은 `menu_item_id`가 여러 줄이면 그대로 여러 줄로 저장한다(2026-12-16 결정). 옵션이 생기면 같은 메뉴라도 다른 줄이 되기 때문이다. 화면은 옵션까지 같은 줄을 합쳐 보여 줄 수 있다.
- 항목 중 하나라도 없거나 다른 매장 메뉴면 `422 MENU_ITEM_NOT_FOUND`, 품절이면 `409 MENU_ITEM_SOLD_OUT`. 둘 다 `errors`에 문제 항목의 `menu_item_id`를 담고 주문 전체를 저장하지 않는다.
- 한 트랜잭션: 메뉴 확인 → 주문·항목 저장 → 멱등 키 결과 → 감사 기록 → Outbox(`orders.order.placed`). 커밋 전에는 외부 호출·화면 전송을 하지 않는다([런타임](../architecture/runtime.md)).
- 재고 처리와 주방 티켓은 이번 범위 밖([D03](../decisions/open-questions.md), [D13](../decisions/open-questions.md)).

주문 목록:

- `?business_date=2026-12-16`: 그 **영업일**의 주문(2026-12-16 결정). 생략하면 지금 진행 중인 영업일. 영업일은 매장 설정 "영업일 마감 시각"(`business_day_cutoff`, 한국 시간 `HH:MM`)으로 나눈다. 예: 마감 05:00이면 12월 17일 01:30 주문은 12월 16일 영업일이다. 기본값은 [ADR-008](../decisions/ADR-008-access-and-store-isolation.md#영업일-마감)에 따라 05:00이다. 설정 변경 API는 미정이다.
- `?status=accepted`(선택), 커서 페이지, `ordered_at` 내림차순(최근 주문 먼저).
- 목록 항목은 화면용 요약: `id`, `status`, `channel`, `total`, `item_count`, `ordered_at`, `business_date`. 연습 화면의 주문 번호·메뉴 요약·연락처 등은 3-2·3-3절을 따른다. 상세는 단건으로 조회한다.
- 주문 생성 때 서버가 `business_date`를 계산해 저장한다. 나중에 마감 시각을 바꿔도 지난 주문의 영업일은 바뀌지 않는다.
- 매장 안에서 부르는 영업일별 주문 번호, 배달·포장·홀 구분, 할인·배달팁, 결제 방식·수금(미수), 가게·라이더 요청사항, 손님 연락처는 [테이블 설계 6절](../architecture/menu-orders-schema-draft.md)(2026-12-16, 참고 매장 콜신저 화면 비교)에 칸을 잡았다. 요청·응답 필드는 주문 구현 PR에서 이 문서에 더한다.

```http
POST /v1/stores/0193f0c2-4567-7890-8234-56789abcdef0/orders
Idempotency-Key: 9b2e...
Content-Type: application/json

{ "items": [{ "menu_item_id": "0193f0c3-4567-7890-8234-56789abcdef0", "quantity": 2 }], "memo": "덜 맵게" }
```

```json
{
  "id": "0193f0d1-4567-7890-8234-56789abcdef0",
  "order_no": 12,
  "status": "accepted",
  "channel": "pos",
  "total": { "amount": 18000, "currency": "KRW" },
  "ordered_at": "2026-12-16T04:12:30Z",
  "business_date": "2026-12-16",
  "version": 1
}
```

- 성공 응답은 `OrderCreated`(위 예시)만 준다: 주문 ID·영업일별 주문 번호(`order_no`)·상태·채널·합계·생성 시각·영업일·버전. 이 응답이 멱등 키 기록에 그대로 저장되므로 손님 이름·전화번호·주소(`contact`), 요청사항·메모처럼 개인정보가 섞일 수 있는 글은 넣지 않는다(2026-12-17 결정).
- 항목·연락처·요청사항까지 담은 주문 전체(`Order`)는 `GET /v1/stores/{store_id}/orders/{id}`로 받는다. 주문 상세 예시는 아래와 같다.

```json
{
  "id": "0193f0d1-4567-7890-8234-56789abcdef0",
  "status": "accepted",
  "channel": "pos",
  "order_no": 12,
  "fulfillment_type": "takeout",
  "table_label": null,
  "customer_id": null,
  "contact": null,
  "store_request": null,
  "rider_request": null,
  "utensils_needed": false,
  "payment_status": "unpaid",
  "payment_method": null,
  "paid_at": null,
  "items_total": { "amount": 18000, "currency": "KRW" },
  "adjustments": [],
  "items": [
    {
      "id": "0193f0d2-4567-7890-8234-56789abcdef0",
      "menu_item_id": "0193f0c3-4567-7890-8234-56789abcdef0",
      "name": "김치찌개",
      "selected_options": [],
      "unit_price": { "amount": 9000, "currency": "KRW" },
      "quantity": 2,
      "line_total": { "amount": 18000, "currency": "KRW" }
    }
  ],
  "total": { "amount": 18000, "currency": "KRW" },
  "memo": "덜 맵게",
  "ordered_at": "2026-12-16T04:12:30Z",
  "business_date": "2026-12-16",
  "created_by": { "actor_type": "user", "actor_id": "0193f0a0-4567-7890-8234-56789abcdef0" },
  "version": 1
}
```

```json
{
  "type": "/problems/menu-item-sold-out",
  "title": "품절된 메뉴가 있어요",
  "status": 409,
  "code": "MENU_ITEM_SOLD_OUT",
  "detail": "김치찌개는 지금 품절이에요.",
  "errors": [{ "menu_item_id": "0193f0c3-..." }],
  "correlation_id": "0193f0d2-..."
}
```

## 3-1. 외부(배달 플랫폼) 주문 저장 방향

2026-12-16 오현석 결정: 배달 플랫폼 주문은 **받은 이름·옵션·가격 그대로 저장**하고, 우리 메뉴·옵션과의 연결은 선택으로 둔다. 플랫폼 주문을 POS 메뉴와 바로 맞추지 않아도 주문 저장·조회·주방 표시는 된다. 대부분의 POS도 배달 주문을 이렇게 받는다.

- 저장 경로는 위 `POST .../orders`가 아니다. integrations 모듈의 외부 주문 Adapter(MVP는 Mock, [제품 기획](../product.md))가 플랫폼 주문을 내부 형식으로 바꿔 orders 모듈의 별도 공개 서비스로 넘긴다. 그 서비스와 Adapter 계약은 외부 주문 기능 PR에서 정한다.
- `channel`에 플랫폼 값(`baemin`, `coupang_eats`, `yogiyo`, `ddangyo`)을 적는다. ⚠️ 플랫폼 후보와 연동 가능 여부는 검증 전이다. 플랫폼 주문 번호 등 외부 ID는 integrations 모듈이 매핑한다(ADR-005).
- 항목 이름·단가·옵션 이름·옵션 금액은 플랫폼이 준 값을 그대로 스냅샷으로 저장한다. `line_total = unit_price × quantity`, `total = line_total 합`은 외부 주문도 같다. ⚠️ 플랫폼 할인·배달료·플랫폼 수수료를 어디에 둘지는 외부 주문 기능 때 정한다.
- 우리 메뉴와 연결: 연결 규칙이 정해지기 전에는 외부 주문의 `menu_item_id`·`option_id`를 `null`로 저장한다. 같은 매장 안 메뉴 이름 중복이 허용되므로 이름 일치는 연결 후보 제안일 뿐 자동 연결 근거가 아니다(예: 후보 제안 후 사장님 확인). ⚠️ 연결 방법과 시점은 재고([D03](../decisions/open-questions.md))·통계 기능 때 정한다.
- 플랫폼 옵션은 금액이 항상 합이므로 외부 주문의 `price_rule`은 `sum`으로 적는다.

## 3-2. 주문 미리 계산·목록 영업일 (제안, 2026-12-17)

POS 화면 MVP(`apps/web`)에서 나온 제안이다. 연습용 Mock과 주문 Python 모델에서 대조 중인 제안이다.

**왜**: 금액 계산은 서버만 한다(ADR-005). 그런데 POS는 주문을 접수하기 전에 담는 중인 장바구니의 줄 금액·합계와 "옵션을 덜 골랐어요" 같은 안내를 보여 줘야 한다. 화면이 가격 규칙(`sum`·`max`, 수량)을 따로 계산하면 서버·MCP와 규칙이 두 벌이 된다.

| 메서드·경로                               | 설명                          | 성공             | 주요 오류                       |
| ----------------------------------------- | ----------------------------- | ---------------- | ------------------------------- |
| `POST /v1/stores/{store_id}/orders/quote` | 주문 미리 계산(저장하지 않음) | `200` OrderQuote | 주문 생성과 같은 검사·오류 코드 |

- 요청 본문은 주문 생성과 같은 `items`(옵션 포함)이다. `memo`는 받되 계산에 쓰지 않는다. 모르는 필드는 `422 VALIDATION_FAILED`.
- 응답 `OrderQuote`: `{ "items": [{ menu_item_id, name, selected_options, unit_price, quantity, line_total }], "total" }`. 항목 순서는 요청 순서. 값은 주문 생성이 만들 스냅샷과 같다.
- 저장하지 않으므로 `Idempotency-Key`·감사 기록·Outbox가 없다. 같은 Application Service의 계산 함수를 주문 생성과 함께 쓴다(REST·MCP 공통).
- 미리 계산한 금액은 약속이 아니다. 그 사이 가격·품절이 바뀌면 주문 생성 결과가 정본이다.

**주문 목록 응답의 `business_date`**: `GET .../orders`가 `?business_date`를 생략하면 서버가 "지금 진행 중인 영업일"을 고른다. 화면이 그 날짜를 제목("12월 17일 영업일 주문")에 쓰도록 목록 응답에 `business_date`(실제로 조회한 영업일)를 더한다. 화면이 마감 시각으로 영업일을 직접 계산하지 않게 하기 위해서다.

**주문 목록 항목의 `item_lines`, 목록 응답의 `summary`** (2026-12-17 추가 제안): 실제 POS 현황 화면(콜신저·토스포스)은 목록 한 줄에 메뉴와 옵션을 바로 보여 주고, 하루 건수·합계를 맨 위에 둔다. 목록 항목마다 상세를 다시 부르거나 화면이 여러 주문 금액을 더하지 않게 다음을 더한다.

- 연습 모드의 주문 목록과 손님 최근 주문에는 메모·가게 요청·배달 요청의 원문을 보내지 않는다. 기존 Mock의 `OrderSummary.memo`를 필수 불리언 `has_note`로 교체한다(제안). 하나라도 있으면 참이다. 주문 장부는 이 값만 표시하고 손님 최근 주문 화면은 메모를 사용하지 않는다. 원문은 주문 상세에서 확인한다.
- 목록 항목(`OrderSummary`)에 `item_lines`: `[{ "name": "반반피자(내맘대로) L", "quantity": 1, "option_names": ["불고기", "포테이토"] }]`. 표시용 이름·수량만 담고 금액은 없다. 옵션 수량이 2 이상이면 이름 뒤에 `×N`을 붙인 문자열로 준다.
- 목록 응답에 `summary`: `{ "order_count": 12, "total": {...}, "by_channel": [{ "channel": "baemin", "order_count": 7, "total": {...} }], "by_hour": [{ "hour": 18, "order_count": 3, "total": {...} }] }`. 커서와 관계없이 그 영업일 전체 값이다. `hour`는 한국 시각 0~23이고 영업일 순서(마감 시각부터)로 준다. 주문이 없는 채널·시간은 빠진다. 화면의 "오늘 매출" 창과 현황 요약 줄이 쓴다. 상태가 늘어나면(D02) 취소 주문을 넣을지 그때 정한다.

## 3-3. 주문 방식·손님·요청사항·결제 (제안, 2026-12-17)

POS 화면에서 나온 제안이다. 연습용 Mock과 주문 Python 모델에서 대조 중인 제안이다. 칸은 [테이블 설계 6절](../architecture/menu-orders-schema-draft.md)(콜신저 비교)에 이미 있는 것을 API로 옮긴 것이고, 손님(단골) 자원만 새로 더한다.

**왜**: 전화·포장·홀 주문은 메뉴만으로 받을 수 없다. 배달이면 손님 번호·주소가, 홀이면 테이블이 필요하고, 결제 방식과 받았는지(미수)를 기록해야 하루 정산이 맞는다. 전화가 오면 번호로 기존 손님과 최근 주문을 바로 찾는 것이 콜신저의 핵심 기능이다.

**주문 생성·미리 계산 요청에 더하는 필드** (모두 선택, 모르는 필드는 여전히 `422`)

생략과 `null`은 다르다. 예를 들어 `fulfillment_type`을 생략하면 포장이지만 `null`은 거절한다. 포장·홀 주문에는 빈 문자열이라도 `rider_request`를 보내지 않는다. `table_label`은 양 끝 공백을 제거한 후 글자 수를 센다. 할인·추가 금액은 같은 종류와 이름이 반복되어도 각 항목을 따로 계산하고 표시한다. [공통 입력 사례](../../fixtures/order-input-cases.json)로 요청 모델과 연습 POS를 함께 검사한다.

| 필드               | 형식                                                                                                             | 기본값                                           |
| ------------------ | ---------------------------------------------------------------------------------------------------------------- | ------------------------------------------------ |
| `fulfillment_type` | `delivery` · `takeout` · `dine_in`                                                                               | `takeout`                                        |
| `table_label`      | 1~10자. `dine_in`일 때만                                                                                         | 없음                                             |
| `customer_id`      | 등록된 손님 id                                                                                                   | 없음                                             |
| `contact`          | `{ customer_name?, phone?, address?, address_detail? }` 주문 당시 연락처(`order_contacts`)                       | `delivery`면 명부 보완 후 `phone`·`address` 필수 |
| `store_request`    | 0~500자, 가게 요청                                                                                               | 없음                                             |
| `rider_request`    | 0~500자, 배달 요청. `delivery`일 때만                                                                            | 없음                                             |
| `utensils_needed`  | boolean, 수저·포크                                                                                               | `false`                                          |
| `adjustments`      | `[{ kind, name, amount }]`, `kind`는 `discount`·`delivery_fee`·`packaging_fee`·`other_fee`, `amount` 0 이상 정수 | `[]`                                             |
| `payment_method`   | ⚠️ 임시 `card`·`cash`·`transfer`·`platform_prepaid`·`other`                                                      | 없음                                             |
| `payment_status`   | `paid` · `unpaid`                                                                                                | `unpaid`                                         |

- 합계: `total = items_total + 더하는 조정 − 할인`. 서버만 계산한다. 합계가 0 미만이면 `422 ADJUSTMENT_INVALID`. 미리 계산(`/orders/quote`) 응답에도 `items_total`·`adjustments`·`total`이 같은 규칙으로 온다.
- [ADR-014](../decisions/ADR-014-order-edits-and-contacts.md)에 따라 번호로 기존 고객을 검색해 선택하면 해당 매장의 `customer_id`로 연결한다. 이번 주문에서 지정한 연락처를 우선하고 생략한 값은 명부에서 채운다. 기본 주소가 바뀌면 생략한 상세 주소는 비운다. 배달은 최종 전화번호·주소가 모두 필요하다. 주문 연락처는 사본으로 저장하고 명부에 덮어쓰지 않는다.
- `customer_id` 없이 보낸 연락처는 이번 주문에만 기록한다. 새 고객 등록을 선택하면 별도 `POST /customers`를 호출하고, 받은 ID로 주문을 생성한다. 등록 뒤 주문을 취소해도 이미 등록한 고객은 남는다.
- 주문 상세 `Order`에 `order_no`(영업일별 1부터), 위 필드, `items_total`, `paid_at`, `contact`가 더해진다. 주문 생성 응답 `OrderCreated`에는 이 필드들을 더하지 않는다(3절). 목록 `OrderSummary`에는 `order_no`·`fulfillment_type`·`table_label`·`payment_method`·`payment_status`·`customer_id`와 가린 연락처 `contact_masked`(`{ customer_name: "김**", phone_last4: "1234", address_short: "봉명동" }`)만 준다.
- 목록 필터 `?fulfillment_type=`, `?payment_status=unpaid`, `?customer_id=`. `summary`에 `unpaid: { order_count, total }`과 `by_fulfillment`을 더한다. 필터와 관계없이 영업일 전체 값이다.

| 메서드·경로                                      | 설명                                                       | 성공                  |
| ------------------------------------------------ | ---------------------------------------------------------- | --------------------- |
| `POST /v1/stores/{store_id}/orders/{id}/payment` | 결제 방식·수금 기록(미수 → 받음)                           | `200` PaymentRecorded |
| `GET /v1/stores/{store_id}/customers?q=`         | 손님 찾기. 숫자 4자 이상이면 번호 끝자리·포함, 아니면 이름 | `200` Page<Customer>  |
| `GET /v1/stores/{store_id}/customers/{id}`       | 손님 상세 + `recent_orders`(최근 5건 OrderSummary)         | `200` CustomerDetail  |
| `POST /v1/stores/{store_id}/customers`           | 손님 등록(`Idempotency-Key` 필요)                          | `201` CustomerCreated |
| `PATCH /v1/stores/{store_id}/customers/{id}`     | 이름·주소·메모 고치기(`If-Match: version`)                 | `200` CustomerUpdated |

쓰기 성공 본문과 재생 본문은 다음 필드만 허용한다. 이전에 `Customer`나 `Order` 전체를 받던 POS는 등록·수정 뒤 ID로 손님 상세를 조회하고, 결제 기록 뒤에는 기존 상세에 수금 결과만 반영한다. 조회 실패 시 이미 완료된 쓰기를 다시 보내지 않는다.

| 결과              | 허용 필드                                                           |
| ----------------- | ------------------------------------------------------------------- |
| `CustomerCreated` | `id`, `version`, `created_at`                                       |
| `CustomerUpdated` | `id`, `version`, `updated_at`                                       |
| `PaymentRecorded` | 주문 `id`, `payment_method`, `payment_status`, `paid_at`, `version` |

- 등록과 수금 POST에는 각각 `Idempotency-Key`가 필요하다. 수금 입력 비교에는 대상 주문 ID도 포함한다. 손님 수정은 기존 `If-Match` 버전 검사를 유지한다.
- [연습용 수금 Mock](../audit-payment.md)은 수금·미수 복귀 시 표시된 개정(`If-Match`)과 원 단위 합계(`X-Kino-Expected-Total`)를 요구한다. 두 값도 키의 입력에 포함한다. 조건 누락·불일치는 412, 같은 상태를 새로 쓰면 409, 같은 키에 다른 입력은 422다. 이 조건은 연습 전용이며 Core·데모에 수금 경로를 추가하지 않는다.
- `Customer`: `{ id, phone, name, address, address_detail, memo, order_count, total_spent, last_ordered_at, version, created_at, updated_at }`. 번호는 매장 안에서 하나(`UNIQUE (store_id, phone)`), 숫자만 저장한다. `order_count`·`total_spent`는 서버가 주문에서 센다.
- 손님은 주문 모듈 안의 새 표 `customers` 후보다. 주문의 `order_contacts`는 주문 당시 사본이라 손님 정보를 고쳐도 지난 주문은 그대로다.
- ⚠️ 보존 기간·가리기·누가 전체 번호를 보는지는 [D09](../decisions/open-questions.md). 정해지기 전에는 개발·Mock에 가짜 번호만 쓴다. 전화 수신(CID) 연동 방식은 정하지 않았고, 화면은 번호를 받으면 `GET customers?q=`로 찾는다.
- 결제 기록은 기록만 한다. 카드 결제 연동은 MVP 밖이다.

## 3-4. 메뉴 고치기·품절, 손님 요약 (제안, 2026-12-17)

POS 메뉴 관리·손님 관리 화면에서 나온 제안이다. 리뷰 전이며 Mock만 이 모양으로 구현했다. 2-1절에서 "다음 버전"으로 미뤄 둔 메뉴 수정·옵션 품절을 앞당긴다.

| 메서드·경로                                                     | 설명                                                 | 성공              | 주요 오류                                       |
| --------------------------------------------------------------- | ---------------------------------------------------- | ----------------- | ----------------------------------------------- |
| `PATCH /v1/stores/{store_id}/menu-items/{id}`                   | 이름·가격·판매 상태·그룹 고치기(`If-Match: version`) | `200` MenuItem    | `412 VERSION_CONFLICT`, `422 VALIDATION_FAILED` |
| `PATCH /v1/stores/{store_id}/option-groups/{gid}/options/{oid}` | 옵션 판매 상태(품절) 바꾸기                          | `200` OptionGroup | `404 OPTION_NOT_FOUND`                          |
| `POST /v1/stores/{store_id}/menu-groups`                        | 메뉴 분류 만들기(2-1절과 동일)                       | `201` MenuGroup   | `422 VALIDATION_FAILED`                         |
| `PATCH /v1/stores/{store_id}/menu-groups/{id}`                  | 분류 이름·순서(`sort_order`) 바꾸기(`If-Match`)      | `200` MenuGroup   | `412 VERSION_CONFLICT`, `422`                   |
| `DELETE /v1/stores/{store_id}/menu-groups/{id}`                 | 빈 분류 지우기(`If-Match`)                           | `204`             | `409 MENU_GROUP_NOT_EMPTY`                      |

- 메뉴 PATCH 본문: `name?`(1~40자), `price?`(등록과 같은 Money), `sale_status?`, `menu_group_id?`. 분류 ID를 생략하면 유지하고 `null`을 보내면 해제한다. 메뉴·분류 PATCH에서 빈 객체나 모르는 필드는 `422`로 거부하는 안이다. 성공하면 `version`이 1 오른다. 지난 주문 스냅샷은 바뀌지 않는다(3절).
- 분류 이름은 1~40자, 같은 매장 안에서 겹치지 않는다. 메뉴가 남은 분류는 지울 수 없다(메뉴를 먼저 옮기거나 지운다). 숨기기(화면에서만 감추기)는 이번에 두지 않는다 ⚠️.
- 옵션 PATCH는 `sale_status` 하나만 받는다(`sold_out` 또는 `on_sale`). 옵션 이름·가격 고치기는 이번에 두지 않는다. ⚠️ POS는 옵션 품절 변경에 `If-Match`를 보내지 않는다. 동시에 변경할 때의 충돌 처리 방식은 미정이다.
- 품절 바꾸기는 감사 기록 대상이다(누가 언제). 메뉴 등록(`POST menu-items`)은 2절 그대로 쓴다.
- 손님 상세(3-3절 `CustomerDetail`)에 서버가 세는 `unpaid_total`(미수 주문 합계)과 `top_items`(`[{ name, quantity }]`, 많이 시킨 메뉴 5개, 사이즈 표기 그대로)를 더한다. 목록 `Customer`에도 `unpaid_total`을 준다.

## 4. 이벤트 (Outbox에 기록만, 전달은 다음 단계)

봉투는 [런타임](../architecture/runtime.md) 후보를 따른다: `event_id`, `type`, `schema_version`, `store_id`, `aggregate_id`, `aggregate_version`, `occurred_at`, `correlation_id`, `causation_id`, `payload`.

| type                        | 언제           | payload                                        |
| --------------------------- | -------------- | ---------------------------------------------- |
| `catalog.menu_item.created` | 메뉴 등록 커밋 | 아래 허용 필드만                               |
| `orders.order.placed`       | 주문 생성 커밋 | 아래 허용 필드만. 주방 단계의 첫 소비자가 쓴다 |

**Outbox payload는 이벤트별 허용 필드만 담는다** (2026-12-17 결정). 업무 객체 전체를 넣지 않는다. 개인정보가 주문 표·멱등 키 기록·Outbox·감사 기록에 겹쳐 쌓이지 않게 하려는 것이다.

| type                        | 허용 필드                                                                                                                                                         | 넣지 않는 것                                                                        |
| --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `catalog.menu_item.created` | `menu_item_id`(MenuItem의 id), `name`, `price.amount`, `price.currency`, `sale_status`                                                                            | 설명·자유 글, 그룹·옵션 정보, 그 밖의 미선언 필드. 버전과 발생 시각은 봉투에만 둔다 |
| `orders.order.placed`       | `order_id`, `order_no`, `channel`, `fulfillment_type`, `status`, `total`, `ordered_at`, `business_date`, `items[]`(`menu_item_id`, `name`, `quantity`, 옵션 이름) | 손님 이름·전화번호·주소(`contact`), `customer_id`, 메모·요청사항 글                 |

- 메뉴 이벤트 v1은 메뉴 등록 시 위 필드를 명시적으로 구성한다. 전체 객체를 기대한 소비자는 `menu_item_id`로 메뉴 상세를 조회한다. 현재 실제 소비자는 없다.
- 주문 소비자가 더 필요한 값은 `order_id`로 조회 API를 부른다. 요청사항처럼 자유 글은 개인정보가 섞일 수 있어 payload에 넣지 않는다.
- **개인정보 예외 규칙**: 배달 대행 연동처럼 주소·전화번호가 꼭 필요한 이벤트가 생기면, 그 필드를 위 표의 해당 이벤트 허용 필드에 이유와 함께 적고 리뷰를 받는다. 그 이벤트는 전달이 끝나면 payload의 개인정보를 지우거나 가린다(Outbox 행은 남기되 해당 필드만). 표에 없는 개인정보 필드는 넣지 않는다.

`schema_version`은 1부터. 소비자는 `event_id`로 중복을, `aggregate_version`으로 역순을 거른다. 이번 범위엔 소비자가 없다.

## 5. 오류 코드 목록

| code                             | HTTP    | 뜻                                                                          |
| -------------------------------- | ------- | --------------------------------------------------------------------------- |
| `UNAUTHENTICATED`                | 401     | 토큰 없음·만료                                                              |
| `STORE_NOT_FOUND`                | 404     | 매장이 없거나 소속이 아님                                                   |
| `FORBIDDEN`                      | 403     | 소속은 맞지만 역할 권한 없음 ⚠️ 역할표 미정                                 |
| `VALIDATION_FAILED`              | 422     | 입력 형식·범위 오류. `errors`에 필드별 사유                                 |
| `IDEMPOTENCY_KEY_REQUIRED`       | 400     | 쓰기 요청에 키 없음                                                         |
| `IDEMPOTENCY_KEY_REUSED`         | 422     | 같은 키에 다른 본문                                                         |
| `IDEMPOTENCY_IN_PROGRESS`        | 409     | 같은 키 요청이 아직 처리 중이거나 커밋 여부를 아직 모름                     |
| `IDEMPOTENCY_KEY_EXPIRED`        | 409     | 보존 기간이 지난 키                                                         |
| `IDEMPOTENCY_RESULT_UNAVAILABLE` | 409     | 이미 처리됐지만 저장된 응답을 줄 수 없음                                    |
| `WRITE_UNAVAILABLE`              | 503     | 입력 해시 설정 누락으로 저장을 시작하지 않음. 설정 확인 후 같은 키로 재시도 |
| `WRITE_NOT_COMMITTED`            | 503     | 저장되지 않은 것을 확인함                                                   |
| `CHANGE_UNCONFIRMED`             | 503     | 키 없는 수정·삭제의 저장 여부를 모름(제안)                                  |
| `MENU_ITEM_NOT_FOUND`            | 404/422 | 단건 조회는 404, 주문 항목에 있으면 422                                     |
| `MENU_ITEM_SOLD_OUT`             | 409     | 주문 항목에 품절 메뉴                                                       |
| `MENU_GROUP_NOT_EMPTY`           | 409     | 메뉴가 남은 분류를 지우려 함(3-4절 제안)                                    |
| `ORDER_NOT_FOUND`                | 404     | 주문이 없거나 다른 매장 주문                                                |
| `OPTION_GROUP_NOT_FOUND`         | 404     | 옵션 그룹이 없거나 다른 매장 것                                             |
| `OPTION_SELECTION_INVALID`       | 422     | 주문 항목의 옵션 선택이 규칙에 어긋남                                       |
| `OPTION_SOLD_OUT`                | 409     | 주문 항목에 품절 옵션                                                       |

메뉴 등록에서는 멱등 키 만료·결과 재생 불가·미커밋 오류를 위 상태로 반환한다. 키가 없거나 여러 개이거나 형식이 맞지 않으면 400 IDEMPOTENCY_KEY_REQUIRED다. 키 없는 변경의 처리 결과가 불명확한 경우는 수정 API 연결 전까지 제안으로 남긴다.

- `IDEMPOTENCY_KEY_EXPIRED`, `IDEMPOTENCY_RESULT_UNAVAILABLE`: 이미 처리됐을 수 있다. 새 키로 다시 보내지 말고 목록·상세 조회로 먼저 확인한다.
- `WRITE_NOT_COMMITTED`: 같은 키와 같은 본문으로 다시 보내도 된다.
- `CHANGE_UNCONFIRMED`: 대상을 다시 조회해 `version`을 비교한 뒤 사용자가 다시 저장할지 정한다. 자동으로 다시 보내지 않는다.

## 6. 구현 전에 확인할 것

| 항목                                                            | 지금 처리                                      | 정할 곳                   |
| --------------------------------------------------------------- | ---------------------------------------------- | ------------------------- |
| 메뉴·주문 계약 연결                                             | Python 모델 작성, 공통 생성 경로 연결 예정     | 메뉴·주문 API PR          |
| 인증 공급자, 매장 내 역할(사장·직원)                            | 개발용 토큰, 역할 검사 없음                    | D06, access 모듈 PR       |
| 주문 상태·수정·취소                                             | `accepted` 하나                                | D02                       |
| 메뉴·옵션 수정·숨김, 연결 변경, 옵션 품절 처리                  | 범위 밖                                        | 다음 계약 버전            |
| 옵션 수량 상한, 하위 옵션, 메뉴와 같은 상품인 옵션              | 1~10(임시), 없음, 따로 둠                      | 필요 시 검토, D03         |
| 영업일 마감 시각 기본값·설정 API, 주문 번호                     | ADR-008 기본 05:00, 번호는 테이블 설계 6절     | access 모듈 PR, 다음 버전 |
| 수량 상한, 이름 길이, 메모 길이                                 | 1~99, 1~40자, 0~200자 (결정)                   | 필요 시 늘림              |
| 멱등 키 정리 작업 구현                                          | 달력 기준 3개월, 배치 함수 구현·정기 실행 대기 | 기반 PR 3, `core-worker`  |
| 주문 미리 계산 API, 목록 `business_date`·`item_lines`·`summary` | 제안(3-2절), Mock·주문 모델                    | 이 계약 리뷰              |
| 주문 방식·손님·요청사항·결제·손님 자원                          | 제안(3-3절), Mock·주문 모델 일부               | 이 계약 리뷰, D09         |
| 메뉴·분류 고치기·품절, 손님 미수금·많이 시킨 메뉴               | 제안(3-4절), Mock만 구현                       | 이 계약 리뷰              |
| 에이전트(MCP) 조회 Tool                                         | 같은 조회 서비스를 감싸는 걸 전제              | 🤖 작은 에이전트 단계     |

## 7. 완료 조건이 될 테스트 (구현 PR에서)

- 금액: 단가 × 수량, 합계가 서버 계산값과 같다. 클라이언트가 보낸 가격은 거부된다(TDD 필수 영역).
- 스냅샷: 주문 뒤 메뉴 가격이 바뀌어도 주문 상세의 이름·단가·합계가 그대로다.
- 멱등성: 같은 키 두 번 → 주문 하나, 같은 키 다른 본문 → 422, 응답 유실 뒤 재요청 → 같은 주문. 저장된 응답만으로 재요청 본문(`id`·`order_no`·`total`·`ordered_at`)이 처음과 같다.
- 멱등성 실패: 품절로 실패한 키에 같은 본문을 다시 보내면 다시 처리되고(품절이 풀리면 주문 생성), 다른 본문이면 422. 같은 키 동시 요청 → 하나는 `409 IDEMPOTENCY_IN_PROGRESS`.
- 개인정보: 손님 등록·수정 및 수금 성공 본문은 3-3절 허용 필드와 정확히 일치하고, 메뉴 이벤트는 4절의 허용 필드만 포함한다.
- 개인정보: 주문 생성 응답, 멱등 키에 저장된 응답, `orders.order.placed` payload에 `contact`·메모가 없다.
- 매장 격리: A 매장 토큰으로 B 매장 메뉴·주문 조회·주문 생성 → 404/422, 목록에 섞이지 않는다.
- 원자성: 품절 항목이 하나라도 있으면 주문·감사 기록·Outbox 모두 남지 않는다.
- 옵션: 필수 그룹 미선택·최대 초과·수량 초과·다른 메뉴의 옵션·품절 옵션이면 주문이 저장되지 않고, `unit_price`가 메뉴 가격 + 그룹별 금액(`sum`은 수량 곱의 합, `max`는 가장 비싼 옵션 하나)과 같다. 주문 뒤 옵션 가격이 바뀌어도 스냅샷은 그대로다.
- 영업일 목록: 마감 시각 직전·직후 주문이 올바른 영업일에 들어가고, 마감 시각을 바꿔도 지난 주문의 영업일은 그대로다.

## 부록 · 주문 수정 계약 (D02 일부 결정)

- 매장 주문 상세에서 사용자가 변경 내용을 확인하고 저장하면 `PATCH /v1/stores/{store_id}/orders/{id}`에 `If-Match: version`을 보낸다. 성공은 200과 `{id, version}`만 반환한다. 버전 불일치는 412 `VERSION_CONFLICT`다. 응답 유실 시 상세 조회로 확인하고 자동 재전송하지 않는다.
- 메모·요청만 변경할 때는 `memo`, `store_request`, 배달 전용 `rider_request`, `utensils_needed` 중 변경 필드만 보낸다. 주문 ID, 주문 번호, 접수 시각, 영업일은 유지한다. `version`은 성공 시 1 증가한다.
- 메뉴 수정은 `POST /v1/stores/{store_id}/orders/{id}/quote`에 `If-Match`와 `{items}`를 보내 미리 계산한다. 주문을 저장하지 않는다. 각 기존 줄에 상세의 `items[].id`를 `order_item_id`로 보낸다. 새 줄에는 생략한다. 다른 주문의 항목 ID 또는 중복 참조는 422다. 수정 견적은 요청 줄 순서대로 이름·선택 옵션·줄 합계와 주문 총액을 반환한다.
- 저장할 때는 동일한 전체 `items`와 `expected_total`(정수 원)을 함께 PATCH한다. 구성과 수량을 서버가 대조해 기존 수량에는 주문 당시 가격을, 늘어난 수량과 추가·교체분에는 현재 가격을 적용한다. 기존 할인과 비용은 유지한다. 견적과 합계가 달라지면 409 `QUOTE_CHANGED`, 수금 완료 주문의 합계 변경은 409 `PAID_TOTAL_CHANGED`다.
- 웹 연습에서는 [수금 이력 확인](../audit-payment.md)을 추가한다. 수금 뒤 미수로 돌렸어도 품목의 견적·수정을 보류한다. 합계가 같아도 409 `PAID_ITEMS_LOCKED`로 거절하며, 합계 변경은 기존 409 `PAID_TOTAL_CHANGED`를 유지한다. 메모·요청만 수정할 수 있다. 미결정 D02에 대한 연습용 임시 보류다. 메모만 고칠 때는 `items`를 생략한다. 동일 항목을 포함해도 품목 요청으로 처리한다. 표시 견적과 합계가 다르면 먼저 `QUOTE_CHANGED`를 반환한다.
- 연습 데이터만 바뀐다. 실매장 수정 권한, 외부 채널 동기화, 조리 이후 정책, 환불·차액 수금, 감사·이벤트 처리는 운영 도입 전 별도 결정한다.

### 운영 전 검수 항목

- 기존 항목이 품절·삭제되거나 단가가 바뀌어도 유지하는 수량은 다시 가격을 조회하지 않는다. 추가 수량은 현재 판매 가능 여부를 확인한다. 외부 채널 표시가 있는 예시도 로컬 데이터만 바뀐다.
- 운영 경로는 매장과 역할별 수정 권한·승인 조건을 정한 뒤 연다. 다른 매장의 주문 수정은 404로 거부하고 변경이 없는지 검사한다. 외부 채널의 동기화와 수금 결과 불명 상태의 처리도 검증한다.
- `If-Match`는 동시 수정 방지에만 쓴다. 운영 쓰기는 [ADR-010](../decisions/ADR-010-shared-writes.md)의 멱등 키와 결과 재사용 규칙을 검증한다. 응답 유실 시 주문을 먼저 조회한다. 변경과 감사 기록, 발행할 이벤트의 Outbox 저장이 같은 트랜잭션에서 함께 성공하거나 롤백되는지 검사한다.
