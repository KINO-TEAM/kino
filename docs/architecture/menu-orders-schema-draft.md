# 메뉴·주문 DB 테이블 설계 초안

2026-12-19 · DB-01 검증, CAT-01 메뉴 저장소와 ORD-01 주문 저장소 · 메뉴·주문 담당 오현석. [메뉴·주문 계약](../contracts/menu-orders-v1-draft.md)과 [Python 모델](../../packages/contracts/src/kino_contracts/orders.py), [ADR-005](../decisions/ADR-005-id-money-time.md)를 기준으로 한다. 메뉴는 [CAT-01 저장소](../../packages/business-core/src/restaurant/catalog/repository/catalog.py)와 [Alembic 리비전](../../migrations/versions/20261219_d8b6821ac353_create_catalog.py)이 구현됐다. 주문은 아래 4절에서 저장소에 적용한 범위와 남은 초안을 구분한다.

표기: ⚠️ = 기반 PR이나 미결정 항목과 맞춰야 해서 임시로 둔 곳.

## 1. 공통 규칙

| 항목      | 규칙                                                                                                                                                                                       |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 위치      | 모듈별 PostgreSQL 스키마 `catalog`, `orders`를 쓴다. 공통 쓰기 테이블은 `shared`에 둔다([ADR-010](../decisions/ADR-010-shared-writes.md)).                                                 |
| ID        | 앱에서 UUIDv7을 생성한다. 테스트 시드의 고정 ID는 UUIDv5다.                                                                                                                                |
| 매장 구분 | 모든 테이블에 `store_id uuid NOT NULL`. 매장에 직접 속한 행은 `access.stores`를 참조하고 자식은 같은 매장 부모를 참조한다.                                                                 |
| 매장 묶음 | `id`가 있는 테이블은 `UNIQUE (store_id, id)`. 자식은 `(store_id, 부모_id)` 복합 외래 키로 같은 매장의 부모만 가리킨다. 연결표와 주문 연락처는 아래의 전용 키를 사용한다.                   |
| 모듈 경계 | 매장 키를 제외한 모듈 간 참조에는 외래 키를 걸지 않는다. 주문의 메뉴·옵션 ID는 스냅샷용이다.                                                                                               |
| 금액      | 정수 원 `bigint`, 이름은 `*_amount`, `CHECK (>= 0)`. 통화는 지금 KRW만이라 칸을 두지 않고 앱이 `{amount, currency: "KRW"}`로 내보낸다. 다른 통화가 필요해지면 ADR-005를 고치고 칸을 더한다 |
| 시각      | 서버가 정한 `timestamptz`와 한국 시간 표시용 `*_kst` 저장 생성 열을 함께 둔다. 아래에는 원본 열만 적는다. 영업일은 주문 생성 시 별도로 계산한다.                                           |
| 상태 값   | PostgreSQL enum 대신 `text` + `CHECK (... IN (...))`. 값이 늘 때 migration이 단순하다                                                                                                      |
| 동시 수정 | 계약에 `version`이 있는 리소스(메뉴 그룹·메뉴·옵션 그룹·주문)에 `version integer NOT NULL DEFAULT 1`                                                                                       |
| 삭제      | 이번 범위엔 삭제 API가 없다. 외래 키는 `ON DELETE RESTRICT`(기본). 옵션 그룹 안 옵션만 그룹과 함께 생기고 사라진다                                                                         |
| 매장 격리 | [ADR-008](../decisions/ADR-008-access-and-store-isolation.md)에 따라 `kino_app`에 `public.current_store_id()`를 사용하는 RLS 정책을 적용한다. 업무 쿼리에도 매장 조건을 넣는다.            |
| 기반 몫   | 공통 쓰기와 마감 시각은 shared·access가 관리한다. 주문 생성은 [ADR-015](../decisions/ADR-015-order-transaction.md)의 트랜잭션 경계를 따른다.                                               |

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
    ORDERS ||--o{ ORDER_ADJUSTMENTS : "order_id"
    ORDERS ||--o| ORDER_CONTACTS : "order_id"
    MENU_ITEMS ||..o{ ORDER_ITEMS : "스냅샷 기록만, 외래 키 없음"
```

`STORES`는 access 모듈(기반 PR 2) 테이블이다. 점선은 외래 키가 아닌 기록용 ID다.

## 3. catalog

### CAT-01 적용과 복구

`./kino db migrate`를 실행하면 `fcc0ab9b9982` 다음 리비전 `d8b6821ac353`이 빈 `catalog` 스키마와 아래 다섯 테이블을 만든다. 기존 메뉴를 가져오거나 주문 테이블을 바꾸지 않는다. [모델](../../packages/business-core/src/restaurant/catalog/repository/models.py)은 [Alembic 환경](../../migrations/env.py)에 등록한다. 생성·수정 시각에는 DB가 계산하는 `created_at_kst`와 `updated_at_kst`가 함께 있다.

- 서비스가 [매장 접근과 공통 쓰기](../../packages/business-core/README.md#매장-업무)를 통해 얻은 `StoreContext`를 넘긴다. 저장소는 이 문맥의 매장 ID로만 쓰고 조회한다. 커밋과 멱등성·감사·필요한 Outbox 처리는 호출한 서비스가 같은 트랜잭션에서 맡는다. API 연결은 후속 작업이다.
- `kino_app`에는 조회와 삽입 권한만 준다. 직원은 공통 매장 권한 검사와 저장소의 역할 검사에서 등록을 거부하고 조회만 허용한다. DB 행 보안은 매장 경계를 확인한다. 다섯 테이블에서 [매장 정책](../decisions/ADR-008-access-and-store-isolation.md)을 적용하며 매장 문맥이 없으면 행을 읽거나 추가할 수 없다.
- 메뉴와 옵션은 매장마다 새 ID를 발급한다. 테스트 시드의 고정 ID를 다른 매장에 복사하지 않는다. 매장별 표시 순서의 최댓값에 1을 더하므로 동시 등록 때 같은 순번이 나올 수 있다. 옵션 그룹과 옵션의 연결 순서는 각각 입력 배열 순서로 보존한다.
- [통합 검사](../../packages/business-core/tests/catalog/test_repository_integration.py)는 `kino_test`에서만 이전 리비전으로 복귀한 뒤 다시 적용한다. 복귀 시 다섯 테이블을 잠그고 한 행이라도 있으면 중단한다. 데이터가 남았다면 앱을 이전 버전으로 복구하고 DB는 유지한다. 운영 복구는 검증하지 않았다.

### menu_groups

[등록 입력](../../packages/business-core/src/restaurant/catalog/domain/menu_group.py)은 이름의 앞뒤 공백을 제거한 뒤 길이를 검사한다. 설명은 공백을 보존한다.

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
- "옵션이 1개 이상", "`max_select` ≤ 옵션 `max_quantity` 합"은 행 하나로 검사할 수 없어 [옵션 입력 규칙](../../packages/business-core/src/restaurant/catalog/domain/options.py)에서 저장 전에 검사한다. 가격 규칙은 `sum`과 `max` 중 하나만 받는다. 입력이 잘못되면 `OptionError.field`로 항목을 구분한다.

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

### ORD-01에서 저장하는 값

[주문 저장소](../../packages/business-core/src/restaurant/orders/repository/orders.py)는 POS에서 사용자가 접수한 주문의 가격 기록을 보존한다. [리비전 42c716727c9d](../../migrations/versions/20261219_42c716727c9d_create_order_snapshots.py)는 `d8b6821ac353` 다음에 네 테이블을 만든다. 아래 상세 표는 후속 기능까지 포함한 설계다.

| 테이블                      | 적용 범위                                                                                                                                                                                                                       |
| --------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `orders.orders`             | 매장, 주문 ID, 영업일과 번호, 접수·생성·수정 시각과 한국 시간, 사용자, 버전, 항목 합과 최종 금액. 현재는 `pos`·`accepted`·`user`만 받는다.                                                                                      |
| `orders.order_items`        | 주문 당시 메뉴 ID·이름·기본가·옵션 포함 단가·수량·금액과 순서. 같은 메뉴라도 별도 줄로 보존한다.                                                                                                                                |
| `orders.order_item_options` | 선택 순서, 그룹과 옵션의 ID·이름, 계산 방식·추가금·수량. POS 스냅샷에는 메뉴·그룹·옵션 ID가 필수다. 메뉴·그룹·옵션 이름은 1~40자이고 옵션 수량은 현재 POS 계약의 1~10개다. 개별 메뉴의 허용 수량 확인은 주문 서비스에서 맡는다. |
| `orders.order_adjustments`  | 할인과 요금을 양수 또는 0으로 저장하고 종류에 따라 합산하거나 차감한다.                                                                                                                                                         |

**저장과 조회.** [가격 계산](../../packages/business-core/src/restaurant/orders/domain/snapshots.py)은 서버에서 확정한 항목을 사용한다. 반반 피자의 `max` 그룹은 가장 비싼 추가금 한 번만, `sum`은 추가금에 옵션 수량을 곱한 합을 반영한다. 항목 합계에 요금을 더하고 할인을 뺀 결과가 음수면 거부한다. 저장소는 현재 매장과 주문 스냅샷의 매장 ID가 일치하는지 검사한다. 메뉴를 직접 조회하지 않으며 저장된 이름·가격·영업일로만 과거 주문을 다시 읽는다.

**번호 발급.** 주문의 UUID는 영구 식별자다. 화면 번호는 매장과 영업일마다 1부터 시작한다. 접수 시각과 매장 마감 시각을 [영업일 규칙](../../packages/business-core/src/restaurant/orders/domain/business_date.py)에 넣고 해당 매장 ID의 해시와 영업일로 PostgreSQL 트랜잭션 잠금을 얻는다. 기본 격리 수준 `READ COMMITTED`에서 다음 SQL 문장으로 마지막 번호를 조회한다. 매장·영업일·번호 유일 제약이 중복을 최종 차단한다. 잠금은 외부 트랜잭션이 끝날 때 풀리며 롤백한 주문은 번호를 소비하지 않는다. 접수 시각은 잠금 대기 전에 찍으므로 동시 접수 시 번호 순서와 시각 순서가 다를 수 있다. 검증을 마친 후 커밋 직전에 저장하고 잠금 보유 중에는 외부 호출을 하지 않는다.

**저장 경계.** 네 테이블에 매장 행 보안과 앱의 SELECT·INSERT 권한을 적용한다. 한 주문의 쓰기를 SAVEPOINT로 묶고 호출자가 바깥 트랜잭션을 커밋한다. 메뉴 소속·가격·판매 상태·옵션 허용 여부를 확인하는 서비스와 멱등성·감사·Outbox는 [ADR-015](../decisions/ADR-015-order-transaction.md)에 따라 ORD-02에서 연결한다. 고객·배달 정보, 연락처, 결제·미수, 메모, 외부 주문과 수정은 이번 리비전에서 다루지 않는다.

**복구.** [통합 테스트](../../packages/business-core/tests/orders/test_repository_integration.py)에서만 이전 리비전 복귀와 재적용을 실행한다. 네 테이블을 잠근 뒤 하나라도 데이터가 있으면 삭제를 거부한다. 장애 시 새 쓰기를 중단하고 DB를 보존한 채 앱을 되돌린다.

### orders

⚠️ 결제 방식과 요청사항 상한은 [계약 초안 3-3절](../contracts/menu-orders-v1-draft.md)과 [Python 주문 모델](../../packages/contracts/src/kino_contracts/orders.py)의 POS 제안값을 검증하기 위한 제약이다. 수금 권한·결제 정책·영수증 범위는 [D05·D11](../decisions/open-questions.md)에 남아 있다. POS 주문은 입력 모델에서 수저·포크 기본값 `false`를 채운다. DB 공통 기본값은 두지 않는다. 외부 주문에 이 값이 없으면 `NULL`로 보존하며 API 응답으로 변환하는 규칙은 Adapter 작업에서 정한다.

| 칸                   | 타입        | 제약                                                                                                                                    |
| -------------------- | ----------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                 | uuid        | PK                                                                                                                                      |
| `store_id`           | uuid        | NOT NULL, FK 매장                                                                                                                       |
| `status`             | text        | NOT NULL, `IN ('accepted')`. ⚠️ 나머지 상태는 [D02](../decisions/open-questions.md) 뒤                                                  |
| `channel`            | text        | NOT NULL, `IN ('pos', 'baemin', 'coupang_eats', 'yogiyo', 'ddangyo')`. 계약 3-1절                                                       |
| `order_no`           | integer     | NOT NULL, ≥ 1. 영업일별 주문 번호(콜신저 "순서"). 6절                                                                                   |
| `fulfillment_type`   | text        | NOT NULL, `IN ('delivery', 'takeout', 'dine_in')`(배달·포장·홀). 6절                                                                    |
| `table_label`        | text        | NULL. 홀 주문만 1~10자                                                                                                                  |
| `customer_id`        | uuid        | NULL. [ADR-014](../decisions/ADR-014-order-edits-and-contacts.md)에 따른 기존 고객 연결용 ID. 같은 매장 고객 확인은 별도 업무 검증이다. |
| `items_total_amount` | bigint      | NOT NULL, ≥ 0. 항목 `line_total_amount` 합                                                                                              |
| `total_amount`       | bigint      | NOT NULL, ≥ 0. `items_total_amount` + 조정 합계(`order_adjustments`, 6절). 앱이 계산해 저장                                             |
| `payment_method`     | text        | NULL. ⚠️ 검증 후보 `platform_prepaid`, `card`, `cash`, `transfer`, `other`                                                              |
| `payment_status`     | text        | NOT NULL, `IN ('paid', 'unpaid')`(받음·미수). 6절                                                                                       |
| `paid_at`            | timestamptz | NULL. 수금을 기록한 서버 시각                                                                                                           |
| `store_request`      | text        | NULL, ⚠️ 가게 요청사항 500자 이하 후보                                                                                                  |
| `rider_request`      | text        | NULL, ⚠️ 배달 주문의 라이더 요청사항 500자 이하 후보                                                                                    |
| `utensils_needed`    | boolean     | POS는 필수. 외부 주문은 NULL(미상) 허용                                                                                                 |
| `memo`               | text        | NULL, ≤ 200자. 매장 직원이 남기는 메모. 비신뢰 데이터                                                                                   |
| `ordered_at`         | timestamptz | NOT NULL, 서버 시각                                                                                                                     |
| `business_date`      | date        | NOT NULL. 저장 때 서버가 계산하고 이후 바꾸지 않음                                                                                      |
| `created_by_type`    | text        | NOT NULL, `IN ('user', 'ai', 'system')`                                                                                                 |
| `created_by_id`      | uuid        | NOT NULL                                                                                                                                |
| `version`            | integer     | NOT NULL DEFAULT 1                                                                                                                      |
| `created_at`         | timestamptz | NOT NULL                                                                                                                                |
| `updated_at`         | timestamptz | NOT NULL                                                                                                                                |

- `UNIQUE (store_id, id)`.
- 인덱스 `(store_id, business_date, ordered_at DESC, id DESC)`: "오늘(영업일) 주문" 목록과 커서 페이지(`ordered_at`, `id`)를 한 인덱스로 처리한다. 상태 필터는 지금 값이 하나라 따로 인덱스를 두지 않는다.
- `UNIQUE (store_id, business_date, order_no)`. 부분 인덱스 `(store_id, business_date) WHERE payment_status = 'unpaid'`(미수 필터).

### order_items (주문 당시 스냅샷)

| 칸                  | 타입    | 제약                                                                                                |
| ------------------- | ------- | --------------------------------------------------------------------------------------------------- |
| `id`                | uuid    | PK                                                                                                  |
| `store_id`          | uuid    | NOT NULL                                                                                            |
| `order_id`          | uuid    | NOT NULL. `(store_id, order_id) → orders (store_id, id)`                                            |
| `line_no`           | integer | NOT NULL, ≥ 1. 요청 순서                                                                            |
| `menu_item_id`      | uuid    | NULL. 기록용, 외래 키 없음. `pos` 주문은 앱이 항상 채움, 외부 주문은 연결 규칙(⚠️ 미정) 전까지 NULL |
| `name`              | text    | NOT NULL. 주문 시점 메뉴 이름                                                                       |
| `base_price_amount` | bigint  | NOT NULL, ≥ 0. 주문 시점 메뉴 가격(옵션 제외)                                                       |
| `unit_price_amount` | bigint  | NOT NULL, ≥ `base_price_amount`. 메뉴 가격 + 옵션 금액                                              |
| `quantity`          | integer | NOT NULL, 1~99                                                                                      |
| `line_total_amount` | bigint  | NOT NULL, `= unit_price_amount * quantity`(CHECK)                                                   |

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
| `option_group_id`    | uuid    | NULL. 기록용. 외부 주문은 연결 규칙(⚠️ 미정) 전까지 NULL              |
| `option_group_name`  | text    | NOT NULL                                                              |
| `price_rule`         | text    | NOT NULL, `IN ('sum', 'max')`. 주문 시점 그룹 규칙(외부 주문은 `sum`) |
| `option_id`          | uuid    | NULL. 기록용. 외부 주문은 연결 규칙(⚠️ 미정) 전까지 NULL              |
| `name`               | text    | NOT NULL                                                              |
| `price_delta_amount` | bigint  | NOT NULL, ≥ 0                                                         |
| `quantity`           | integer | NOT NULL, ≥ 1                                                         |

- `UNIQUE (order_item_id, position)`, `UNIQUE (order_item_id, option_id)`(같은 옵션은 수량으로, 계약 규칙. NULL끼리는 겹쳐도 되므로 연결 안 된 외부 옵션은 막지 않는다).
- 금액 계산(`sum`/`max`)은 Domain이 하고 결과는 `order_items.unit_price_amount`에 저장한다. 이 표는 무엇을 골랐는지 다시 보여 주는 근거다.

## 6. 콜신저 주문목록과 비교해 더한 칸 (2026-12-16)

참고 매장이 지금 쓰는 콜신저 주문목록 화면(칸 구조만 봄, 손님 정보는 옮기지 않음)과 비교해, 매장이 매일 보는 칸 중 빠진 것을 더했다. 메뉴·옵션(콜신저는 "메뉴, ㄴ옵션" 글자 한 줄)·시각·합계·플랫폼 구분은 이미 맞았다. 계약 API 형식은 구현 PR에서 이 칸들에 맞춰 고친다.

| 콜신저 칸                  | 우리 설계                                                                                              | 남은 결정                                                                                                                        |
| -------------------------- | ------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------- |
| 순서                       | `orders.order_no`: 영업일별 1부터. 주문 저장 트랜잭션에서 매장·영업일 단위로 잠그고 다음 번호를 붙인다 | 번호 형식(배달·홀 따로 셀지)                                                                                                     |
| 배달/매장 필터, "홀 2"     | `fulfillment_type`, `table_label`                                                                      |                                                                                                                                  |
| 상품명 안의 할인·배달팁    | `order_adjustments` 표(아래). 합계 = 항목 합 + 더하는 조정 − 할인                                      | ⚠️ 플랫폼 수수료·정산은 손님 합계가 아니라 여기 두지 않음                                                                        |
| 결제방식/수금, 미수 필터   | `payment_method`, `payment_status`, `paid_at`. 기록만 하고 카드 결제 연동은 아님                       | ⚠️ 값 목록, 누가 수금을 표시하는지, 영수증과의 관계([D05](../decisions/open-questions.md)·[D11](../decisions/open-questions.md)) |
| 메모(가게·라이더·수저포크) | `store_request`, `rider_request`, `utensils_needed`, 직원용 `memo`                                     | ⚠️ POS 제안값으로 요청사항 각 500자, 직원 메모 200자를 검증                                                                      |
| 주문자명·전화번호·배송지   | `order_contacts` 표(아래)로 분리                                                                       | ⚠️ 보존 기간·가리기·접근 권한([D09](../decisions/open-questions.md))                                                             |
| 담당자                     | 이번에 두지 않음                                                                                       | 배달 기사·직원 배정은 배달 관리 기능 때                                                                                          |
| 대기중·미회수 필터         | 주문 상태는 늘리지 않음                                                                                | 상태·전이는 [D02](../decisions/open-questions.md)                                                                                |

### order_adjustments (할인·배달팁 등)

| 칸         | 타입    | 제약                                                                      |
| ---------- | ------- | ------------------------------------------------------------------------- |
| `id`       | uuid    | PK                                                                        |
| `store_id` | uuid    | NOT NULL                                                                  |
| `order_id` | uuid    | NOT NULL. `(store_id, order_id) → orders (store_id, id)`                  |
| `position` | integer | NOT NULL, ≥ 1                                                             |
| `kind`     | text    | NOT NULL, `IN ('discount', 'delivery_fee', 'packaging_fee', 'other_fee')` |
| `name`     | text    | NOT NULL, 1~40자. 예: "포장할인", "배달팁"                                |
| `amount`   | bigint  | NOT NULL, ≥ 0. 부호는 `kind`가 정한다(`discount`는 빼고 나머지는 더함)    |

- `UNIQUE (store_id, id)`, `UNIQUE (order_id, position)`. 금액은 ADR-005대로 0 이상 정수로 두고 빼기·더하기는 종류로 나눈다.
- 할인 계산은 TDD 필수 영역이다. 합계가 0 미만이 되는 할인은 거부한다(`total_amount ≥ 0`).

### order_contacts (손님 연락처·배송지, 개인정보)

| 칸               | 타입        | 제약                                               |
| ---------------- | ----------- | -------------------------------------------------- |
| `order_id`       | uuid        | PK. `(store_id, order_id) → orders (store_id, id)` |
| `store_id`       | uuid        | NOT NULL                                           |
| `customer_name`  | text        | NULL                                               |
| `phone`          | text        | NULL. 플랫폼 주문은 보통 안심번호                  |
| `address`        | text        | NULL                                               |
| `address_detail` | text        | NULL                                               |
| `created_at`     | timestamptz | NOT NULL                                           |

- 주문 표와 나눠 둔 이유: 개인정보만 따로 권한을 좁히고, 보존 기간이 지나면 이 표만 지우거나 가릴 수 있게 하려는 것이다.
- 이 표의 값은 감사 기록 입력 해시 외에 로그·이벤트(`orders.order.placed`) payload·AI 문맥에 넣지 않는다. 화면 목록은 필요한 칸만 가려서 보여 준다.
- ⚠️ 보존 기간, 암호화·가리기, 누가 볼 수 있는지는 [D09](../decisions/open-questions.md)에서 정한다. 그 전에는 개발 DB에 가짜 값만 넣는다. 손님 단골 관리(콜신저 "회원관리")는 이 표와 별개의 기능이다.

## 5. DB-01 검증과 재실행

- [`fixtures/seed/pizzanews-menu.json`](../../fixtures/seed/README.md)의 `menu_groups`·`menu_items`·`option_groups`(+`options`)·`option_group_ids`가 위 catalog 테이블 다섯 개에 그대로 들어가도록 칸 이름을 맞췄다(`price` → `price_amount`, `price_delta` → `price_delta_amount`, 연결 순서 → `sort_order`).

### 로컬 검사

1. [개발 환경](../development.md#local-database-docker)을 준비하고 `./kino db test`를 실행한다. 전용 `kino_test`를 다시 만들고 기존 Alembic head를 적용한다. 개발 DB 초기화는 필요 없다.
2. [통합 테스트](../../tests/db01/test_menu_orders_schema.py)의 모듈 fixture가 가짜 매장 두 곳과 [검증용 DDL](../../tests/db01/schema.sql)의 `db01_catalog`·`db01_orders` 스키마를 만든다. 기존 스키마가 있으면 시작에 실패한다. 매장 문맥은 테스트가 직접 설정하며 업무 SQL은 제한 계정 `kino_app`으로 실행한다. D09가 미정인 연락처 표에는 앱 권한을 부여하지 않는다.
3. 사례마다 연결을 닫아 테스트 데이터를 롤백한다. 모듈 종료 시 전용 스키마와 생성한 두 매장만 정리한다. 강제 종료 후 스키마가 남으면 `pytest` 직접 실행을 멈추고 `./kino db test`로 전용 DB를 다시 만든다.

| 검증 대상        | 확인 방법                                                                                                                                                                                                                                                  |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 기존 메뉴 시드   | 그룹·메뉴·옵션·연결을 넣고 행 수와 금액, 메뉴별 옵션 그룹 순서를 시드 원본과 대조한다.                                                                                                                                                                     |
| 매장 경계        | 테이블 10개의 RLS 정책을 검사하고 앱 권한이 있는 7개에서 다른 매장의 행을 조회하거나 삽입할 수 없는지 확인한다. 매장 B에서 A의 메뉴 그룹·옵션 그룹·주문을 연결하면 복합 외래 키가 거부한다. 같은 연결에서 문맥을 비우거나 바꾸면 A의 주문이 보이지 않는다. |
| 주문 번호와 금액 | 같은 매장·영업일의 중복 번호는 거부하고 다른 매장이나 다음 영업일에는 허용한다. 수량 0·100, 음수 기본가, 틀린 줄 합계도 거부한다.                                                                                                                          |
| 시간과 인덱스    | 한국 시간 01:30과 미리 계산해 입력한 전날 영업일을 함께 보존한다. 소량 시드에서 순차 스캔을 억제해 장부 인덱스의 정렬 지원을 검사하고 미수 부분 인덱스의 조건을 확인한다.                                                                                  |

이 검사는 PostgreSQL 17의 [행 보안](https://www.postgresql.org/docs/17/ddl-rowsecurity.html)과 [인덱스 정렬](https://www.postgresql.org/docs/17/indexes-ordering.html)을 이용한다. 결제 상태와 수금 시각·방식 간 정합성(D05·D11), 마감 시각에 따른 영업일 계산, 옵션을 합친 단가와 조정 전후의 주문 합계 계산, 실제 부하 성능, 동시 주문 번호 발급, 메뉴 변경 중 견적 확정, 매장 소속 인증 경로와 실제 결제는 검증 범위 밖이다. 제품 테이블 도입 시 해당 migration과 저장소 테스트에서 이 사례를 이어받는다.
