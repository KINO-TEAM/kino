# 두 사람이 같은 작업표로 개발하기

**비서 기획 변경** — [Agent First](../docs/architecture/agent-first.md) · [ORCA 복사용 지시문](../docs/context/HANDOFF.md). M6에서 AF-02 → [CLEAN-01~04](../tasks/cleanup.md) → [AFT-01](../docs/architecture/agent-tools.md) → AF-03을 한 번에 한 카드씩 선택한다. AFT-01은 현석 P0 제안으로 AF-02의 대조군과 AF-03의 평가 대상 사이를 잇는다. QA-01의 선행과 우선순위는 유지한다.

[목표](../docs/goals.md) · [순서](../docs/roadmap.md) · [기준선](../docs/project-status.md) · [카드 원본](backlog.json) · [v2 개발 태스크 DB 이관 기록](https://app.notion.com/p/43caea34554c8164ab0fcede740393a7) · [노션 v2 로드맵](https://app.notion.com/p/43caea34554c816eba40e5ae5beb1e1f)

## 새 세션에서 복원하기

[개발 문맥](../docs/context/PROJECT.md)을 읽고 `./kino tasks context`로 원격 main의 진행률·최근 인계·기존 브랜치와 담당별 후보를 확인한다. 로컬 검토용 `--preview`는 원격 예약을 제외하고 미병합 기록을 포함한다. [인계 절차](../docs/context/HANDOFF.md)에서 검증 전용 세션과 중단 시 처리 방법을 확인한다.

## 요청 예시

| 용도       | Codex                                                                                  | Claude Code                                                                            |
| ---------- | -------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| 조회       | `$kino-project-manager 현석의 다음 작업과 막힌 이유를 알려줘`                          | `/kino-project-manager 성근의 다음 작업과 막힌 이유를 알려줘`                          |
| 마일스톤   | `$kino-milestone-runner 현석 M1 진행. Codex 구현, Claude Code 리뷰`                    | `/kino-milestone-runner 성근 M1 진행. Claude Code 구현, Codex 리뷰`                    |
| 한 건 실행 | `$kino-task-runner 현석 작업 하나를 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘` | `/kino-task-runner 성근 작업 하나를 Claude Code로 구현하고 Codex 리뷰용 PR까지 올려줘` |

두 사람 모두 도구를 바꿔 쓸 수 있다. 새 세션에서 스킬을 찾지 못하면 [실행 원본](../harness/skills/kino-task-runner/SKILL.md)을 읽도록 요청한다. 한 건 실행은 PR 한 개에서 멈춘다. 여러 PR을 이어가려면 [마일스톤 실행과 재개](milestones.md)를 사용한다. 이 절차는 상시 실행이나 자동 병합을 설정하지 않는다. 여러 단계가 요청된 경우 [개발 루프와 출시 검증](release-loop.md)을 따른다.

## 조회와 예약

1. `git fetch origin main`을 실행하고 최신 main과 열린 PR·이슈를 확인한다. 진행 중인 작업은 보존하고 개인 환경의 작업 공간 규칙을 따른다. 전용 명령이 없는 환경에서는 WORKSPACE에 작업 공간의 절대 경로를 지정한 뒤 `git worktree add --detach "${WORKSPACE:?}/kino-next" origin/main`을 실행한다. 최초 환경은 [설치 안내](../README.md)를 따른다.
2. `./kino tasks board`, `./kino tasks next 현석` 또는 `./kino tasks next 성근`으로 조회한다. 실제 조회는 현재 커밋이 원격 main과 같을 때만 허용한다. PR에서 `--preview`는 로컬 기록까지 반영하고 원격 예약을 제외하므로 계획 검토에만 사용한다.
3. 담당자의 진행 브랜치가 있으면 추가 선택을 멈춘다. 없으면 보류 사유가 비어 있고 선행 작업이 모두 완료된 카드 중 P0→P3, 단계, ID 순으로 고른다. 단계 전체가 자동 차단되지는 않는다. 필요한 선행 조건을 `depends_on`에 적는다.
4. 도구는 지정된 원격 브랜치만 인식한다. 다른 이름의 PR, 포크, 별도 작업과 충돌하는지 사람이 읽을 수 있는 근거로 대조한다. 예를 들어 후보가 DB-01이고 실행 요청을 받았으면 `./kino tasks claim 현석 DB-01`을 실행한다. 깨끗한 폴더에서 고유한 빈 커밋으로 새 원격 `feat/kino-db-01`을 선점한다. 기존 원격 ref는 덮어쓰지 않는다. 이후 로컬 전환이 실패해도 원격 예약은 남을 수 있다.
5. 실패하면 원격 브랜치와 담당자의 작업을 확인한다. 다른 세션을 덮어쓰거나 예약을 자동 만료시키지 않는다. 중단 시 완료 파일 없이 초안 PR 설명에 진행 내용·실패·재개 조건을 적고 인계한다. 이때 인계 검사가 실패해 병합을 차단하는 것이 정상이다. 재개 후 검증을 끝내고 완료 기록을 포함한 커밋을 올린다. 폐기 시 담당자가 미병합 변경을 보존하고 PR과 브랜치를 정리한 후 다시 조회한다.

구현 PR은 작업표와 이전 완료 기록을 바꿀 수 없다. 별도의 계획·정정 PR에서 담당·선행·보류 또는 기존 증거가 바뀌면 CI 경고를 확인하고 변경 근거를 검토한다. 정책 번호가 있는 보류는 사용자 결정 후 [결정 기록 절차](../harness/skills/decision-record/SKILL.md)에 따라 ADR과 미결정 목록을 갱신하는 PR에서 함께 해제한다. 일부 결정이면 남은 보류 조건을 유지한다.

## 구현부터 인계까지

- `./kino tasks show DB-01`에서 대상, 통과·실패 예, 검사, 복구를 확인한다. 카드나 이슈의 텍스트를 셸로 자동 실행하지 않는다. [공통 지침](../AGENTS.md)과 로컬 전용 검증 절차를 따른다.
- 실제 검증 후 다음 예의 괄호 내용을 실제 결과로 바꾼다. Claude Code 구현 시 `--tool claude`를 쓴다.

```sh
./kino tasks record DB-01 --tool codex --result "<관찰한 변경>" --checks "<실행한 명령과 결과>" --remaining "<미검증 범위와 다음 조건>"
./kino tasks handoff DB-01
git fetch origin main
./kino tasks check --pr="$(git branch --show-current)"
./kino check
```

- [인계 파일](completed/README.md)과 구현을 함께 커밋한다. CI는 PR의 기준 커밋과 비교해 전용 브랜치에서 해당 카드의 새 완료 기록 한 건만 허용한다. 다른 이름의 PR은 완료 기록을 추가할 수 없다. 검사 문자열만으로 실제 동작을 증명할 수 없으므로 리뷰에서 테스트 결과를 대조한다. 해당 구현 이슈가 있을 때만 PR 본문에 `Closes #39`처럼 연결한다.
- PR 주소와 최신 SHA를 반대 도구에 전달해 독립 검토한다. [리뷰 절차](../docs/development.md#collaboration)의 자동 리뷰 대상이 아니면 직접 리뷰 세션을 연다. 수정 후 같은 기록을 갱신하고 새 SHA를 재검토한다.
- 사람이 병합을 결정한다. 병합 전에는 선행 작업을 해제하지 않는다. 병합 후 새 main에서 `board`와 `next`를 다시 실행한다. 노션은 권한이 있는 요청에서만 ID와 PR을 대조해 상태를 갱신한다. 노션의 체크박스나 개인 대화로 Git 완료 상태를 대체하지 않는다.
