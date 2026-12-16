# 메뉴·주문 DB 테이블 설계 초안

상태: 초안, 2026-12-16. 역할 B(메뉴·주문, 오현석). [계약 초안 v1](../contracts/menu-orders-v1-draft.md)(2·2-1·3절)과 [ADR-005](../decisions/ADR-005-id-money-time.md)를 테이블로 옮긴 설계다. 실제 SQLAlchemy 모델과 Alembic migration은 기반 PR 1(서버·DB 연결·Alembic, 박성근)이 머지된 뒤 이 문서대로 만든다. 그때 바뀌는 점은 이 문서를 같은 PR에서 고친다.

표기: ⚠️ = 기반 PR이나 미결정 항목과 맞춰야 해서 임시로 둔 곳.

## 1. 공통 규칙

| 항목      | 규칙                                                                                                                                                                                                              |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 위치      | ⚠️ 모듈별 PostgreSQL 스키마 `catalog`, `orders`를 후보로 둔다([도메인](domains.md): "모듈별 스키마는 후보"). 스키마를 나눌지·접두어로 할지는 기반 PR 1의 Alembic 설정과 맞춰 정한다                               |
| ID        | `uuid`. 앱이 만든다(UUID 세부 버전은 기반 PR 1에서 정함, v7 추천). DB 기본값으로 만들지 않는다                                                                                                                    |
| 매장 구분 | 모든 테이블에 `store_id uuid NOT NULL`. 매장은 access 모듈 테이블(기반 PR 2)을 참조한다                                                                                                                           |
| 매장 묶음 | 모든 테이블에 `UNIQUE (store_id, id)`. 같은 모듈 안 참조는 `(store_id, 부모_id) → 부모 (store_id, id)` 복합 외래 키로 걸어서, 다른 매장의 행을 가리킬 수 없게 한다([보안·신뢰성](security-reliability.md))        |
| 모듈 경계 | 다른 모듈 테이블에는 외래 키를 걸지 않는다. 주문 항목의 `menu_item_id`·옵션 ID는 스냅샷용 기록일 뿐 catalog를 참조하지 않는다(메뉴가 바뀌거나 내려가도 주문은 그대로)                                             |
| 금액      | 정수 원 `bigint`, 이름은 `*_amount`, `CHECK (>= 0)`. 통화는 지금 KRW만이라 칸을 두지 않고 앱이 `{amount, currency: "KRW"}`로 내보낸다. 다른 통화가 필요해지면 ADR-005를 고치고 칸을 더한다                        |
| 시각      | `timestamptz`, 서버가 찍는다. `created_at`, `updated_at`(수정 가능한 행만)                                                                                                                                        |
| 상태 값   | PostgreSQL enum 대신 `text` + `CHECK (... IN (...))`. 값이 늘 때 migration이 단순하다                                                                                                                             |
| 동시 수정 | 계약에 `version`이 있는 리소스(메뉴 그룹·메뉴·옵션 그룹·주문)에 `version integer NOT NULL DEFAULT 1`                                                                                                              |
| 삭제      | 이번 범위엔 삭제 API가 없다. 외래 키는 `ON DELETE RESTRICT`(기본). 옵션 그룹 안 옵션만 그룹과 함께 생기고 사라진다                                                                                                |
| 매장 격리 | 테이블마다 `store_id`가 있어 RLS 정책을 걸 수 있다. ⚠️ RLS를 쓸지·실행 역할·문맥 설정 방식은 기반 PR과 [D06](../decisions/open-questions.md)에서 정한다. 그 전에도 모든 조회·수정 쿼리는 `store_id` 조건을 넣는다 |
| 기반 몫   | 멱등 키, 감사 기록, Outbox 테이블과 매장의 영업일 마감 시각(`business_day_cutoff`)은 기반 PR 2·3(access·공통) 몫이라 여기 없다. 주문 저장은 같은 트랜잭션에서 그 테이블들에 쓴다                                  |

## 2. 그림

