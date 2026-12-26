# 합성 주문의 개정·승인·수금 대조

## 최초 접수 복구

`recover_order`는 매장·작업자·업무·키와 만료 시각, 입력 해시를 확인한다. 승인 영수증이 제공하는 주문 결과는 UUID뿐이다. 최초 가격과 옵션의 정본은 판매 이력 v1이다. 현재 주문이 v1이면 그대로 읽고, 수정 후에는 `sale-history`의 v1을 읽는다. 접수 입력과 메뉴·옵션 ID 및 각 수량을 줄 순서대로 대조한다. 입력 해시가 다르면 `KeyReused`, 원본이 없거나 입력과 일치하지 않으면 `ResultUnavailable`로 거절한다. 현재 카탈로그로 최초 가격을 다시 계산하지 않는다.

## 조리 전 수정

- 기존 `preview_edit` 호출자는 같은 견적 사전을 받는다. 승인 어댑터는 `prepare_edit` 또는 `preview_change`로 얻은 `EditPreview`의 원본 개정(`before`), 변경 후 품목·옵션·금액(`after`), 추가 순서별 카탈로그 버전(`catalog_versions`)을 대조한다. 기존 수량은 원가격을 유지하고 추가·교체분만 현재가를 적용한다.
- 수정 시 `approved_edit(actor, command, preview)`가 정확히 `True`를 반환해야 한다. 합성 어댑터는 `edit_approvals`에서 매장·작업자·명령별 승인본을 조회한다. 합계가 같아도 승인이 필요하다. 어댑터가 없거나 승인본이 다르면 `APPROVAL`, 추가 품목의 버전이 없거나 양의 정수가 아니면 `UNKNOWN_CATALOG_VERSION`으로 거절한다.
- 견적은 옵션을 반영한 단가(`unit_price`), 줄별 금액(`line_total`), 품목 합계(`items_total`), 최종 합계(`total`)를 제공한다. `Edit.confirmed`는 변경 후 `total.amount`와 같은 원 단위 정수다. 합계가 바뀌거나 이 필드를 지정하면 점주 권한과 금액 일치가 필요하다(`RECONFIRM`). 합계가 같으면 기존 호출자는 이 필드를 생략할 수 있다. 명령 버전·금액의 타입 오류는 `INVALID_EDIT`, 주문 개정 충돌은 `VERSION_CONFLICT`다.
- 기존 저장소에 주방·수금 조회가 없으면 각각 `KITCHEN`·`UNKNOWN_LEDGER`로 보류한다. 같은 키·같은 명령의 성공 응답은 승인 어댑터 없이 재전송할 수 있다. 권한이나 응답의 매장·주문·다음 개정이 맞지 않으면 `PermissionDeniedError`, 저장된 합계가 `confirmed`와 다르면 `INVALID_RECEIPT`로 거절한다.

수금과 정정은 주문 이력에 연결해 중복 반영을 막는다. 취소 이력과 수금 이력이 일치하지 않으면 새 작업을 진행하지 않는다. 채널별 가격 변경에서 결과가 불확실한 항목은 성공으로 합산하지 않는다.

주문·카탈로그·워크플로 테스트의 합성 권한과 승인 대역을 사용한다. 실제 PIN, 결제사 호출, 운영 DB와 플랫폼 가격 적용은 다루지 않는다.
