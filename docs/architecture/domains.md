# Domain ownership

| Module       | Owns                                                 | Does not own        |
| ------------ | ---------------------------------------------------- | ------------------- |
| access       | 매장·사용자·소속·역할·권한·영업일 마감               | 외부 인증 비밀번호  |
| catalog      | 메뉴·옵션·가격·판매 상태                             | 레시피 소비량       |
| orders       | 주문·항목 스냅샷·주문 이력                           | 조리·재고·결제 확정 |
| kitchen      | 티켓·조리 상태·중단 확인·타이머·준비 통지 의도       | 주문 금액           |
| inventory    | 식자재·단위·레시피 버전·예약·재고 원장               | 메뉴 가격           |
| operations   | 실행·승인·일정·기억·실행 이력·선별 관찰과 정정       | 각 업무 규칙        |
| integrations | 외부 ID 매핑·수신 이력·외부 전송 시도와 응답·Adapter | 내부 주문 정책      |

각 모듈은 소유 데이터만 수정한다. 다른 모듈의 ORM/Repository 직접 접근 금지. 핵심 불변식에는 공유 DB 트랜잭션을 허용한다. 주문 생성은 [ADR-015](../decisions/ADR-015-order-transaction.md)에 따라 메뉴 확인과 주문 저장을 함께 처리한다. 나머지 범위는 [D13](../decisions/open-questions.md)에 남긴다. 모듈마다 DB 스키마를 나눈다([ADR-008](../decisions/ADR-008-access-and-store-isolation.md)). catalog·orders 테이블 설계 초안은 [메뉴·주문 DB 설계](menu-orders-schema-draft.md).

매장 소속 데이터는 store_id, 매장 간 참조에는 가능한 경우 복합 키를 사용한다. 주문 항목은 당시 메뉴·가격·옵션 스냅샷을 보존한다. 재고 이동은 원장과 보정 기록으로 추적하고 레시피 버전을 기록한다. 금액·수량은 정밀도·통화·단위를 명시한다. ID·금액·시각 형식은 [ADR-005](../decisions/ADR-005-id-money-time.md)를 따른다(UUIDv7, 정수 원 + KRW, 서버 시각 `timestamptz` + 한국 시간 생성 칸 `*_kst`).

영수증은 확정 주문/결제 확인 정보의 표현이며 프린터 Adapter는 별도 경계다. 영수증이 카드 결제 성공을 만들어내지 않는다. 발급·재발급 이력 소유 모듈은 범위 확인 후 결정한다.

도메인 독립 테스트에는 다른 모듈의 공개 계약 fake를 사용한다. 실제 트랜잭션·매장 격리는 PostgreSQL 통합 테스트에서 검증한다.
