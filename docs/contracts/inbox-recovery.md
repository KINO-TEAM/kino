# 합성 외부 주문 수신함 재시작

`PracticeInbox.restart()`는 같은 프로세스 안에서 합성 수신 기록을 새 인스턴스로 넘긴다. 잠금 안에서 매장, 채널과 외부 번호, 버전, 주문 스냅샷, `operation`, 확정한 주문 UUID를 보존하고 이전 인스턴스의 수신을 중지한다. 이미 중지했거나 인계를 마친 인스턴스에서 다시 호출하면 `RuntimeError`가 발생한다.

- 같은 채널과 외부 번호를 다른 매장이 보내면 기존대로 `SCOPE`로 거부한다. 같은 매장에서도 오래된 입력은 `STALE`, 버전이나 내용이 달라진 입력은 `CONFLICT`로 처리한다.
- 동일한 입력을 다시 받으면 확정한 UUID를 반환한다. 응답 유실이나 인계 시점에 진행 중이던 호출로 결과가 불확실하면 기존 매장과 `operation`으로 `lookup`만 호출한다. 확인할 수 없으면 `UNKNOWN`을 유지한다.
- 이전 인스턴스에 늦게 도착한 응답은 `STOPPED`로 처리하고 매핑을 변경하지 않는다. 생성·조회 결과가 다른 매장 또는 다른 외부 참조에 이미 연결된 UUID이면 `CONFLICT`로 거부하고 기존 연결을 보존한다.

검증 범위는 모의 주문 서비스와 메모리 인계까지다. 프로세스 종료 후 복구, DB 영속성·격리, 실제 플랫폼 연동은 검증하지 않는다. 매장·채널·고유 ID로 식별한다. 선택 표시번호 display_number는 비교에서 빼며 고유 ID가 없으면 REVIEW로 돌려보내고 주문을 만들지 않는다. 실제 채널의 고유 ID 검증과 D13 적용은 별도다.

주문 UUID는 마이그레이션 42c716727c9d의 orders 기본키로 전체에서 고유하다. 매장별 영업일 주문 번호와 구분한다. 다른 매장의 UUID를 응답한 잘못된 합성 주문 포트는 충돌로 처리하고 기존 매핑을 공개하지 않는다.

## 원주문 대조

[EXT-02 합성 수신 구현](../../packages/business-core/src/restaurant/integrations/public.py) · [수신 재시도 및 원주문 충돌 시험](../../packages/business-core/tests/integrations/test_inbox.py) · [#254](https://github.com/KINO-TEAM/kino/pull/254)

합성 수신함은 수동 접수나 전표에서 확인한 주문 UUID를 `reconcile(store, channel, external_id, original_order_id)`로 대조한다. 같은 매장·채널·외부 번호의 확정 연결과 주문 원장 조회가 모두 맞아야 한다. `receive`에 원주문 ID를 함께 준 재수신도 기존 기록을 대조한다. 확인되지 않은 연결을 새로 만들거나 자동으로 고치지 않는다.

[ADR-035 Q16~18](../decisions/ADR-035-store-actions.md)에서 매장·플랫폼·고유 ID를 승인했다. 외부 채널의 고유 ID 증명과 D13 운영 반영은 별도다.
