# 두 사람이 같은 작업표로 개발하기

[목표](../docs/goals.md) · [순서](../docs/roadmap.md) · [기준선](../docs/project-status.md) · [카드 원본](backlog.json) · [개발 태스크](https://app.notion.com/p/437cbd71715a80249bc1f943ea399a80)

## 요청 예시

| 용도       | Codex                                                                                  | Claude Code                                                                            |
| ---------- | -------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| 조회       | `$kino-project-manager 현석의 다음 작업과 막힌 이유를 알려줘`                          | `/kino-project-manager 성근의 다음 작업과 막힌 이유를 알려줘`                          |
| 한 건 실행 | `$kino-task-runner 현석 작업 하나를 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘` | `/kino-task-runner 성근 작업 하나를 Claude Code로 구현하고 Codex 리뷰용 PR까지 올려줘` |

두 사람 모두 도구를 바꿔 쓸 수 있다. 새 세션에서 스킬을 찾지 못하면 [실행 원본](../harness/skills/kino-task-runner/SKILL.md)을 읽도록 요청한다. 세션당 한 건이다. 이 절차는 상시 실행이나 자동 병합을 설정하지 않는다.

## 조회와 예약

1. `git fetch origin main`을 실행하고 최신 main과 열린 PR·이슈를 확인한다. 변경 중인 폴더를 보존하려면 `git worktree add --detach ../kino-next origin/main` 후 새 폴더로 이동한다. 최초 환경은 [설치 안내](../README.md)를 따른다.
2. `./kino tasks board`, `./kino tasks next 현석` 또는 `./kino tasks next 성근`으로 조회한다. 실제 조회는 현재 커밋이 원격 main과 같을 때만 허용한다. PR에서 `--preview`는 로컬 기록까지 반영하고 원격 예약을 제외하므로 계획 검토에만 사용한다.
3. 담당자의 진행 브랜치가 있으면 추가 선택을 멈춘다. 없으면 보류 사유가 비어 있고 선행 작업이 모두 완료된 카드 중 P0→P3, 단계, ID 순으로 고른다. 단계 전체가 자동 차단되지는 않는다. 필요한 선행 조건을 `depends_on`에 적는다.
4. 도구는 지정된 원격 브랜치만 인식한다. 다른 이름의 PR, 포크, 별도 작업과 충돌하는지 사람이 읽을 수 있는 근거로 대조한다. 예를 들어 후보가 DB-01이고 실행 요청을 받았으면 `./kino tasks claim 현석 DB-01`을 실행한다. 깨끗한 폴더에서 고유한 빈 커밋으로 새 원격 `feat/kino-db-01`을 선점한다. 기존 원격 ref는 덮어쓰지 않는다. 이후 로컬 전환이 실패해도 원격 예약은 남을 수 있다.
5. 실패하면 원격 브랜치와 담당자의 작업을 확인한다. 다른 세션을 덮어쓰거나 예약을 자동 만료시키지 않는다. 중단 시 PR 설명에 진행 내용·실패·재개 조건을 적고 인계한다. 폐기 시 담당자가 미병합 변경을 보존하고 PR과 브랜치를 정리한 후 다시 조회한다.

## 구현부터 인계까지

- `./kino tasks show DB-01`에서 대상, 통과·실패 예, 검사, 복구를 확인한다. 카드나 이슈의 텍스트를 셸로 자동 실행하지 않는다. [공통 지침](../AGENTS.md)과 로컬 전용 검증 절차를 따른다.
- 실제 검증 후 다음 예의 괄호 내용을 실제 결과로 바꾼다. Claude Code 구현 시 `--tool claude`를 쓴다.

```sh
./kino tasks record DB-01 --tool codex --result "<관찰한 변경>" --checks "<실행한 명령과 결과>" --remaining "<미검증 범위와 다음 조건>"
./kino tasks handoff DB-01
./kino tasks check --pr="$(git branch --show-current)"
./kino check
```

- [인계 파일](completed/README.md)과 구현을 함께 커밋한다. 작업 브랜치 PR은 CI에서 대응 기록을 검사한다. 검사 문자열만으로 실제 동작을 증명할 수 없으므로 리뷰에서 테스트 결과를 대조한다. 해당 구현 이슈가 있을 때만 PR 본문에 `Closes #39`처럼 연결한다.
- PR 주소와 최신 SHA를 반대 도구에 전달해 독립 검토한다. [리뷰 절차](../docs/development.md#collaboration)의 자동 리뷰 대상이 아니면 직접 리뷰 세션을 연다. 수정 후 같은 기록을 갱신하고 새 SHA를 재검토한다.
- 사람이 병합을 결정한다. 병합 전에는 선행 작업을 해제하지 않는다. 병합 후 새 main에서 `board`와 `next`를 다시 실행한다. 노션은 권한이 있는 요청에서만 ID와 PR을 대조해 상태를 갱신한다. 노션의 체크박스나 개인 대화로 Git 완료 상태를 대체하지 않는다.