```mermaid
erDiagram
    STORES ||--o{ MENU_GROUPS : "store_id"
    STORES ||--o{ MENU_ITEMS : "store_id"
    STORES ||--o{ OPTION_GROUPS : "store_id"
    STORES ||--o{ ORDERS : "store_id"
    MENU_GROUPS |o--o{ MENU_ITEMS : "menu_group_id"
    OPTION_GROUPS ||--|{ OPTIONS : "option_group_id"
    MENU_ITEMS ||--o{ MENU_ITEM_OPTION_GROUPS : ""
    OPTION_GROUPS ||--o{ MENU_ITEM_OPTION_GROUPS : ""
    ORDERS ||--|{ ORDER_ITEMS : "order_id"
    ORDER_ITEMS ||--o{ ORDER_ITEM_OPTIONS : "order_item_id"
    MENU_ITEMS ||..o{ ORDER_ITEMS : "스냅샷 기록만, 외래 키 없음"
```

`STORES`는 access 모듈(기반 PR 2) 테이블이다. 점선은 외래 키가 아닌 기록용 ID다.

## 3. catalog

### menu_groups

| 칸            | 타입        | 제약                                |
| ------------- | ----------- | ----------------------------------- |
| `id`          | uuid        | PK                                  |
| `store_id`    | uuid        | NOT NULL, FK 매장                   |
| `name`        | text        | NOT NULL, `char_length` 1~40        |
| `description` | text        | NULL, `char_length` ≤ 200           |
| `sort_order`  | integer     | NOT NULL, ≥ 0. 생략하면 앱이 마지막 |
| `version`     | integer     | NOT NULL DEFAULT 1                  |
| `created_at`  | timestamptz | NOT NULL                            |
| `updated_at`  | timestamptz | NOT NULL                            |

- `UNIQUE (store_id, id)`. 인덱스 `(store_id, sort_order, created_at)`.

### menu_items

| 칸              | 타입        | 제약                                                                  |
| --------------- | ----------- | --------------------------------------------------------------------- |
| `id`            | uuid        | PK                                                                    |
| `store_id`      | uuid        | NOT NULL, FK 매장                                                     |
| `menu_group_id` | uuid        | NULL. `(store_id, menu_group_id) → menu_groups (store_id, id)`        |
| `name`          | text        | NOT NULL, 1~40자. 같은 매장 안 중복 허용(계약 임시값이라 UNIQUE 없음) |
| `description`   | text        | NULL, ≤ 200자                                                         |
| `price_amount`  | bigint      | NOT NULL, ≥ 0                                                         |
| `sale_status`   | text        | NOT NULL, `IN ('on_sale', 'sold_out')`                                |
| `sort_order`    | integer     | NOT NULL, ≥ 0                                                         |
| `version`       | integer     | NOT NULL DEFAULT 1                                                    |
| `created_at`    | timestamptz | NOT NULL                                                              |
| `updated_at`    | timestamptz | NOT NULL                                                              |

- `UNIQUE (store_id, id)`. 인덱스 `(store_id, sort_order, created_at)`(목록 정렬), `(store_id, menu_group_id)`.
- ⚠️ `hidden` 상태는 계약 다음 버전에서 검토하므로 CHECK에 넣지 않는다.

### option_groups

| 칸           | 타입        | 제약                                          |
| ------------ | ----------- | --------------------------------------------- |
| `id`         | uuid        | PK                                            |
| `store_id`   | uuid        | NOT NULL, FK 매장                             |
| `name`       | text        | NOT NULL, 1~40자                              |
| `min_select` | integer     | NOT NULL, ≥ 0                                 |
| `max_select` | integer     | NOT NULL, ≥ 1, `max_select >= min_select`     |
| `price_rule` | text        | NOT NULL DEFAULT `'sum'`, `IN ('sum', 'max')` |
| `sort_order` | integer     | NOT NULL, ≥ 0                                 |
| `version`    | integer     | NOT NULL DEFAULT 1                            |
| `created_at` | timestamptz | NOT NULL                                      |
| `updated_at` | timestamptz | NOT NULL                                      |

- `UNIQUE (store_id, id)`. 인덱스 `(store_id, sort_order, created_at)`.
- "옵션이 1개 이상", "`max_select` ≤ 옵션 `max_quantity` 합"은 행 하나로 검사할 수 없어 Domain 규칙과 등록 트랜잭션에서 지킨다.

### options

