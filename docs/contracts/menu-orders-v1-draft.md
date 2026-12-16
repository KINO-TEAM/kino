# 메뉴·주문 계약 초안 v1 (리뷰용)

상태: 초안, 2026-12-16. 역할 B(메뉴·주문, 오현석) 1차 목표 "메뉴 등록 → 주문 → DB 저장 → 화면 조회"의 API 형식이다. 확정이 아니며 리뷰 후 고친다. 계약 정본 형식(Python 모델·OpenAPI 등)은 [D08](../decisions/open-questions.md)이 정해지면 `packages/contracts`로 옮기고 이 문서는 지운다.

범위: 메뉴 등록·목록·단건 조회, 주문 생성·목록·상세. 범위 밖: 옵션·옵션 그룹, 메뉴 수정·삭제, 주문 수정·취소, 주방 티켓, 결제·영수증, 외부 플랫폼 주문, MCP Tool. 이 항목들은 다음 버전에서 다룬다.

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
| 추적            | 모든 응답 헤더에 `X-Correlation-Id`. 요청에 있으면 이어 쓰고 없으면 서버가 만든다                                                                                                     |
| 감사 기록       | 모든 쓰기는 같은 트랜잭션에 감사 기록을 남긴다: 행위자 종류(user/ai/system)·행위자 ID·매장·업무·대상 ID·입력 해시·correlation_id·시각. 조회는 남기지 않는다                           |
| 알 수 없는 필드 | 요청 본문의 모르는 필드는 `422 VALIDATION_FAILED`로 거부한다(오타가 조용히 무시되지 않게)                                                                                             |

### 멱등성 동작

| 상황                                   | 응답                                                              |
| -------------------------------------- | ----------------------------------------------------------------- |
| 처음 보는 키                           | 정상 처리, 결과 저장                                              |
| 같은 키 + 같은 본문, 처음 요청 완료됨  | 처음과 같은 상태 코드·본문. 헤더 `Idempotent-Replayed: true`      |
| 같은 키 + 같은 본문, 처음 요청 처리 중 | `409 IDEMPOTENCY_IN_PROGRESS` (잠시 후 같은 키로 재시도)          |
| 같은 키 + 다른 본문                    | `422 IDEMPOTENCY_KEY_REUSED`                                      |
| 헤더 없음                              | `400 IDEMPOTENCY_KEY_REQUIRED`                                    |
| 처음 요청이 검증 오류(4xx)로 실패      | 실패도 저장해 같은 오류를 돌려준다. 고쳐서 보낼 때는 새 키를 쓴다 |

"같은 본문"은 정규화한 JSON의 해시로 비교한다. ⚠️ 키 보존 기간은 미정(0단계 논의안 질문 7). 정해지기 전에는 지우지 않는다.

## 2. 메뉴 (catalog)

### MenuItem

| 필드          | 타입   | 규칙                                                                                                |
| ------------- | ------ | --------------------------------------------------------------------------------------------------- |
| `id`          | UUID   | 서버 생성                                                                                           |
| `name`        | 문자열 | 앞뒤 공백 제거 후 1~40자. 같은 매장 안 중복 허용 여부 ⚠️ 임시: 허용                                 |
| `price`       | Money  | 0 이상 정수 원                                                                                      |
| `sale_status` | 문자열 | `on_sale`(판매 중) \| `sold_out`(품절). ⚠️ `hidden`(숨김)은 메뉴 수정 API와 함께 다음 버전에서 검토 |
| `sort_order`  | 정수   | 화면 표시 순서. 생략하면 마지막                                                                     |
| `version`     | 정수   | 서버 관리                                                                                           |
| `created_at`  | 시각   | 서버 시각                                                                                           |
| `updated_at`  | 시각   | 서버 시각                                                                                           |

### API

