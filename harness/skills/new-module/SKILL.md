---
name: kino-new-module
description: Business Core에 도메인 모듈을 처음 만들거나 새 모듈을 추가할 때 사용한다.
---

1. 사용자 기능 요청이 있는지 확인한다. 요청 없이 모듈 뼈대나 빈 폴더를 만들지 않는다.
2. [도메인](../../../docs/architecture/domains.md)에서 소유 데이터와 "소유하지 않는 것"을 확인한다. 기존 7개 모듈에 맞지 않으면 새 모듈 추가가 설계 변경임을 알리고 승인을 받는다.
3. 새 모듈이면 domains.md 표와 [architecture-rules.json](../../architecture-rules.json)의 `modules`를 같은 PR에서 갱신한다.
4. `packages/business-core/src/restaurant/<module>/`에 첫 기능에 필요한 파일만 만든다. 외부 진입은 `public.py`, Domain은 프레임워크·ORM·LLM SDK·자기 모듈 바깥 계층을 import하지 않는다.
5. 다른 모듈은 `public`·`workflows`·`shared`로만 접근한다. 교차 모듈 트랜잭션은 `workflows`에서만 조정한다.
6. 관련 미결정 항목(예: 주문 D02, 재고 D03)이 있으면 질문하고 정책을 추측해 구현하지 않는다.
7. 다른 모듈은 공개 계약 fake로 테스트한다. 계약·DB가 생기면 [계약 변경](../contract-change/SKILL.md)과 [DB 변경](../kino-db-migration/SKILL.md)을 함께 따른다.
8. ./kino check와 금지 import를 넣은 위반 fixture가 실패하는지 확인한다(verify-change).
