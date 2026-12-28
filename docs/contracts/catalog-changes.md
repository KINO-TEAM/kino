# KINO 카탈로그 가격·품절 변경 v1

[ADR-033 4번](../decisions/ADR-033-store-policies.md) 기준이다. [요청·응답 모델](../../packages/contracts/src/kino_contracts/catalog_changes.py)과 [Core 진입점](../../packages/business-core/src/restaurant/catalog/service/apply_changes.py)을 함께 사용한다. 기존 메뉴 생성·조회와 POS 연습용 PATCH 계약은 유지한다.

## 앱 연결

기본 앱에는 경로가 없다. `create_app`에 `catalog_policy`를 주입하면 아래처럼 [라우터 팩토리](../../apps/core-api/src/core_api/rest/catalog_changes.py)를 등록한다. 인증 토큰 검증기와 기존 `input_hasher` 설정도 필요하다.

```python
from core_api.rest.catalog_changes import create_catalog_changes_router

app.include_router(create_catalog_changes_router(catalog_policy))
```

`restaurant.catalog.public.CatalogPolicy`의 세 함수는 신뢰하는 서버에서 주입한다. 트랜잭션 중에도 호출하므로 외부 통신이나 별도 트랜잭션, 증빙 소비 같은 부작용이 없어야 한다.

- `is_manager(store_id, actor_id)`가 현재 관리자임을 확인해야 한다. Core는 매번 `StoreAccess`에서 소속과 `MENU_WRITE`도 확인한다. 직원 권한을 승격하지 않는다.
- `variant(store_id, item_id)`는 같은 매장 메뉴 행의 `CatalogVariant(store_id, item_id, kind, channel, size)`를 돌려준다. 현재 테이블에는 종류·채널·사이즈 열이 없다. 가격이 독립적인 메뉴 행 하나에 확인된 조합 하나만 연결한다. 하나의 행을 여러 독립 가격으로 해석하거나 메뉴 이름으로 추정하지 않는다. 미확인 매핑은 `None`을 돌려준다.
- `owner_approval(store_id, actor_id, approval_id)`는 점주 PIN 확인을 마친 유효한 건의 `PriceApproval`만 돌려준다. 인증 시 확인한 견적 전체를 `PriceApproval.digest(plan, input_hasher)`로 업무명과 함께 해시해 증빙에 고정한다. 실행 요청에서 승인 해시를 새로 만들어 증빙으로 돌려주면 안 된다. 실행 시 ID·매장·행위자·해시와 시간대가 있는 만료 시각을 다시 대조한다. 원문 PIN과 사용자 지정 권한 값은 요청·감사·결과에 포함하지 않는다.

기존 [카탈로그 이행](../../migrations/versions/20261219_d8b6821ac353_create_catalog.py)은 `kino_app`에 SELECT와 INSERT만 허용한다. 견적은 조회로 동작한다. 반영에는 RLS가 활성화된 제한 역할과 `catalog.menu_items`의 `price_amount`, `sale_status`, `version`, `updated_at` 열 수정 권한이 모두 필요하다. 별도 승인 전에는 503으로 차단한다. 이 경로는 권한과 스키마를 바꾸지 않는다.

## 호출 순서

모든 경로 앞에 `/v1/stores/{store_id}/catalog`를 붙이고 Bearer 인증을 사용한다.

| POST 경로                     | 입력                                                                    | 성공 응답               |
| ----------------------------- | ----------------------------------------------------------------------- | ----------------------- |
| `/menu-items/{item_id}/quote` | 바꿀 `new_price` 또는 `new_sale_status`                                 | 200 CatalogPlan         |
| `/pizza-prices/quote`         | 중복 없는 `menu_item_ids`와 양의 KRW Money `increase`                   | 200 CatalogPlan         |
| `/changes`                    | 확인한 `plan`과 가격 변경 시 `approval_id`, 헤더 `Idempotency-Key` 하나 | 200 CatalogChangeResult |

단건 견적의 `increase`는 null이다. 품절·판매 재개만 바꾸면 가격을 유지하며 채널과 사이즈는 null이고 PIN 증빙은 받지 않는다. 일괄 인상은 명시한 피자 본품만 허용한다. 세트·사이드·토핑·미확인 품목이 하나라도 섞이면 전체를 거절한다. 서버가 지정한 채널과 사이즈, 매장, 대상 ID, 현재 개정, 전후 가격과 판매 상태를 표시하고 확인한 견적을 그대로 반영 요청에 넣는다.

반영 시 ID 순서로 행을 잠그고 모든 대상을 다시 계산한다. UPDATE에도 매장·ID·개정·현재가·판매 상태를 조건으로 넣는다. 하나라도 달라지면 전체 변경을 취소한다. 성공하면 행마다 `new_version`이 1 증가한다. KINO 결과는 `kino_status=applied`, 외부 채널은 `external_status=unconfirmed`로 구분한다. 외부 쓰기나 발송은 없다. 주문 스냅샷과 옵션을 수정하지 않으므로 기존 접수 단가는 유지되고 이후 주문 견적은 현재 메뉴를 조회한다.