| 메서드·경로                                 | 설명      | 성공           | 주요 오류                            |
| ------------------------------------------- | --------- | -------------- | ------------------------------------ |
| `POST /v1/stores/{store_id}/menu-items`     | 메뉴 등록 | `201` MenuItem | `422 VALIDATION_FAILED`, 멱등성 오류 |
| `GET /v1/stores/{store_id}/menu-items`      | 메뉴 목록 | `200` 목록     | `422 VALIDATION_FAILED`(잘못된 필터) |
| `GET /v1/stores/{store_id}/menu-items/{id}` | 메뉴 단건 | `200` MenuItem | `404 MENU_ITEM_NOT_FOUND`            |

- 등록 요청 본문: `name`, `price`, `sale_status`(생략 시 `on_sale`), `sort_order`(선택).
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
  "id": "0193f0c3-...",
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

`get_orderable_items(store_ctx, menu_item_ids) -> {id: (name, price, sale_status)}`. 주문 모듈은 catalog 테이블을 직접 읽지 않고 이 서비스만 부른다([도메인](../architecture/domains.md)). 주문 생성과 같은 트랜잭션 안에서 부른다.

## 3. 주문 (orders)

### Order

| 필드            | 타입           | 규칙                                                                                                                         |
| --------------- | -------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `id`            | UUID           | 서버 생성                                                                                                                    |
| `status`        | 문자열         | ⚠️ 이번 범위는 `accepted`(접수됨) 하나. 완료·취소 등 나머지 상태와 전이는 [D02](../decisions/open-questions.md) 결정 후 추가 |
| `channel`       | 문자열         | 주문이 들어온 곳. 이번 범위는 `pos` 하나. 전화·배달 플랫폼 값은 해당 기능 때 추가                                            |
| `items`         | OrderItem 배열 | 1개 이상                                                                                                                     |
| `total`         | Money          | 항목 `line_total`의 합. 서버 계산                                                                                            |
| `memo`          | 문자열 \| null | 0~200자. 비신뢰 데이터로 다루고 실행 지시로 해석하지 않는다([보안](../architecture/security-reliability.md))                 |
| `ordered_at`    | 시각           | 서버가 주문을 저장한 시각                                                                                                    |
| `business_date` | 날짜           | 이 주문이 속한 영업일(한국 시간, 매장 마감 시각 기준). 서버 계산                                                             |
| `created_by`    | 객체           | `{ "actor_type": "user", "actor_id": "..." }`                                                                                |
| `version`       | 정수           | 서버 관리                                                                                                                    |

### OrderItem (주문 당시 스냅샷)

| 필드           | 타입   | 규칙                                                        |
| -------------- | ------ | ----------------------------------------------------------- |
| `id`           | UUID   | 서버 생성                                                   |
| `menu_item_id` | UUID   | 원래 메뉴. 메뉴가 나중에 바뀌어도 아래 스냅샷은 그대로 둔다 |
| `name`         | 문자열 | 주문 시점 메뉴 이름                                         |
| `unit_price`   | Money  | 주문 시점 가격                                              |
| `quantity`     | 정수   | 1~99 (2026-12-16 결정, 단체 주문 필요 시 늘림)              |
| `line_total`   | Money  | `unit_price × quantity`. 서버 계산                          |

### API

| 메서드·경로                             | 설명      | 성공        | 주요 오류                                                                                 |
| --------------------------------------- | --------- | ----------- | ----------------------------------------------------------------------------------------- |
| `POST /v1/stores/{store_id}/orders`     | 주문 생성 | `201` Order | `422 VALIDATION_FAILED`, `422 MENU_ITEM_NOT_FOUND`, `409 MENU_ITEM_SOLD_OUT`, 멱등성 오류 |
| `GET /v1/stores/{store_id}/orders`      | 주문 목록 | `200` 목록  | `422 VALIDATION_FAILED`                                                                   |
| `GET /v1/stores/{store_id}/orders/{id}` | 주문 상세 | `200` Order | `404 ORDER_NOT_FOUND`                                                                     |

주문 생성 규칙:

