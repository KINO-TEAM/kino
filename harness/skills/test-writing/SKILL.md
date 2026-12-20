---
name: kino-test-writing
description: 제품 코드에 테스트를 새로 쓰거나 기존 테스트를 고칠 때 사용한다. 어떤 테스트를 어디에 어떻게 둘지 정한다.
---

## TDD 필수 영역

틀리면 돈이나 데이터가 잘못되는 곳은 실패하는 테스트를 먼저 쓰고 구현한다.

| 영역                   | 테스트 먼저 쓸 것                                                                             |
| ---------------------- | --------------------------------------------------------------------------------------------- |
| 금액 계산              | 주문 합계, 옵션 가격, 할인, 부가세, 반올림·정밀도                                             |
| 주문·주방 상태 전이    | 허용 흐름과 막아야 할 흐름(ADR-017과 계약에 명시된 상태만)                                    |
| 재고 차감·복원         | 주문·취소 시 수량, 원장 합계(ADR-017 접수 예약·조리 시작 소비·취소 시점별 처리)               |
| 매장 격리              | 다른 매장 데이터 읽기·쓰기 거부([tenant-isolation-check](../tenant-isolation-check/SKILL.md)) |
| 멱등성                 | 같은 요청 두 번 → 한 번만 처리([idempotency-audit](../idempotency-audit/SKILL.md))            |
| 외부 주문 Adapter 변환 | 외부 형식 → 내부 형식, 누락·이상 값([adapter-change](../adapter-change/SKILL.md))             |
| 버그 수정              | 버그를 재현해 실패하는 테스트를 먼저                                                          |

TDD를 강제하지 않는 것: 화면 배치·디자인(눈으로 확인 후 주요 흐름만 Playwright), 방향을 찾는 실험·프로토타입(방향이 정해지면 테스트를 붙이고, 그 코드를 필수 영역에 넣기 전에 테스트를 채운다), 단순 조회 API, 설정 파일, 문서.

하네스 연결: `./kino check`는 코드가 있는 Core 모듈(`packages/business-core/src/restaurant/<module>/`)에 `packages/business-core/tests/<module>/test_*.py`가 하나도 없으면 실패한다(경로는 [architecture-rules.json](../../architecture-rules.json)의 `tdd`이고 pyproject.toml의 pytest `testpaths`·`pythonpath`에 등록돼 있다. 모듈 간 공용 값(예: 금액)은 `restaurant/shared/`, 테스트는 `tests/shared/`). 변경마다 테스트가 붙었는지는 리뷰가 본다(AGENTS.md Code Review Rules P1).

## 속성 기반 테스트

[Hypothesis](https://hypothesis.readthedocs.io/)로 검사할 때는 구현을 반복 계산하는 대신 직렬화 왕복, 원장 합계 보존, 중복 요청 결과 동일성처럼 확정된 성질을 먼저 적는다. 도메인에 맞는 전략으로 빈 목록·중복·경계값을 생성하고 소수 금액은 `Decimal`로 정해진 정밀도와 반올림을 지킨다. 상태 전이는 DB 없이 `RuleBasedStateMachine`과 `invariant`로 검사한다. `assume`이나 `filter`로 버리는 값이 많으면 전략을 좁힌다. 비싼 테스트만 `max_examples`를 조정한다. 실패하면 최소 반례를 검토해 실제 결함은 `@example`로 고정한다.

## 작성 규칙

1. 구현 전에 실패하는 테스트부터 쓴다. 절차는 [test-driven-development](../vendor/superpowers/test-driven-development/SKILL.md)를 따르되 적용 범위는 위 필수 영역이고, 이 Skill과 다르면 이 Skill이 우선한다. 버그 수정은 버그를 재현하는 테스트가 먼저다.
2. 계층을 나눈다.
   - Domain 단위 테스트: 프레임워크·DB 없이 순수 규칙만 검사한다. 다른 모듈은 `public` 계약의 fake로 대신하고, 다른 모듈의 Repository를 mock하지 않는다.
   - Application/통합 테스트: 트랜잭션·제약·매장 격리는 mock이나 SQLite가 아닌 로컬 Docker PostgreSQL(`./kino db`)에서 검사한다.
   - 계약 테스트: 같은 업무를 REST와 MCP로 호출해 결과·오류가 같은지 확인한다(contract-change, mcp-tool-change).
   - 화면 테스트: Playwright로 로컬 개발 서버만 대상으로 한다(frontend-change).
3. 매장 소속 데이터를 다루는 테스트는 처음부터 매장 둘(A, B)로 fixture를 만든다. 격리 항목은 tenant-isolation-check를 따른다.
4. 금액·수량·단위 환산·상태 전이처럼 입력 범위가 넓은 규칙은 예시 몇 개 대신 속성 기반 테스트(Hypothesis)를 검토한다.
5. 미결정 정책(D02 부분 취소·D03 단위 환산 등)은 정답을 정하는 테스트를 만들지 않는다. 필요하면 질문하고, 결정 전에는 그 정책을 가정한 테스트를 만들지 않는다.
6. 테스트는 시간·난수·외부 네트워크에 기대지 않는다. 시계와 ID 생성기는 주입한다. 외부 플랫폼은 Mock Adapter로 대신한다(adapter-change).
7. 테스트 이름은 "무엇을 하면 어떻게 된다"가 드러나게 쓰고, 한 테스트는 한 가지 행동만 검사한다.
8. 실패를 봐야 의미가 있다. 새 테스트가 구현 전에 실제로 실패했는지 확인하고 verify-change로 마무리한다.
