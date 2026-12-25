# 작업 인계와 재개

## ORCA 병렬 개발

[ADR-026](../decisions/ADR-026-parallel-development.md) · [개발 순서](../roadmap.md) · [작업표](../../tasks/backlog.json) · [예약 절차](../../tasks/README.md)

[AF-03](../../tasks/completed/AF-03.json)과 [BASE-09](../../tasks/completed/BASE-09.json)는 main에 있다. [점주·주방 연습 앱](../../apps/web/companion.md)은 합성 주문만 사용한다. 실기 검증 중인 [#127](https://github.com/KINO-TEAM/kino/pull/127)의 코드나 완료 기록을 다른 PR로 가져오지 않는다. 예전 AFT-01·AF-03 지시문은 실행하지 않는다.

두 사람은 각자 최신 main에서 시작하는 독립 작업 폴더와 ORCA 세션을 사용한다. 폴더를 만들 때는 각 환경의 작업 공간 지침과 [공통 절차](../../tasks/README.md)를 따른다. 아래 문구는 해당 담당자가 직접 한 건을 요청할 때만 사용한다. 역할 조합은 각자 바꿀 수 있다.

### 현석 · SIX-01 병합 뒤 Supabase 데모

[데모 계획과 기존 35건](../pos-demo-plan.md), [주문 HTTP 계약과 SIX-01 인계 기준](../contracts/pos-agent-v1.md)을 확인한다. [#135](https://github.com/KINO-TEAM/kino/pull/135)와 [#136](https://github.com/KINO-TEAM/kino/pull/136)은 병합됐다. 새로 초기화하거나 원격에 시험 주문을 반복해서 넣지 않는다.

```text
$kino-task-runner 현석 DEMO-01 한 건을 Codex로 구현하고 Claude Code로 독립 리뷰해.
최신 main에서 ./kino tasks context, board, next 현석, milestone 현석 M6 --json과 열린 PR을 확인해.
GitHub에서 #129의 병합 여부와 최신 main의 tasks/completed/SIX-01.json을 대조해. 둘 중 하나라도 확인할 수 없으면 DEMO-01을 예약하지 말고 기존 #129를 확인해.
#127의 초안·실기 대기 SHA가 일치하고 #129 병합 후 재조회한 DEMO-01이 첫 후보이며 다른 진행 건이 없을 때만 ./kino tasks claim 현석 DEMO-01 --milestone M6으로 예약해.
기존 ?demo의 오더 대기창 크게 보기에서 매장 A 포장 주문과 선택한 상세를 읽기 전용으로 대조해.
실데이터·외부 앱·DB 변경·조리 완료 쓰기는 제외해. 로컬 합성 검사와 원격 확인 여부를 나눠 기록하고 PR까지 진행해.
```

### 현석 · 여러 단계 실행을 별도로 요청한 경우

```text
$kino-milestone-runner 현석 M9까지 Codex 구현, Claude Code 독립 리뷰로 진행해.
./kino tasks loop --owner 현석 --through M9와 단계별 milestone, 열린 PR을 대조해.
#127 Windows 시험만 verification_wait의 SHA와 일치하는 초안일 때 별도 대기야. #129는 재예약하지 말고 기존 PR에서 이어가.
매번 ready인 첫 카드 한 건만 예약하고 병합 후 최신 main에서 다시 조회해. 권한·정책·담당 수락은 대행하지 마.
```

현석이 SIX-01을 확정하고 성근에게 알렸다. [확정·공유 기록](https://github.com/KINO-TEAM/kino/pull/129#issuecomment-8061136189) 이후 추가 확인 요청은 하지 않는다. #137 병합 후 [#129](https://github.com/KINO-TEAM/kino/pull/129)에 최신 main을 반영하고 구 검토 문구를 정정한다. 계약 테스트와 전체 검사, 완료 기록, Claude 독립 리뷰 및 CI를 확인한다. #129 병합 후 새로 조회한다.

### 성근 · 비서 평가

```text
/kino-task-runner 성근 EVAL-00 한 건을 내가 수락할게. Claude Code 구현, Codex 독립 리뷰로 진행해.
AGENTS.md와 docs/context/HANDOFF.md를 읽고 ./kino tasks context, board, next 성근, milestone 성근 M6 --json과 열린 PR을 대조해.
SIX-01은 공유된 확정 기준을 참고해. 회신은 필요 없고 EVAL-00은 독립적으로 진행할 수 있어.
EVAL-00이 첫 후보이고 다른 진행 건이 없을 때 ./kino tasks claim 성근 EVAL-00 --milestone M6 --accept-assignment 성근으로 예약해.
AF-03의 합성 관측 47건을 읽기 전용으로 재사용해 대상·수량·확인 질문·금지 호출을 채점하고 오답, 누락, 분모 0을 검증해.
harness/evaluations/scorecard.py와 test_scorecard.py만 구현하고 공유 계약·fixture·업무 규칙은 바꾸지 마. 실제 모델 호출 없이 .venv/bin/python -m pytest -q harness/evaluations/test_scorecard.py와 ./kino check 후 작업별 인계 기록과 PR을 남겨.
```

## 여섯 업무 인계

- SIX-01의 결정은 완료됐다. 구현 완료와 병합은 #129에서 확인한다. 다른 카드의 담당 수락은 본인 근거가 필요하다.
- 현석의 QA-01·WORLD-01·CLOSE-01·EXT-03은 병합됐다. DEMO-01 후 DEMO-02가 열린다. DEMO-03은 독립 후보이며 두 결과가 있어야 DEMO-04를 시작한다. 성근은 EVAL-00 뒤 EVAL-01, CLOSE-01 이후 CLOSE-02부터 진행할 수 있다. POS-03은 CLOSE-03 이후에 열린다.
- 첫 카드 이후에는 `./kino tasks milestone 담당자 M6 --json`의 `next`와 `accept_on_claim`을 따른다. 직접 요청받은 범위의 후보만 예약하고 보류된 정책이나 비용·권한을 대신 결정하지 않는다. 두 담당자를 함께 넣은 `loop`는 한 건만 반환하므로 두 세션은 각각 `--owner` 한 명으로 조회한다.
- Windows 검증을 재개할 때만 `./kino tasks milestone 현석 M7 --after DESK-01 --json`을 쓴다. 다른 개발에는 이 `--after`를 넘기지 않는다. #127의 SHA·초안 상태가 다르거나 브랜치가 사라지면 원래 PR을 대조하고 [재개 절차](../decisions/ADR-026-parallel-development.md)를 따른다. S1·실배포·실결제·외부 전송은 별도다.

## 자동으로 갱신되는 기록

구현 담당은 실제 검사 후 [작업 절차](../../tasks/README.md)에 따라 `./kino tasks record`를 실행한다. 작업별로 [인계 기록](../../tasks/completed/README.md) 한 건이 생성된다. 구현과 함께 병합되면 다음 세션의 `./kino tasks context`에 반영된다. 두 사람이 동시에 작업해도 각자 자기 카드의 파일만 바꾼다. 이 안내서에 진행률을 매번 다시 적을 필요가 없다.

| 시점            | 남길 내용과 확인 방법                                                                                                        |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| 구현 중 중단    | 초안 PR에 카드 ID, 브랜치, 마지막 SHA, 수정한 경로, 실패한 검사, 미실행 범위, 재개 조건을 남긴다. 완료 파일은 만들지 않는다. |
| 한 건 검증 완료 | 결과·검사·남은 제한을 기록한다. `./kino tasks handoff ID`로 로컬 초안을 확인한다. 실제 ID로 바꿔 실행한다.                   |
| 리뷰 인계       | 구현자와 검증자, PR 링크와 최신 SHA, 수정 범위, 실패와 복구 방법을 전달한다. 변경 후에는 다시 검사하고 최신 SHA를 검토한다.  |
| 병합 후 재개    | `./kino tasks context`와 열린 PR을 다시 확인한다. 현재 요청이 조회·인계라면 상태와 다음 후보만 보고한다.                     |

## Claude Code 검증 전용 세션

셸과 편집 도구를 사용하지 않는다. GitHub 읽기 도구로 main SHA, 같은 SHA의 `tasks/backlog.json`과 `tasks/completed/<ID>.json`, 검토할 PR의 최신 SHA와 CI 결과를 확인한다. 또는 구현자가 전달한 보고서와 현재 커밋을 대조한다. 원격 자료나 진행 브랜치를 확인할 수 없으면 미확인으로 남긴다. 권한을 넓히지 않는다.

## Orca로 전달할 때

[공통 지침](../../AGENTS.md)과 [프로젝트 문맥](PROJECT.md)을 읽고 [장기 기억](MEMORY.md)을 참고해 제품 의도를 복원한다. 결정과 권한은 해당 ADR과 현재 요청에서 확인한다. 작업 대상이 매장 업무라면 [관찰과 정책 예외](STORE.md), 시뮬레이터·비서라면 [설계와 재생 사례](STATE.md)에서 관련 문단을 함께 지정한다. Git에 병합되기 전에는 문서 PR의 브랜치와 SHA를 명시한다.

현재 작업 폴더와 수신 작업창의 저장소·브랜치를 확인한다. 다른 작업창의 미커밋 파일은 함께 전달되지 않는다. 한 번에 한 담당에게 필요한 근거만 보낸다. 새 세션의 첫 요청 예시는 다음과 같다.

> AGENTS.md → docs/context/PROJECT.md → docs/context/MEMORY.md 순으로 읽고 KINO 문맥을 복원해 줘. 첫 현장 시험과 합성 시연을 구분하고 최신 main·열린 PR에서 진행 중인 작업, 현석과 성근의 다음 후보와 보류 사유, 실제로 검증된 범위를 짧게 정리해 줘. 지금은 조회만 해 줘.

실행 인계라면 위 예시 대신 사용자가 허용한 담당·카드 또는 단계, 구현·검증 역할, PR과 SHA, 중단 조건을 명시한다. [마일스톤 재개](../../tasks/milestones.md)와 [개발 루프](../../tasks/release-loop.md)는 요청 범위 안에서만 사용한다.
