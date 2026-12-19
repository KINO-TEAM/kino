---
name: kino-frontend-change
description: POS GUI·KDS 등 웹 화면을 추가하거나 바꿀 때 사용한다.
---

1. 사용자 기능 요청과 [제품 범위](../../../docs/product.md)를 확인한다. 기존 apps/web의 React·TypeScript, Vite, Vitest와 [ADR-007](../../../docs/decisions/ADR-007-ui-library-font.md)의 화면 부품·글꼴을 사용한다.
2. 필요한 API 계약을 먼저 확인한다. 없으면 contract-change Skill로 계약부터 만든다. 화면용 임시 API나 샘플 데이터 API를 만들지 않는다.
3. [ADR-013](../../../docs/decisions/ADR-013-python-api-contracts.md)에 따라 Python 계약 모델 → OpenAPI → TypeScript 경로를 사용한다. 기반 PR 4 병합 후 메뉴·주문 타입이 준비되면 기존 POS 수기 타입은 별도 PR에서 전환한다. 생성된 타입은 `packages/api-client`에서 가져오며 수기 편집하거나 중복 정의하지 않는다.
4. 색·글꼴·간격·터치 크기·상태 표시는 [ui-style](../ui-style/SKILL.md)을 따른다. 핵심 업무 화면은 AI 없이 동작해야 한다. AI 기능 장애가 주문·주방 흐름을 막지 않게 분리한다.
5. 서버 결과를 화면에서 추측하지 않는다. 외부 결제·취소 결과가 불명이면 "확인 필요"로 표시하고, 영수증 표시가 결제 성공을 뜻하지 않게 한다.
6. KDS 등 실시간 화면은 알림을 힌트로 보고 API 재조회로 최신 상태를 맞춘다. 전송 방식은 D07이 미결정이면 질문한다.
7. 쓰기 요청은 멱등 키를 보내고 재시도·중복 클릭을 처리한다. 권한 판단을 화면에만 두지 않는다.
8. 타입 검사·컴포넌트 테스트를 추가하고 기존 `./kino check`와 CI에서 통과를 확인한다. fixture에는 실매장 데이터를 쓰지 않는다. 그 뒤 verify-change를 따른다.
