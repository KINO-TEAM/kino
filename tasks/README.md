# 두 사람이 같은 작업표로 개발하기

[기존 19건과 프레임워크 3개의 구현 근거](internal-19.md)

[MVP 완료 판정](../docs/mvp-acceptance.md) · [ADR-034](../docs/decisions/ADR-034-mvp-acceptance.md)

- `./kino tasks board --mvp`는 최신 main의 미완료 ID를 주된 잔여 작업별로 한 번씩 보여 준다. 로컬 검토는 `--preview`를 붙인다. `context`는 담당별 건수를 계산한다. 기존 `board`와 `next`의 예약 판정은 그대로다.
- 카드의 `mvp.group`은 필수 구현, 실환경 연동 및 검증, 출시 이후 개선 중 하나다. `area`는 주문·예약·가격·재고·토스·혼잡·공통, `remaining`은 다음에 확인할 결과다. 필수 구현 카드의 `field`는 이후 남는 실측이다. 예를 들어 `./kino tasks show POS-04`로 두 조건을 함께 읽는다.
- `mvp.decision`이 없으면 분류 제안으로 표시한다. 합계 옆 괄호는 그중 제안 수다. 새로운 결정은 담당 확인 근거가 있는 계획 PR에서 `MVP_DECISIONS`에 근거, 담당자, 해당 ID와 분류를 등록한다. 다른 ID나 분류에 결정을 재사용할 수 없다. 분류 결정은 작업 수락이나 수정 권한에 영향을 주지 않는다.
- 구현에 필요한 위치를 기존 `scope`와 대조한다. 범위 밖 후보는 `mvp.review_paths`에 저장소 상대 경로로 기록하고 보류를 유지한다. `board --mvp`와 `show`에서 **범위 합의 선행**이 보이면 교차 검토를 먼저 한다. 계획 PR에서 범위를 합의하거나 해당 경로가 필요 없는 이유를 기록한다. 실제 권한은 `scope`만 정한다.
- 기존 카드의 `scope`를 바꾸거나 검토 경로를 제거하면 카드 최상위 `scope_review_pr`에 이번 교차 검토를 기록한 PR 번호를 적는다. `tasks check --pr`은 기준 브랜치와 비교해 새 양의 정수가 없으면 거부한다. 번호가 가리키는 검토 내용과 참여자의 동의는 사람이 확인한다. 새 카드와 범위를 넓히지 않는 검토 경로 추가에는 이 번호가 필요 없다.
- 필수 구현 카드에 표시되는 `실환경 선행`은 완료 기록이 없는 직접 선행 ID다. 선행 ID를 잔여 카드로 다시 더하지 않는다.
- 코드와 시험 파일의 과거 정적 대조 결과은 `show`에서 확인한다. 예를 들어 ORD-05에는 대역·선택 구성의 내부 복구 API와 시험 코드가 있고 기본 POS 연결이 남았다. 한 ID에서 이어서 처리한다. 완료 기록이 있으면 상세 조회에서도 종전 잔여 작업을 숨긴다.
- `accept`와 `failure`는 전체 통과 기준으로 유지한다. 실측이 남은 카드는 계획 PR에서 같은 ID의 분류와 근거를 갱신한다. 검증 결과를 확인하지 않고 `hold`를 지우거나 완료 기록을 만들지 않는다. 완료 기록이 있는 카드는 잔여 수에서 빠진다. 이전 형식과 로컬 초안은 미분류로 읽을 수 있다. 이 저장소의 CI는 미완료 카드에 분류가 없으면 해당 ID를 출력하고 실패한다. 미리보기와 상세 조회에는 미병합 완료 기록도 포함된다.

