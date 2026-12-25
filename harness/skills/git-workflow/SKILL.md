---
name: kino-git-workflow
description: 브랜치 만들기, 커밋, PR 열기·갱신, 리뷰 반영, 합치기 전후 작업을 할 때 사용한다.
---

1. main에서 직접 작업하지 않는다. 최신 main에서 `<type>/<짧은-영문-설명>` 브랜치를 만든다(예: `feat/order-accept`). AI 도구가 정한 브랜치 이름이 있으면 그것을 쓴다.
2. 커밋 메시지와 PR 제목은 `type(scope): 요약` 형식이다. type은 feat, fix, docs, refactor, test, chore, ci 중 하나, scope는 선택(예: harness, orders), 요약은 한국어 가능. squash로 합치므로 PR 제목이 main의 최종 커밋이 된다.
3. 한 PR은 한 목적만 담는다. 코드와 관련 계약·정본 문서는 같은 PR에서 바꾼다.
4. 커밋 직전 훅이 비밀값을 찾으면 값을 지우고 다시 커밋한다. `--no-verify`로 우회하지 않는다. 일부러 넣은 가짜 값만 줄 끝에 `kino-secret-scan: allow`를 단다.
5. 올리기 전 `./kino check`를 실행하고, PR 양식(.github/pull_request_template.md)의 모든 항목을 실제 결과로 채운다.
6. 구현 담당은 PR 본문에 구현·리뷰 도구를 기록하고 PR 링크와 최신 SHA를 인계한다. 리뷰 담당은 [공통 리뷰 기준](../../../AGENTS.md#code-review-rules)과 변경 영역의 공유 스킬로 리뷰한다. 구현 담당이 P0/P1을 수정하거나 미반영 근거를 남기고 리뷰 담당이 변경된 커밋을 재검토한다. [요청 예시](../../../docs/development.md#collaboration)를 참고한다.
7. 합치기 조건은 CI(Verify) 통과와 리뷰 지적 처리다. 합치기 결정은 사람이 한다. AI는 사람이 명시적으로 요청한 PR만 대신 합친다. [현석 가상 매장 44건](../../../tasks/release-loop.md#현석-가상-매장-44건)의 일괄 구현·병합 지시도 해당 범위의 구현 PR에만 적용한다. AI는 PR 승인, 브랜치 보호·저장소 설정 변경을 하지 않는다.
8. 합친 뒤 브랜치는 자동 삭제된다. 정본이 바뀌었으면 Claude가 노션 KINO의 해당 페이지와 개발 태스크 DB를 갱신하고 PR 링크를 남긴다.

작업표 전용 접두사 `feat/kino-`는 카드 예약에만 쓴다. [마일스톤](../../../tasks/milestones.md)도 한 PR에 한 작업을 담는다. 명시적으로 요청한 해당 PR의 병합과 main 완료 기록을 확인한 뒤 같은 단계에서 계속한다.
