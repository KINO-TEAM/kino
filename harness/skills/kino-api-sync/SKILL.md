---
name: kino-api-sync
description: 메뉴·주문 API 변경이나 Mock 교체 때 문서, FastAPI, 웹 타입과 응답 차이를 검사한다. API 설계는 contract-change를 따른다.
---

[계약 변경](../contract-change/SKILL.md)과 [메뉴·주문 초안](../../../docs/contracts/menu-orders-v1-draft.md)의 확정 범위부터 확인한다.

1. 저장소 루트에서 `python3 harness/skills/kino-api-sync/check_order.py`를 실행한다. 주문 생성 성공 응답의 **타입 이름**을 계약 표, 클라이언트 선언·요청, Mock 생성 함수에서 비교한다. 종료 코드 1은 차이, 2는 형식 변경 등으로 판독 불가다. 초안과 Mock의 기존 차이를 발견하면 보고하고 변경 범위를 확인한다.
2. 대상 작업별로 경로·메서드, 필수/선택/nullable, 원 단위 금액, 날짜·영업일, 버전, 성공·오류 응답, 멱등 키를 대조한다. `apps/core-api`의 등록 라우트와 OpenAPI, `apps/web/src/shared/api`의 타입·클라이언트·Mock 및 화면 소비 지점을 함께 본다. 구현되지 않은 라우트는 미구현으로 표시한다.
3. 쓰기는 [멱등성](../idempotency-audit/SKILL.md)과 [격리](../tenant-isolation-check/SKILL.md)를 확인한다. 예를 들어 주문 생성 성공·재시도 응답에는 고객 연락처나 메모가 없어야 한다. 전체 주문이 필요하면 권한 있는 상세 조회를 사용한다.
4. 차이마다 파일·줄, 재현 입력, 기대 결과와 실제 결과, 수정 주체를 정리한다. 생성물은 정본과 생성 경로를 고친다. 계약 생성은 [ADR-013](../../../docs/decisions/ADR-013-python-api-contracts.md)을 따른다.
5. 계약 사례를 실제 응답과 Mock 양쪽에서 검사한다. 위 스크립트는 예비 점검이며 필드나 런타임 호환성을 보장하지 않는다.
