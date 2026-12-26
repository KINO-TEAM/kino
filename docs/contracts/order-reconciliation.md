# 합성 주문의 개정·승인·수금 대조

## 최초 접수 복구

`recover_order`는 매장·작업자·업무·키와 만료 시각, 입력 해시를 확인한다. 승인 영수증이 제공하는 주문 결과는 UUID뿐이다. 최초 가격과 옵션의 정본은 판매 이력 v1이다. 현재 주문이 v1이면 그대로 읽고, 수정 후에는 `sale-history`의 v1을 읽는다. 접수 입력과 메뉴·옵션 ID 및 각 수량을 줄 순서대로 대조한다. 입력 해시가 다르면 `KeyReused`, 원본이 없거나 입력과 일치하지 않으면 `ResultUnavailable`로 거절한다. 현재 카탈로그로 최초 가격을 다시 계산하지 않는다.

## 조리 전 수정

- 실제 변경이 있는 `preview_edit`만 기존 견적 사전을 반환한다. 추가 없이 모든 줄의 수량을 그대로 두면 미리보기와 수정 모두 `UNCHANGED_EDIT`으로 거절한다. 단순 조회는 저장된 주문을 읽는다. 승인 어댑터는 `prepare_edit` 또는 `preview_change`로 얻은 `EditPreview`의 원본 개정(`before`), 변경 후 품목·옵션·금액(`after`), 추가 순서별 카탈로그 버전(`catalog_versions`)을 대조한다. 기존 수량은 원가격을 유지하고 추가·교체분만 현재가를 적용한다.
- 수정 시 `approved_edit(actor, command, preview)`가 정확히 `True`를 반환해야 한다. 합성 어댑터는 `edit_approvals`에서 매장·작업자·명령별 승인본을 조회한다. 합계가 같아도 승인이 필요하다. 어댑터가 없거나 승인본이 다르면 `APPROVAL`, 추가 품목의 버전이 없거나 양의 정수가 아니면 `UNKNOWN_CATALOG_VERSION`으로 거절한다.
- 견적은 옵션을 반영한 단가(`unit_price`), 줄별 금액(`line_total`), 품목 합계(`items_total`), 최종 합계(`total`)를 제공한다. `Edit.confirmed`는 변경 후 `total.amount`와 같은 원 단위 정수다. 합계가 바뀌거나 이 필드를 지정하면 점주 권한과 금액 일치가 필요하다(`RECONFIRM`). 합계가 같으면 기존 호출자는 이 필드를 생략할 수 있다. 명령 버전·금액의 타입 오류는 `INVALID_EDIT`, 주문 개정 충돌은 `VERSION_CONFLICT`다.
- 기존 저장소에 주방·수금 조회가 없으면 각각 `KITCHEN`·`UNKNOWN_LEDGER`로 보류한다. 같은 키·같은 명령의 성공 응답은 승인 어댑터 없이 재전송할 수 있다. 권한이나 응답의 매장·주문·다음 개정이 맞지 않으면 `PermissionDeniedError`, 저장된 합계가 `confirmed`와 다르면 `INVALID_RECEIPT`로 거절한다.

수금과 정정은 주문 이력에 연결해 중복 반영을 막는다. 취소 이력과 수금 이력이 일치하지 않으면 새 작업을 진행하지 않는다. 채널별 가격 변경에서 결과가 불확실한 항목은 성공으로 합산하지 않는다.

주문·카탈로그·워크플로 테스트의 합성 권한과 승인 대역을 사용한다. 실제 PIN, 결제사 호출, 운영 DB와 플랫폼 가격 적용은 다루지 않는다.

## 수금 입력과 이전 기록 호환

이 계약은 프로세스 내부 합성 서비스에만 적용한다. HTTP·MCP나 생성된 POS 타입에 필드를 추가하지 않는다.

1. `read_collection(ctx, session, order)`과 `collection_ledger`는 같은 매장의 `ORDER_READ` 권한으로 원장을 읽는다. 기존 호출자는 직접 `Ledger`를 만들지 말고 이 조회 결과를 사용한다. 기존 `order_day`, `daily`, `outstanding`에 주문 총액 `total`(Money), 원장 개정 `version`, 앱 선결제 여부 `prepaid`가 필수로 추가됐다. `status`는 선결제면 `app_prepaid`, 일별 수금이 없으면 `unpaid`, 잔액이 남으면 `partial`, 잔액이 없으면 `confirmed`다.
2. `confirm_collection`은 `ORDER_CREATE`와 매장별 수금 허용 역할·작업자 확인을 모두 요구한다. 신규 수금과 정정 시 사용자가 확인한 주문 총액을 `Confirmation.displayed_total`에 Money로 넣고 수금액은 `amount`로 별도 전달한다. 총액을 생략하거나 타입이 다르면 `INVALID_INPUT`, 개정이 다르면 `VERSION_CONFLICT`, 표시 총액 불일치 또는 수금액 합계 초과는 `AMOUNT_MISMATCH`다. 과거 기록에 표시 총액이 없어도 조회할 수 있다. 이전 쓰기 요청에 현재 금액을 자동으로 채우지 않는다. 다시 조회하고 사용자 확인을 받는다.
3. 같은 키로 다른 명령을 보내면 `KeyReused`다. 성공 응답 재전송은 다음 개정, 표시 총액, 마지막 감사 작업자·명령 및 원장 항목을 다시 검사한다. 불일치는 `INVALID_RECEIPT`다. 이력에서 재구성한 최종 수금과 실제 항목이 다르면 `INVALID_LEDGER`다. 정정은 기존 참조의 수금액을 교체하고 감사 이력을 유지한다.

## 수정과 가격 반영 호출부 이행

- `preview_change(ctx, session, command)`는 합성 세션에서 `prepare_edit`을 호출해 승인용 견적을 만든다. 기존 편집 호출자는 추가할 항목의 정수 버전과 승인본을 함께 준비한다. `cancellation_counts(ctx, events)`는 `ORDER_READ`로 중복 취소를 제외하고 일자별 건수를 집계한다.
- 가격을 바꿀 때 저장소는 `approved_price(actor, current, command)`를 구현해 잠금 안에서 해당 변경의 승인을 확인한다. 누락하거나 승인하지 않으면 `APPROVAL`로 거절한다. `recover_prices(ctx, session, plan, key=...)`는 `MENU_WRITE`와 매장·작업자 범위를 확인한다. 배치 영수증 없이 현재 카탈로그만 보고 성공으로 판단하지 않는다. 원래 요청과 다르면 `KeyReused`, 결과가 없거나 범위가 맞지 않으면 `ResultUnavailable` 또는 권한 오류다. 한 번만 등장하며 예상 개정과 값이 일치한 항목이 `confirmed`, 나머지는 `unconfirmed`다.
- 저장소의 `edit_order`, `confirm_collection`, `preview_edit`, `collection_ledger` 직접 사용처를 대조했다. 업무 호출은 `workflows/order_changes.py`와 `fixtures/takeout.py`에 있고, 주문·전표 테스트는 조회·거절 경로도 다룬다. 포장 대역은 견적과 원장 총액을 명시해 이행했다. `apps/core-api/tests/test_edit_rehearsal.py`는 별도 HTTP 리허설로 이 쓰기 어댑터를 호출하지 않는다.
