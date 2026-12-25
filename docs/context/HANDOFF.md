# 작업 인계와 재개

## ORCA 병렬 개발

[ADR-026](../decisions/ADR-026-parallel-development.md) · [개발 순서](../roadmap.md) · [작업표](../../tasks/backlog.json) · [예약 절차](../../tasks/README.md)

[AF-03](../../tasks/completed/AF-03.json)과 [BASE-09](../../tasks/completed/BASE-09.json)는 main에 있다. [점주·주방 연습 앱](../../apps/web/companion.md)은 합성 주문만 사용한다. 실기 검증 중인 [#127](https://github.com/KINO-TEAM/kino/pull/127)의 코드나 완료 기록을 다른 PR로 가져오지 않는다. 예전 AFT-01·AF-03 지시문은 실행하지 않는다.

두 사람은 각자 최신 main에서 시작하는 독립 작업 폴더와 ORCA 세션을 사용한다. 폴더를 만들 때는 각 환경의 작업 공간 지침과 [공통 절차](../../tasks/README.md)를 따른다. 아래 문구는 해당 담당자가 직접 한 건을 요청할 때만 사용한다. 역할 조합은 각자 바꿀 수 있다.

### 현석 · GUI와 Host의 계약

[시연](../pos-demo-plan.md) DEMO-01~07은 병합됐다. [ADR-028](../decisions/ADR-028-cloud-host.md)과 [계약 초안](../contracts/gui-agent-context-v1.md)을 확인한다.

```text
$kino-task-runner 현석 WIRE-01. Codex 구현, Claude 독립 리뷰.
최신 main에서 ./kino tasks context와 board, next 현석, 열린 PR을 대조해.
WIRE-01만 예약해. 이미 병합됐고 WIRE-02를 요청받았다면 위 카드 ID를 WIRE-02로 바꿔. 계약과 생성 타입을 먼저 검증하고 다음 PR에서 웹 합성 대역을 사용해.
선택한 42번과 자동 알림 43번, 창 전환과 취소 후 늦은 응답, 비서 장애 중 수동 POS를 시험해.
기존 #127과 성근 작업을 유지해. 운영 연결, DB 쓰기, 모델 전송, 결제, 출력은 하지 마.
카드별 테스트와 ./kino check 후 완료 기록과 함께 한 PR로 올려. 명시적 병합 지시가 없으면 PR 주소와 SHA를 알리고 멈춰.
```

### 성근 · 비서와 실시간 연결

```text
$kino-task-runner 성근 EVAL-01. 구현·리뷰 도구는 성근이 지정한 조합을 확인해. 다른 카드 요청은 해당 ID로 바꿔. 본인 수락을 확인한 뒤 최신 main에서 ./kino tasks context와 board, next 성근, 열린 PR을 대조해.
EVAL-01과 CTX-02는 현석의 계약 작업과 독립적이야. WIRE-01·CTX-02·AF-03 병합 후 WIRE-03에서 Host와 내부 MCP 조회 대역을 시험해.
다른 매장·기기 간 격리, 응답 순서, 취소를 검증해. WIRE-04는 WIRE-02·03, AUTH-01·EVENT-01과 D07 운영 조건 및 격리 시험 승인까지 보류해.
요청한 카드 한 건만 예약하고 테스트와 ./kino check 후 완료 기록과 함께 PR을 올려. 명시적 병합 지시가 없으면 PR 주소와 SHA를 알리고 멈춰.
```

마감 API는 CLOSE-02 → CLOSE-03 이후 현석에게 POS-03을 인계한다. 두 담당자 모두 리뷰와 필수 검사를 통과한 뒤에만 병합하고 최신 main에서 다음 후보를 다시 확인한다.

## 여섯 업무 인계

- SIX-01의 결정은 완료됐다. 구현 완료와 병합은 #129에서 확인한다. 다른 카드의 담당 수락은 본인 근거가 필요하다.
- 현석의 QA-01·WORLD-01·CLOSE-01·EXT-03은 병합됐다. DEMO-01~07은 병합됐다. 성근은 EVAL-00 뒤 EVAL-01, CLOSE-01 이후 CLOSE-02부터 진행할 수 있다. POS-03은 CLOSE-03 이후에 열린다.
- 첫 카드 이후에는 `./kino tasks milestone 담당자 단계 --json`의 `next`와 `accept_on_claim`을 따른다. 직접 요청받은 범위의 후보만 예약하고 보류된 정책이나 비용·권한을 대신 결정하지 않는다. 두 담당자를 함께 넣은 `loop`는 한 건만 반환하므로 두 세션은 각각 `--owner` 한 명으로 조회한다.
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