[사전 검증](../docs/roadmap.md#현석의-잔여-작업과-검증)에서 DATA-01, RELAY-01, TICKET-01은 완료됐다. FACT-01은 #216에서 소비자 검토를 기다린다. 판정표 작성 시점에 현석의 미완료는 원래 38건과 FACT-01을 합한 39건이다. 기존 44건의 일괄 병합 범위에 속하지 않는다. FACT-01까지 마쳐도 원래 38건의 승인·실기 증거는 별도로 필요하다.

[현석 38건의 검증 기준](../docs/architecture/domain-state.md#현석-38건-대조표) · [ORCA 후속 지시문](../docs/context/HANDOFF.md#현석-잔여-38건). 내부·병행·환경은 검증 성격을 구분한다. 예약은 작업표의 선행과 보류를 따른다.

[현석의 47건 분리와 가상 개발 44건](../docs/virtual-store-plan.md) · [ORCA 실행 지시문](../docs/context/HANDOFF.md). 실제 진행률은 최신 main의 작업표에서 확인한다.

[담당별 아키텍처와 인계 기준](../docs/architecture/parallel-ownership.md) · [개발 분담 ADR-029](../docs/decisions/ADR-029-parallel-ownership.md) · [ORCA 실행 순서](../docs/context/HANDOFF.md)

[현석 33건과 데모 분리](../docs/pos-demo-plan.md) 이후 [클라우드 비서 연결과 담당별 진행 순서](../docs/context/HANDOFF.md)를 확인한다.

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
3. 일반 진행 브랜치가 있으면 같은 담당자의 새 예약을 멈춘다. 예외는 [ADR-026](../docs/decisions/ADR-026-parallel-development.md)의 `verification_head`와 일치하는 DESK-01뿐이다. 보류가 없고 선행이 완료된 작업을 P0→P3, 단계, `rank`(1~99, 미지정 100), ID 순으로 고른다. `--milestone` 지정 시 그 단계 안에서만 선택한다. 단계 전체가 자동 차단되지는 않는다.
4. 도구는 지정된 원격 브랜치만 인식한다. 다른 이름의 PR, 포크, 별도 작업과 충돌하는지 사람이 읽을 수 있는 근거로 대조한다. 예를 들어 후보가 DB-01이고 실행 요청을 받았으면 `./kino tasks claim 현석 DB-01`을 실행한다. 깨끗한 폴더에서 고유한 빈 커밋으로 새 원격 `feat/kino-db-01`을 선점한다. 기존 원격 ref는 덮어쓰지 않는다. 이후 로컬 전환이 실패해도 원격 예약은 남을 수 있다.
5. 실패하면 원격 브랜치와 담당자의 작업을 확인한다. 다른 세션을 덮어쓰거나 예약을 자동 만료시키지 않는다. 중단 시 완료 파일 없이 초안 PR 설명에 진행 내용·실패·재개 조건을 적고 인계한다. 이때 인계 검사가 실패해 병합을 차단하는 것이 정상이다. 재개 후 검증을 끝내고 완료 기록을 포함한 커밋을 올린다. 폐기 시 담당자가 미병합 변경을 보존하고 PR과 브랜치를 정리한 후 다시 조회한다.

구현 PR은 작업표와 이전 완료 기록을 바꿀 수 없다. 별도의 계획·정정 PR에서 담당·선행·보류 또는 기존 증거가 바뀌면 CI 경고를 확인하고 변경 근거를 검토한다. 정책 번호가 있는 보류는 사용자 결정 후 [결정 기록 절차](../harness/skills/decision-record/SKILL.md)에 따라 ADR과 미결정 목록을 갱신하는 PR에서 함께 해제한다. 일부 결정이면 남은 보류 조건을 유지한다.

## 두 담당자의 예약

- `./kino tasks show ID`에서 수락 안내가 있으면 본인이 명시적으로 수락한 한 건만 `./kino tasks claim 성근 EVAL-00 --milestone M6 --accept-assignment 성근`처럼 예약한다. 예약 커밋에는 옵션 사용과 입력한 이름만 남긴다. 이름이 카드 담당자와 다르거나 수락 대상이 아닌 카드에 옵션을 주면 거부한다. 이 옵션으로 선행·보류·권한을 해제할 수 없다. 예약 전 담당자 본인의 요청을 확인한다. PR에서 요청 링크나 본인의 확인 댓글을 검토한다. 옵션 사용 기록만으로 수락을 판단하지 않는다.
- `verification_wait`는 Windows 실기를 기다리는 브랜치와 SHA다. 새로운 개발 예약과 별도로 추적한다. 해당 카드의 명시적 `--after` 조회는 병합 전까지 대기하고, SHA 변경 시 다른 진행 브랜치와 같은 취급을 받는다. 검증 대기 해제는 별도 계획 PR에서 한다.
- 서로 다른 폴더에서 담당자마다 하나씩 진행한다. 기존 PR과 겹치는 파일은 미리 대조하고 다른 담당자의 작업 폴더로 전환하지 않는다. 최신 후보와 인계 예시는 [ORCA 지시문](../docs/context/HANDOFF.md)을 본다.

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
