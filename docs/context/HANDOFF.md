# 작업 인계와 재개

**Electron 인계** — [ADR-023](../decisions/ADR-023-electron-pos.md) · [설계와 검증](../architecture/desktop.md) · [로드맵](../roadmap.md). [ADR-025](../decisions/ADR-025-windows-practice.md)에 따라 현석이 BASE-09를 먼저 진행한다. main에 구현과 완료 기록이 병합되면 `./kino tasks milestone 현석 M7`로 선행·예약을 확인하고 DESK-01이 후보일 때 `./kino tasks claim 현석 DESK-01 --milestone M7`로 시작한다. Windows 실기 검증 전에는 초안을 유지한다. DESK-02~04의 보류는 유지한다.

## ORCA · AFT-01 실행 이력 (병합 완료)

[완료 기록](../../tasks/completed/AFT-01.json) · [PR #114](https://github.com/KINO-TEAM/kino/pull/114) · [병합 a297928](https://github.com/KINO-TEAM/kino/commit/a297928e315ef73dc49c6af3a294d627c8017505). 아래는 당시 요청이다. 다시 실행하지 않는다.

[실행 계획](../architecture/agent-first.md) · [ADR-020](../decisions/ADR-020-agent-tools.md) · [ADR-021](../decisions/ADR-021-agent-async-boundaries.md) · [설계와 합격 기준](../architecture/agent-tools.md) · [작업표](../../tasks/backlog.json)

[AF-02](../../tasks/completed/AF-02.json)와 [CLEAN-01~04](../cleanup/CLEAN-04.md)는 종료했다. [이전 CLEAN 지시문](https://github.com/KINO-TEAM/kino/blob/90c7ac4df5fd24c20feebcc60048b7d69d621248/docs/context/HANDOFF.md)은 이력용이다. **아래 AFT-01은 완료된 지시문이다. 예약·실행 금지.**

```text
$kino-task-runner 현석 AFT-01 한 건만 진행해. Codex 구현, Claude Code 독립 리뷰. 자동 병합·AF-03 착수 금지.
기존 작업 공간과 AF-02 대조군을 보존해. 깨끗한 작업 공간에서 git fetch origin main 후 최신 origin/main과 같은 커밋인지 확인해.
AGENTS.md, docs/context/PROJECT.md, docs/context/HANDOFF.md, tasks/README.md, docs/architecture/agent-first.md, docs/architecture/agent-tools.md와 ADR-020·021을 읽어.
./kino tasks context, ./kino tasks board, ./kino tasks next 현석으로 PR·이슈·예약·인계를 대조해. main에 ADR-021과 보강된 AFT-01 카드, AF-03의 AFT-01 의존성, AF-02·CLEAN-01~04 완료·병합 근거, CLEAN-04 회귀와 main CI 통과를 확인해.
하나라도 없거나 후보 불일치·보류·중복·미해결 인계가 있으면 새 예약 없이 보고해. 충족하면 kino-task-runner 절차로 AFT-01만 예약해.
예약 후 첫 단계로 docs/architecture/agent-tools.md의 폴더 배치와 import 방향을 현재 트리에 대조하고 PR 계획에 먼저 기록해. AF-02 파일은 그대로 두고 실패 테스트부터 작성한 뒤 실제 모듈과 함께 폴더를 만들어. 빈 폴더나 선행 구조 PR은 만들지 마.
Python 3.12와 기존 잠금 호환성을 확인하고 직접 의존성 버전을 고정해. 기존 고정을 풀어야 하면 중단하고 대안을 보고해.
두 매장 같은 번호, 권한 회수·창 전환, 잘못된 입출력, 메모 지시, 쓰기 제안, 호출 한도와 비동기 경합에 대한 실패 테스트를 작성해.
LangChain create_agent + LangGraph 단일 비동기 루프와 합성 모델을 사용해. 질문 시점의 대상·권한을 호스트가 고정하고 ContextProvider에 합성 ScreenContextProvider만 주입해.
ToolRegistry와 ToolExecutor로 Pydantic 계약·권한·근거를 검사해. get_order, get_latest_order, get_kitchen_load만 허용하고 질문별 정답을 주입하지 마.
요청 전체 기한과 단계별 남은 시간, 호출·턴·동시 실행 상한을 적용해. 독립 조회만 제한 병렬화하고 취소·만료·대상 변경 시 하위 작업을 정리하고 늦은 결과를 폐기해.
가상 시계와 대기 신호로 POS 진행, 순서 역전, 2회 한도의 세 번째 실행 0건, 늦은 결과의 모델·화면 전달 0건, 대역 교체와 AF-02 회귀를 검증해.
PydanticAI·유료 자원·배달앱 조작·외부 추적 전송·실모델·외부 전송·운영 DB·고객 원문·실 MCP·UIA·업무 쓰기·추가 도구·S1·Redis·기억·학습은 제외해.
카드 검사와 ./kino check 후 근거를 기록해. PR과 최신 SHA, CI·Claude 리뷰 상태, 실패 사례·분모·미검증 범위·AF-02 복구 방법을 보고하고 멈춰.
```

## 여섯 업무 인계

[현재 MVP](../mvp-six.md)와 main 작업표를 대조한다. AF-03은 최신 main 작업표와 기존 PR의 상태·담당을 따른다. 이후 공통 계약 SIX-01은 현석 작성·성근 검토다. 미착수 도메인과 비서 담당은 작업표에서 확인한다. 성근 수락·권한·정책 보류를 자동 해제하지 않는다. 위 과거 지시문으로 완료한 작업을 다시 시작하지 않는다.

**AF-03은 기존 진행 건을 먼저 확인하고 새로 시작할 때만 별도 요청을 받는다.** AFT-01의 main 병합·완료 기록과 새 경로의 회귀 통과를 확인한다. 같은 S0-A·B 관측으로 AF-02와 AFT-01을 비교하고 기존 의도 분기와 비교 가능한 범위도 밝힌다.

AF-03 뒤에는 결과와 최소 변경 제안을 검토한다. 승인 없이 S1이나 외부 모델 호출로 넘어가지 않는다.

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
