---
name: kino-task-runner
description: KINO에서 현석 또는 성근의 다음 작업 하나를 직접 진행하거나 진행 중인 카드의 구현과 검증을 이어서 PR로 인계할 때 사용한다. 리뷰 전용 요청과 단순 상태 조회는 제외한다.
---

[병렬 개발](../../../docs/decisions/ADR-026-parallel-development.md)과 [ORCA 인계](../../../docs/context/HANDOFF.md)를 확인한다. `verification_wait`의 SHA가 일치하는 DESK-01 초안만 별도 보류다. 일반 진행 작업은 계속 한 사람당 하나다. `accept_on_claim` 후보는 본인이 명시적으로 수락한 경우에만 예약 명령에 `--accept-assignment`를 붙인다. 조회는 수락이 아니다.

1. AGENTS.md와 [공통 절차](../../../tasks/README.md)에서 담당자, 이번 구현·리뷰 도구, 허용 범위를 확인한다. 모호하면 조회까지만 하고 필요한 정보만 묻는다. 계정으로 역할을 추정하지 않는다.
2. [작업표 관리](../kino-project-manager/SKILL.md) 1~3단계를 적용한다. 기존 작업이면 동시 편집 여부, 브랜치와 PR 최신 SHA, 검증 실패를 먼저 확인한다. 명시적으로 인계받았을 때만 이어간다. 신규면 깨끗한 최신 main에서 `./kino tasks claim 담당자 ID`로 하나만 확보한다. 실패 시 강제로 다시 푸시하지 않는다.
3. `./kino tasks show ID`의 범위와 관련 하위 AGENTS.md 및 [해당 스킬](../README.md)을 읽는다. 실패 재현과 통과 조건을 먼저 정하고 구현·테스트·계약을 함께 수정한다. 결정이 필요하면 완료 파일 없이 초안 PR에 재개 조건을 남긴다. 정책 보류는 사용자 결정 후 [결정 기록](../decision-record/SKILL.md)과 함께 해제한다.
4. 실제 검사 결과와 한계를 `record`로 남긴 뒤 `./kino tasks handoff ID`로 확인한다. 최종 `./kino check`와 영역별 검사를 다시 실행하고 결과가 달라지면 기록을 정정한다. 미실행·실패한 필수 검사는 완료 처리하지 않는다.
5. [Git 절차](../git-workflow/SKILL.md)에 따라 증거를 같은 PR에 담고 ID·이슈·두 도구·검사·복구를 적는다. PR URL과 최신 SHA를 리뷰 담당에게 인계한다. [리뷰 반영](../kino-review-fix/SKILL.md) 후 새 SHA를 확인한다. 사람의 해당 PR 병합 지시 전에는 병합하거나 다음 카드를 예약하지 않는다.

[마일스톤 실행](../kino-milestone-runner/SKILL.md)에서 호출하면 이미 예약한 한 건만 수행한다. 단계별 조회와 예약을 다시 하지 않는다. 병합 후 다음 후보 선택은 마일스톤 절차에 맡긴다.