- 요청 본문은 `items: [{ menu_item_id, quantity }]`, `memo`(선택)만 받는다. 가격·이름·합계·시각·상태를 보내면 `422 VALIDATION_FAILED`로 거부한다(서버만 정한다).
- 같은 `menu_item_id`가 여러 줄이면 그대로 여러 줄로 저장한다(2026-12-16 결정). 옵션이 생기면 같은 메뉴라도 다른 줄이 되기 때문이다. 화면은 옵션까지 같은 줄을 합쳐 보여 줄 수 있다.
- 항목 중 하나라도 없거나 다른 매장 메뉴면 `422 MENU_ITEM_NOT_FOUND`, 품절이면 `409 MENU_ITEM_SOLD_OUT`. 둘 다 `errors`에 문제 항목의 `menu_item_id`를 담고 주문 전체를 저장하지 않는다.
- 한 트랜잭션: 메뉴 확인 → 주문·항목 저장 → 멱등 키 결과 → 감사 기록 → Outbox(`orders.order.placed`). 커밋 전에는 외부 호출·화면 전송을 하지 않는다([런타임](../architecture/runtime.md)).
- 재고 처리와 주방 티켓은 이번 범위 밖([D03](../decisions/open-questions.md), [D13](../decisions/open-questions.md)).

주문 목록:

- `?business_date=2026-12-16`: 그 **영업일**의 주문(2026-12-16 결정). 생략하면 지금 진행 중인 영업일. 영업일은 매장 설정 "영업일 마감 시각"(`business_day_cutoff`, 한국 시간 `HH:MM`)으로 나눈다. 예: 마감 05:00이면 12월 17일 01:30 주문은 12월 16일 영업일이다. ⚠️ 마감 시각 기본값은 임시 05:00이고, 매장 설정 화면·API는 access 모듈 PR에서 정한다.
- `?status=accepted`(선택), 커서 페이지, `ordered_at` 내림차순(최근 주문 먼저).
- 목록 항목은 화면용 요약: `id`, `status`, `channel`, `total`, `item_count`, `ordered_at`, `business_date`. 상세는 단건 조회로.
- 주문 생성 때 서버가 `business_date`를 계산해 저장한다. 나중에 마감 시각을 바꿔도 지난 주문의 영업일은 바뀌지 않는다.
- ⚠️ 매장 안에서 부르는 주문 번호(예: 오늘 17번)는 영업일이 정해졌으니 다음 버전에서 영업일별 순번으로 검토한다. 이번 범위엔 없다.

```http
POST /v1/stores/0193f0c2-.../orders
Idempotency-Key: 9b2e...
Content-Type: application/json

{ "items": [{ "menu_item_id": "0193f0c3-...", "quantity": 2 }], "memo": "덜 맵게" }
```

