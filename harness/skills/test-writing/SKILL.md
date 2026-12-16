---
name: kino-test-writing
description: 제품 코드에 테스트를 새로 쓰거나 기존 테스트를 고칠 때 사용한다. 어떤 테스트를 어디에 어떻게 둘지 정한다.
---

1. 구현 전에 실패하는 테스트부터 쓴다. 절차는 [test-driven-development](../vendor/superpowers/test-driven-development/SKILL.md)를 따르되 이 Skill과 다르면 이 Skill이 우선한다. 버그 수정은 버그를 재현하는 테스트가 먼저다.
2. 계층을 나눈다.
   - Domain 단위 테스트: 프레임워크·DB 없이 순수 규칙만 검사한다. 다른 모듈은 `public` 계약의 fake로 대신하고, 다른 모듈의 Repository를 mock하지 않는다.
   - Application/통합 테스트: 트랜잭션·제약·매장 격리는 mock이나 SQLite가 아닌 로컬 Docker PostgreSQL(`./kino db`)에서 검사한다.
   - 계약 테스트: 같은 업무를 REST와 MCP로 호출해 결과·오류가 같은지 확인한다(contract-change, mcp-tool-change).
   - 화면 테스트: Playwright로 로컬 개발 서버만 대상으로 한다(frontend-change).
3. 매장 소속 데이터를 다루는 테스트는 처음부터 매장 둘(A, B)로 fixture를 만든다. 격리 항목은 tenant-isolation-check를 따른다.
4. 금액·수량·단위 환산·상태 전이처럼 입력 범위가 넓은 규칙은 예시 몇 개 대신 속성 기반 테스트(Hypothesis)를 검토한다([property-testing](../property-testing/SKILL.md)).
5. 미결정 정책(D02 주문 수정·취소, D03 재고 차감 등)은 정답을 정하는 테스트를 만들지 않는다. 필요하면 질문하고, 결정 전에는 그 정책을 가정한 테스트를 만들지 않는다.
6. 테스트는 시간·난수·외부 네트워크에 기대지 않는다. 시계와 ID 생성기는 주입한다. 외부 플랫폼은 Mock Adapter로 대신한다(adapter-change).
7. 테스트 이름은 "무엇을 하면 어떻게 된다"가 드러나게 쓰고, 한 테스트는 한 가지 행동만 검사한다.
8. 실패를 봐야 의미가 있다. 새 테스트가 구현 전에 실제로 실패했는지 확인하고 verify-change로 마무리한다.
