# Product scope

## Confirmed by user

- 2명, AI Coding Agent 기반 협업, GitHub 공동 관리. 팀원 운영 음식점에서 최초 검증.
- 목적: 재고·주문·메뉴 등 반복 업무와 관리 부담 감소. 장기적으로 매장 운영 최적화.
- 자체 POS GUI 개발 → 기존 POS와 함께 검증 → 검증 기준 충족 후 대체.
- POS GUI는 AI 없이 핵심 업무를 수행할 수 있어야 한다.
- 영수증 생성 포함. 실제 카드 결제 연동을 포함한다는 뜻은 아니다.
- 리뷰 관리는 추후 기능이며 초기 MVP 제외.

## MVP

매장/사용자, 메뉴, 주문 생성/상태, KDS, 기초 재고/레시피, AI 채팅/Tool Calling, 정기 업무, 매장 기억/실행 이력, Mock 외부 주문 Adapter, POS GUI, 영수증 생성.

## Excluded initially

실제 카드 결제 연동, 권한 없는 배달 플랫폼 연동, 리뷰 자동화, 범용 Computer Use, 완전한 오프라인 동기화, Knowledge Graph/Ontology/GraphRAG, 대규모 마이크로서비스, 자체 LLM, 고도 수익 최적화.

## Long-term; not independent services yet

Workflow Discovery(실행 이력), Store Memory(출처·확인 상태), Adaptive Recipe(버전별 실측/추정), Cross-Platform Action(Adapter·부분 실패), Cost Optimization(사용량·비용·규칙 전환).

## Pending

승인 정책은 구현하면서 논의한다. 영수증 항목/종이 출력/프린터, 재고 차감/취소 규칙, 첫 현장 검증 업무와 POS 대체 기준은 [미결정 목록](decisions/open-questions.md)에서 관리한다.