```json
{
  "id": "0193f0d1-...",
  "status": "accepted",
  "channel": "pos",
  "items": [
    {
      "id": "0193f0d1-...",
      "menu_item_id": "0193f0c3-...",
      "name": "김치찌개",
      "unit_price": { "amount": 9000, "currency": "KRW" },
      "quantity": 2,
      "line_total": { "amount": 18000, "currency": "KRW" }
    }
  ],
  "total": { "amount": 18000, "currency": "KRW" },
  "memo": "덜 맵게",
  "ordered_at": "2026-12-16T04:12:30Z",
  "business_date": "2026-12-16",
  "created_by": { "actor_type": "user", "actor_id": "0193f0a0-..." },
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

## 4. 이벤트 (Outbox에 기록만, 전달은 다음 단계)

봉투는 [런타임](../architecture/runtime.md) 후보를 따른다: `event_id`, `type`, `schema_version`, `store_id`, `aggregate_id`, `aggregate_version`, `occurred_at`, `correlation_id`, `causation_id`, `payload`.

| type                        | 언제           | payload                                                    |
| --------------------------- | -------------- | ---------------------------------------------------------- |
| `catalog.menu_item.created` | 메뉴 등록 커밋 | MenuItem 전체                                              |
| `orders.order.placed`       | 주문 생성 커밋 | Order 전체(항목 스냅샷 포함). 주방 단계의 첫 소비자가 쓴다 |

`schema_version`은 1부터. 소비자는 `event_id`로 중복을, `aggregate_version`으로 역순을 거른다. 이번 범위엔 소비자가 없다.

## 5. 오류 코드 목록

| code                       | HTTP    | 뜻                                          |
| -------------------------- | ------- | ------------------------------------------- |
| `UNAUTHENTICATED`          | 401     | 토큰 없음·만료                              |
| `STORE_NOT_FOUND`          | 404     | 매장이 없거나 소속이 아님                   |
| `FORBIDDEN`                | 403     | 소속은 맞지만 역할 권한 없음 ⚠️ 역할표 미정 |
| `VALIDATION_FAILED`        | 422     | 입력 형식·범위 오류. `errors`에 필드별 사유 |
| `IDEMPOTENCY_KEY_REQUIRED` | 400     | 쓰기 요청에 키 없음                         |
| `IDEMPOTENCY_KEY_REUSED`   | 422     | 같은 키에 다른 본문                         |
| `IDEMPOTENCY_IN_PROGRESS`  | 409     | 같은 키 요청이 아직 처리 중                 |
| `MENU_ITEM_NOT_FOUND`      | 404/422 | 단건 조회는 404, 주문 항목에 있으면 422     |
| `MENU_ITEM_SOLD_OUT`       | 409     | 주문 항목에 품절 메뉴                       |
| `ORDER_NOT_FOUND`          | 404     | 주문이 없거나 다른 매장 주문                |

## 6. 구현 전에 확인할 것

| 항목                                        | 지금 처리                         | 정할 곳                   |
| ------------------------------------------- | --------------------------------- | ------------------------- |
| 계약 정본 형식·코드 생성                    | 이 문서로 리뷰                    | D08                       |
| 인증 공급자, 매장 내 역할(사장·직원)        | 개발용 토큰, 역할 검사 없음       | D06, access 모듈 PR       |
| 주문 상태·수정·취소                         | `accepted` 하나                   | D02                       |
| 옵션·옵션 그룹, 메뉴 수정·숨김              | 범위 밖                           | 다음 계약 버전            |
| 영업일 마감 시각 기본값·설정 API, 주문 번호 | 임시 05:00, 번호 없음             | access 모듈 PR, 다음 버전 |
| 수량 상한, 이름 길이, 메모 길이             | 1~99, 1~40자, 0~200자 (결정)      | 필요 시 늘림              |
| 멱등 키 보존 기간                           | 지우지 않음                       | 0단계 논의안 질문 7       |
| 에이전트(MCP) 조회 Tool                     | 같은 조회 서비스를 감싸는 걸 전제 | 🤖 작은 에이전트 단계     |

## 7. 완료 조건이 될 테스트 (구현 PR에서)

- 금액: 단가 × 수량, 합계가 서버 계산값과 같다. 클라이언트가 보낸 가격은 거부된다(TDD 필수 영역).
- 스냅샷: 주문 뒤 메뉴 가격이 바뀌어도 주문 상세의 이름·단가·합계가 그대로다.
- 멱등성: 같은 키 두 번 → 주문 하나, 같은 키 다른 본문 → 422, 응답 유실 뒤 재요청 → 같은 주문.
- 매장 격리: A 매장 토큰으로 B 매장 메뉴·주문 조회·주문 생성 → 404/422, 목록에 섞이지 않는다.
- 원자성: 품절 항목이 하나라도 있으면 주문·감사 기록·Outbox 모두 남지 않는다.
- 영업일 목록: 마감 시각 직전·직후 주문이 올바른 영업일에 들어가고, 마감 시각을 바꿔도 지난 주문의 영업일은 그대로다.