## 실패와 재시도

- 인증 실패 401, 관리자·가격 승인 거부 403, 매장 미소속·메뉴 누락 404, 이전 값 또는 개정 충돌 412, 견적 대조 실패 412, 잘못된 입력·혼합 대상 422다. 해시 또는 DB 수정 권한 설정이 없으면 반영은 503이다.
- `run_write`가 매장·행위자·`catalog.change.apply`·키로 요청을 구분한다. 승인 ID를 포함한 입력에 키를 묶고 업무 거절 시 키와 해시만 보존한다. 성공 결과와 감사 기록을 같은 트랜잭션으로 저장한다. 단건 감사 대상은 메뉴 ID, 일괄은 승인 ID다. [ADR-010](../decisions/ADR-010-shared-writes.md)의 보존 기준을 따른다.
- 키 누락·중복은 400, 같은 키의 다른 입력은 422다. 결과가 불명확하거나 409 진행 중이면 같은 입력과 같은 키로만 확인한다. 성공 재생은 `Idempotent-Replayed: true`다. 만료·재생 불가 시 새 요청을 만들기 전에 메뉴와 승인 내역을 대조한다.

[PostgreSQL 통합 테스트](../../apps/core-api/tests/test_catalog_changes_integration.py)는 로컬 전용이다. 기존 제한 역할에서 견적·격리·거부·키 충돌을 검사하고, UPDATE 권한이 이미 준비된 경우에만 실제 반영·동시성·감사·기존 접수 금액 보존을 검사한다.

## 판매 재개와 채널별 결과 대조

[ADR-035 Q6~9](../decisions/ADR-035-store-actions.md)의 매장 내 판단은 `CatalogChanges`에서 처리한다. 아래 세 메서드는 인증된 호스트가 호출하며 공개 REST 경로나 권한을 추가하지 않는다. 현재 매장 관리자 확인과 메뉴 쓰기 권한이 모두 필요하다.

- `plan_reopening`은 해당 매장에 품절로 확정된 품목 개정을 기준으로 직접 해제, 오늘 영업 종료, 지정 시각 중 하나를 선택한다. 오늘의 종료는 매장의 한국 시간 마감 경계를 사용한다.
- `reopening_quote`는 기한이 도래하고 동일한 매장·품목·개정의 품절이 유지될 때만 판매 재개 견적을 반환한다. 영속 보관·알림은 호스트 영역이고 실제 변경에는 별도 확인과 기존 승인 경로가 필요하다.
- `channel_actions`는 성공을 유지하고 확정 실패만 재시도 대상으로 둔다. 미확인 또는 개정·판매처·크기 불일치는 재조회, 미지원은 직접 처리 대상으로 돌린다. 대상 중 하나라도 다른 매장이거나 존재하지 않으면 전체 조회를 거절한다. 다른 매장에서 나온 결과도 사용할 수 없다. 이 호출로 외부 채널에 전송하지 않는다.

연습용 품절 기한은 지정된 연습 매장 화면에서만 유지된다. 새로고침 뒤에는 기한을 미확인으로 표시한다. 부분 재견적은 해당 판매처·크기 범위만 포함하며 직전 비교 대상은 바로 앞 요청에서 견적을 받은 항목이다.

## 영업 시작 품절 안내

[ADR-036 3번](../decisions/ADR-036-store-followup.md)에 따라 `opening_stock()`은 관리자 확인과 매장 메뉴 권한을 거쳐 해당 매장의 품절 품목과 버전을 조회한다. `opening_quotes(selected)`는 선택받은 품목을 한 번에 다시 읽어 하나라도 다른 매장·누락·중복·개정 변경·판매 중이면 판매 재개 견적 전체를 거절한다. 모두 일치하면 선택 순서대로 기존 단건 견적을 반환한다. 기한이 없는 품절도 점주가 직접 확인할 수 있다. 실제 적용은 별도로 승인하고 기존 쓰기 경로에서 다시 검사한다.

연습 매장은 업무 홈을 열거나 한국 시간 영업일 경계를 지날 때 남은 품절 건수를 안내한다. 목록에서 메뉴와 분류를 대조한 뒤 선택한 개수의 판매 재개 버튼을 눌러야 연습 메뉴가 바뀐다. 쓰기 전 전체 선택을 대조하고 개정별로 순서대로 반영한다. 중간에 실패하면 이후 처리를 중지하고 현재 목록을 조회한다. 이미 성공한 건을 되돌리거나 불명 건을 자동으로 다시 보내지 않는다. 등록 매장에 연습용 변경 버튼을 노출하지 않는다.
