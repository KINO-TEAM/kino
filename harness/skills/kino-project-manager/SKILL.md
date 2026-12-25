---
name: kino-project-manager
description: KINO에서 다음에 할 일, 담당별 진행률, 중복 작업, 선행 조건, 보류 사유와 Git·노션 차이를 조회하거나 작업 계획을 조정할 때 쓴다. 조회 요청에서는 예약하거나 구현하지 않는다.
---

[병렬 개발](../../../docs/decisions/ADR-026-parallel-development.md)과 [ORCA 인계](../../../docs/context/HANDOFF.md)를 확인한다. `verification_wait`의 SHA가 일치하는 DESK-01 초안만 별도 보류다. 일반 진행 작업은 계속 한 사람당 하나다. `accept_on_claim` 후보는 본인이 명시적으로 수락한 경우에만 예약 명령에 `--accept-assignment`를 붙인다. 조회는 수락이 아니다.

1. 루트 AGENTS.md와 [운영 절차](../../../tasks/README.md), [현재 기준](../../../docs/project-status.md)을 읽는다. origin/main과 열린 PR·이슈를 확인한다. 문서의 기준일 이후 병합된 작업을 대조한다.
2. 최신 main에서 `./kino tasks board`와 요청한 사람의 `./kino tasks next 현석` 또는 `./kino tasks next 성근`을 실행한다. 오프라인에서는 `--preview`라고 명시하고 착수하지 않는다. 진행 브랜치가 있으면 기존 PR의 최신 SHA와 `handoff`부터 찾는다.
3. 사람별로 현재 작업, 첫 후보와 이유, 실패 사례, 미결정 사항, 근거 링크를 보고한다. 선행 카드가 병합됐어도 구현이 되돌려졌거나 다른 이름의 PR과 겹치면 후보에서 제외하고 이유를 남긴다.
4. 계획 변경 요청에만 [기능 계획](../kino-feature-plan/SKILL.md)으로 한 PR씩 분리한다. 기존 ID를 유지하고 담당 미정과 정책 결정을 hold에 남긴다. 선행 관계와 담당을 검토한 뒤 `./kino tasks check`, 두 사람의 미리보기, `./kino check`로 확인한다.
5. [Git 절차](../git-workflow/SKILL.md)로 변경을 제안하고, 요청받은 노션 반영만 [문서 동기화](../kino-doc-sync/SKILL.md)로 처리한다. 사용자에게 실행 요청도 받았을 때만 [작업 실행](../kino-task-runner/SKILL.md)으로 넘어간다.

특정 단계 조회는 `./kino tasks milestone 담당자 M번호 --json`으로 개인·팀 진행 수와 선행 원인을 확인한다. 여러 건의 실행 요청은 [마일스톤 실행](../kino-milestone-runner/SKILL.md)으로 연결한다.
