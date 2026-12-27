# 현재 단계 확인

[여섯 업무의 완료 판정](../mvp-acceptance.md)과 `./kino tasks context`의 미완료 분류를 먼저 본다. 아래는 당시 계획과 이력이다. 현재 착수 조건은 `./kino tasks next 담당자`로 확인한다.

[담당별 아키텍처와 인계 기준](../architecture/parallel-ownership.md) · [개발 분담 ADR-029](../decisions/ADR-029-parallel-ownership.md) · [ORCA 실행 순서](../context/HANDOFF.md)

[ADR-026](../decisions/ADR-026-parallel-development.md)의 실기 대기와 일반 진행을 구분한다. 현석·성근의 독립 후보와 수락 방식은 [ORCA 인계](HANDOFF.md)에 있다. 현재 완료 수는 매번 원격에서 조회한다.

비서 작업은 [Agent First 실행 계획](../architecture/agent-first.md)과 [ORCA 지시문](HANDOFF.md)을 확인하고 최신 main 작업표에서만 예약한다. S1은 보류 중이다.

[현석 33건과 데모 분리](../pos-demo-plan.md) 이후 [클라우드 비서 연결과 담당별 진행 순서](HANDOFF.md)를 확인한다.

## 새 세션이 확인할 상태

`./kino tasks context`는 현재 브랜치를 바꾸지 않고 조회 시점의 원격 main 커밋, 단계별 완료 기록 수, 최근 인계 경로, 담당별 진행 브랜치와 SHA 또는 다음 후보, 보류 ID를 출력한다. [작업 절차](../../tasks/README.md)와 [열린 PR](https://github.com/KINO-TEAM/kino/pulls)을 대조한다. 명령은 카드나 PR을 만들지 않는다.

- 원격 조회가 실패하면 에러를 보고한다. 오프라인 검토에만 `./kino tasks context --preview`를 쓴다. 미병합 기록이 포함되며 진행 브랜치를 볼 수 없다.
- HEAD가 표시된 main과 다르면 로컬의 `show`나 `handoff`가 다른 내용을 보여 줄 수 있다. `git show <표시된 SHA>:tasks/backlog.json`과 같은 커밋의 인계 파일을 읽는다. 현재 작업을 덮어쓰지 않는다.
- 진행 브랜치가 보이면 해당 PR의 최신 커밋과 실패부터 대조한다. 다른 이름의 PR·포크·미공개 작업은 명령이 모두 찾아내지 못한다. 담당과 요청이 확인된 뒤에만 [예약 절차](../../tasks/README.md)를 따른다.

## PR #82 병합 시점의 스냅샷 · 2026-12-20

[PR #82](https://github.com/KINO-TEAM/kino/pull/82)가 [077c645](https://github.com/KINO-TEAM/kino/commit/077c64560f5935c0ef71134af07bbcc8f07c4682)에 병합됐다. 이 시점의 M1~M5 완료 기록은 30건이고 후속 계획은 M6~M9 총 41건이다. [FIELD-01](../../tasks/completed/FIELD-01.json)은 합성 예행이다. 실매장 관측은 당시 0건이었다. 이후 진행은 위 조회 결과와 새 검증 기록을 우선한다.

| 당시 담당 후보 | 먼저 확인할 내용                                                                                                                                      |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| 현석 · DISC-01 | 기존 장부와 두 번째 자료의 독립성·사용 권한·주문 키·영업일·취소 기준. 빈 서식이나 합성 자료로 시작한다. 독립 출처를 확인하기 전 완료 처리하지 않는다. |
| 성근 · AWS-01  | 담당 수락 확인 보류. AWS 서울 환경과 복구 설계 범위다. 실제 자원 생성은 별도 승인 대상이다.                                                           |

## M6 합성 개발과 현장 확인 · 2026-12-20

위 #82 시점의 DISC-01 완료 조건을 [출시 계획](../superpowers/plans/2026-12-20-release-readiness.md)에 따라 분리한다. DISC-01은 자료 후보를 기록하고 합성 입력과 Mock Adapter로 검증한다. 두 독립 출처의 확인과 자료 사용 승인은 M7 SOURCE-01의 보류 조건으로 유지한다. 합성 검사로 현장 확인을 대체하거나 실제 플랫폼에 연결하지 않는다.

## 후속 비서 계획

[여섯 과제](../architecture/store-assistant.md)는 위 기준점 이후의 설계안이다. WORLD-01·EVAL-00 → EVAL-01 → CTX-02·PROMPT-01 → AI-03 → MEM-01·FLOW-01의 실제 선행 관계와 보류는 최신 작업표를 확인한다.

## 구현 전에 남은 확인

- BETA-01에서 비교 가능한 마감의 최소 횟수와 기간을 사전 합의한다. FIELD-04에서 쓰기 병행 관측을 분리한다. RESTORE-01에서 독립 복원 3회 연속 성공 여부와 회차별 RPO·RTO를 남긴다.
- AUTH-01에서 기존 매장 격리와 매장 공유 계정·등록 기기·점주 권한의 관계를 검증한다. AI-03·OPS-04는 PIN을 모델에 노출하지 않고 조회 권한을 확인하는 계약이 필요하다.
- 장치 모델, 자료별 보존 기한, 플랫폼 허용 경로, 모델·비용 상한의 정확한 값은 [남은 결정](../decisions/open-questions.md)과 해당 카드의 보류 조건을 확인한다. [PR 검토 내역](https://github.com/KINO-TEAM/kino/pull/82)도 참고한다.