| 칸                   | 타입        | 제약                                                                   |
| -------------------- | ----------- | ---------------------------------------------------------------------- |
| `id`                 | uuid        | PK                                                                     |
| `store_id`           | uuid        | NOT NULL                                                               |
| `option_group_id`    | uuid        | NOT NULL. `(store_id, option_group_id) → option_groups (store_id, id)` |
| `name`               | text        | NOT NULL, 1~40자                                                       |
| `price_delta_amount` | bigint      | NOT NULL, ≥ 0                                                          |
| `sale_status`        | text        | NOT NULL, `IN ('on_sale', 'sold_out')`                                 |
| `max_quantity`       | integer     | NOT NULL DEFAULT 1, 1~10(⚠️ 상한 10은 계약 임시값)                     |
| `sort_order`         | integer     | NOT NULL, ≥ 0                                                          |
| `created_at`         | timestamptz | NOT NULL                                                               |
| `updated_at`         | timestamptz | NOT NULL                                                               |

- `UNIQUE (store_id, id)`, `UNIQUE (option_group_id, sort_order)`. 옵션은 계약상 따로 `version`이 없고 옵션 그룹 `version`으로 함께 관리한다.

### menu_item_option_groups (메뉴 ↔ 옵션 그룹 연결)

| 칸                | 타입    | 제약                                                                   |
| ----------------- | ------- | ---------------------------------------------------------------------- |
| `store_id`        | uuid    | NOT NULL                                                               |
| `menu_item_id`    | uuid    | NOT NULL. `(store_id, menu_item_id) → menu_items (store_id, id)`       |
| `option_group_id` | uuid    | NOT NULL. `(store_id, option_group_id) → option_groups (store_id, id)` |
| `sort_order`      | integer | NOT NULL, ≥ 0. 메뉴 화면에서 옵션 그룹 순서(`option_group_ids` 순서)   |

- PK `(store_id, menu_item_id, option_group_id)`, `UNIQUE (store_id, menu_item_id, sort_order)`. 인덱스 `(store_id, option_group_id)`(어떤 메뉴에 붙었는지 찾기).
- 복합 외래 키 덕분에 다른 매장의 옵션 그룹을 연결하려 하면 DB가 막는다. 계약의 `422 VALIDATION_FAILED`는 앱이 먼저 검사해서 돌려준다.

## 4. orders

### orders

| 칸                | 타입        | 제약                                                                                   |
| ----------------- | ----------- | -------------------------------------------------------------------------------------- |
| `id`              | uuid        | PK                                                                                     |
| `store_id`        | uuid        | NOT NULL, FK 매장                                                                      |
| `status`          | text        | NOT NULL, `IN ('accepted')`. ⚠️ 나머지 상태는 [D02](../decisions/open-questions.md) 뒤 |
| `channel`         | text        | NOT NULL, `IN ('pos', 'baemin', 'coupang_eats', 'yogiyo', 'ddangyo')`. 계약 3-1절      |
| `total_amount`    | bigint      | NOT NULL, ≥ 0. 항목 `line_total_amount` 합(앱이 계산해 저장)                           |
| `memo`            | text        | NULL, ≤ 200자. 비신뢰 데이터                                                           |
| `ordered_at`      | timestamptz | NOT NULL, 서버 시각                                                                    |
| `business_date`   | date        | NOT NULL. 저장 때 서버가 계산하고 이후 바꾸지 않음                                     |
| `created_by_type` | text        | NOT NULL, `IN ('user', 'ai', 'system')`                                                |
| `created_by_id`   | uuid        | NOT NULL                                                                               |
| `version`         | integer     | NOT NULL DEFAULT 1                                                                     |
| `created_at`      | timestamptz | NOT NULL                                                                               |
| `updated_at`      | timestamptz | NOT NULL                                                                               |

- `UNIQUE (store_id, id)`.
- 인덱스 `(store_id, business_date, ordered_at DESC, id DESC)`: "오늘(영업일) 주문" 목록과 커서 페이지(`ordered_at`, `id`)를 한 인덱스로 처리한다. 상태 필터는 지금 값이 하나라 따로 인덱스를 두지 않는다.
- ⚠️ 영업일별 주문 번호(예: 17번)는 계약 다음 버전. 생기면 `UNIQUE (store_id, business_date, order_no)`.

### order_items (주문 당시 스냅샷)

