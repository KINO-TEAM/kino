---
name: frontend-design-deslop
description: Samber의 외부 디자인 스킬을 사용해 POS·KDS가 AI로 만든 듯 보이는 반복 배치, 장식, 모호한 안내와 화면 잘림을 점검하거나 수정한다.
---

저장소 루트에서 Samber의 [frontend-design-deslop 원본](../vendor/samber/frontend-design-deslop/SKILL.md)과 [점검표](../vendor/samber/frontend-design-deslop/references/slop-checklist.md)를 읽고 적용한다. 원본의 참조 경로는 `harness/skills/vendor/samber/frontend-design-deslop/` 기준이다. 지원 도구와 권한은 현재 세션 설정을 따른다.

- [POS 화면](../pos-screen/SKILL.md)과 [화면 기준](../ui-style/SKILL.md)의 SEED, Pretendard, 키보드·터치 조작과 상태 구분을 유지한다. 이미 정해진 매장·사용자·기기 조건을 활용한다.
- 주문, 고객, 수금 상태와 다음 행동을 빠르게 찾을 수 있는지 살핀다. 예를 들어 “작업이 성공적으로 완료되었습니다”보다 확인된 대상을 담은 “15번 주문 접수 완료”가 유용하다. 응답을 잃었을 때는 “수금 상태 다시 확인”처럼 다음 행동을 제공한다.
- 검토만 요청받으면 위치, 업무 영향과 제안을 정리한다. 수정 시 기본·큰 글자에서 긴 메뉴와 메모, 팝업, 비서 창이 겹치는지 실제 화면으로 비교한다. 확인하지 못한 기기는 따로 표시한다.