| 칸                  | 타입    | 제약                                                                                   |
| ------------------- | ------- | -------------------------------------------------------------------------------------- |
| `id`                | uuid    | PK                                                                                     |
| `store_id`          | uuid    | NOT NULL                                                                               |
| `order_id`          | uuid    | NOT NULL. `(store_id, order_id) → orders (store_id, id)`                               |
| `line_no`           | integer | NOT NULL, ≥ 1. 요청 순서                                                               |
| `menu_item_id`      | uuid    | NULL. 기록용, 외래 키 없음. `pos` 주문은 앱이 항상 채움, 외부 주문은 연결 못 하면 NULL |
| `name`              | text    | NOT NULL. 주문 시점 메뉴 이름                                                          |
| `base_price_amount` | bigint  | NOT NULL, ≥ 0. 주문 시점 메뉴 가격(옵션 제외)                                          |
| `unit_price_amount` | bigint  | NOT NULL, ≥ `base_price_amount`. 메뉴 가격 + 옵션 금액                                 |
| `quantity`          | integer | NOT NULL, 1~99                                                                         |
| `line_total_amount` | bigint  | NOT NULL, `= unit_price_amount * quantity`(CHECK)                                      |

- `UNIQUE (store_id, id)`, `UNIQUE (order_id, line_no)`. 같은 메뉴가 여러 줄이어도 줄마다 행 하나(계약 결정).
- 배달 플랫폼 주문은 받은 이름·가격을 그대로 저장하고 우리 메뉴 연결은 선택이다([계약 3-1절](../contracts/menu-orders-v1-draft.md), 2026-12-16 결정). 나중에 재고·통계용으로 연결을 채울 때 쓰도록 인덱스 `(store_id, menu_item_id)`를 둔다.
- `base_price_amount`는 계약 응답에는 없지만 옵션 금액과 메뉴 가격을 나눠 볼 수 있게 남긴다(영수증·정산 확인용).

### order_item_options (고른 옵션 스냅샷)

| 칸                   | 타입    | 제약                                                                  |
| -------------------- | ------- | --------------------------------------------------------------------- |
| `id`                 | uuid    | PK                                                                    |
| `store_id`           | uuid    | NOT NULL                                                              |
| `order_item_id`      | uuid    | NOT NULL. `(store_id, order_item_id) → order_items (store_id, id)`    |
| `position`           | integer | NOT NULL, ≥ 1. 옵션 그룹 순서·그룹 안 순서로 정렬한 순번              |
| `option_group_id`    | uuid    | NULL. 기록용. 외부 주문은 연결 못 하면 NULL                           |
| `option_group_name`  | text    | NOT NULL                                                              |
| `price_rule`         | text    | NOT NULL, `IN ('sum', 'max')`. 주문 시점 그룹 규칙(외부 주문은 `sum`) |
| `option_id`          | uuid    | NULL. 기록용. 외부 주문은 연결 못 하면 NULL                           |
| `name`               | text    | NOT NULL                                                              |
| `price_delta_amount` | bigint  | NOT NULL, ≥ 0                                                         |
| `quantity`           | integer | NOT NULL, ≥ 1                                                         |

- `UNIQUE (order_item_id, position)`, `UNIQUE (order_item_id, option_id)`(같은 옵션은 수량으로, 계약 규칙. NULL끼리는 겹쳐도 되므로 연결 안 된 외부 옵션은 막지 않는다).
- 금액 계산(`sum`/`max`)은 Domain이 하고 결과는 `order_items.unit_price_amount`에 저장한다. 이 표는 무엇을 골랐는지 다시 보여 주는 근거다.

## 5. 시드와 검증 계획

- [`fixtures/seed/pizzanews-menu.json`](../../fixtures/seed/README.md)의 `menu_groups`·`menu_items`·`option_groups`(+`options`)·`option_group_ids`가 위 catalog 테이블 다섯 개에 그대로 들어가도록 칸 이름을 맞췄다(`price` → `price_amount`, `price_delta` → `price_delta_amount`, 연결 순서 → `sort_order`).
- migration PR에서 할 일: 가짜 매장 2개 시드와 `./kino db reset --yes` 연결([database-change](../../harness/skills/database-change/SKILL.md)), 로컬 Docker PostgreSQL에서 복합 외래 키가 다른 매장 참조를 막는지 테스트, 매장 A·B 교차 조회 테스트([tenant-isolation-check](../../harness/skills/tenant-isolation-check/SKILL.md)).
- 이 문서는 설계이며 아직 어떤 DB에서도 실행·검증되지 않았다.
