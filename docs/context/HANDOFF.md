# 작업 인계와 재개

## ORCA · CLEAN 전용 지시문

[순서와 검증 기준](../../tasks/cleanup.md) · [작업표](../../tasks/backlog.json) · [AF-02 기존 인계](https://github.com/KINO-TEAM/kino/blob/e84eee4695d393f2e6efcf5b983dc73ad7881788/docs/context/HANDOFF.md)

진행 중인 AF-02에는 기존 지시를 유지한다. 다음 블록은 CLEAN만 대상으로 한다. 두 PR이 미병합이면 먼저 상태를 확인하고 예약하지 않는다.

```text
$kino-milestone-runner 현석 M6 중 CLEAN-01~04만 순서대로 진행해. Codex 구현, Claude Code 독립 리뷰.
먼저 KINO-TEAM/kino의 #107, #108이 모두 main에 병합됐는지 확인해. 미병합이면 예약하지 말고 대기해.
최신 origin/main의 AGENTS.md, tasks/cleanup.md, docs/context/HANDOFF.md와 kino-cleanup 스킬을 따라.
CLEAN-01 감사·기준 측정 → 02 근거 있는 미사용 코드·의존성 정리 → 03 구조·문서 통합 → 04 회귀·경량화 비교 순서야.
한 카드에 PR 하나씩 올려. ./kino check와 관련 검사, 최신 SHA의 CI·Claude 리뷰 대응까지 맡아. 임의 삭제나 자동 병합은 하지 마.
사람이 병합하면 main 완료 기록과 CI를 확인하고 다음 CLEAN을 이어가. 중단 시 기존 PR부터 재개하고 중복 예약하지 마.
CLEAN-04 후 전후 수치·보류 항목·복구 방법과 AFT-01 착수 가능 여부만 보고하고 멈춰. AFT-01은 시작하지 마.
```

## ORCA · CLEAN 종료 후 별도 요청용

[계획](../architecture/agent-first.md) · [실행 구성 결정](../decisions/ADR-020-agent-tools.md) · [도구 설계](../architecture/agent-tools.md) · [작업표](../../tasks/backlog.json)

AF-02 실행 중에는 기존 지시문을 유지한다. 아래는 **계획·AF-02·CLEAN-01~04가 모두 main에 병합되고 CLEAN-04를 통과한 뒤** 현석의 별도 요청에 쓸 예시다. 기존 AF-02 → AF-03 직행 지시는 폐기한다. PR별 도구 역할을 확인한다.

```text
현석의 KINO Agent First 후속 작업을 한 카드만 진행해. Codex 구현, Claude Code 독립 리뷰로 진행해.
AGENTS.md, docs/context/PROJECT.md, docs/decisions/ADR-020-agent-tools.md, docs/architecture/agent-tools.md, docs/architecture/agent-first.md, tasks/README.md를 읽어.
AF-02 대조군과 기존 작업 공간을 보존해. 별도 깨끗한 작업 공간에서 git fetch origin main 후 최신 origin/main과 같은 커밋인지 확인해.
./kino tasks context, ./kino tasks board, ./kino tasks next 현석으로 열린 PR·이슈, 진행 브랜치와 완료 기록을 대조해.
main에 ADR-020, AFT-01 카드, AF-03의 AFT-01 의존성, AF-02·CLEAN-01~04의 완료 기록과 병합 근거, CLEAN-04 검증 통과 기록이 모두 있어야 해. 하나라도 없으면 예약 없이 중단해.
진행 작업, 중복, 보류, 미해결 인계가 있거나 후보가 다르면 사유를 보고하고 멈춰. 일치할 때만 kino-task-runner 절차로 한 카드만 예약해.
AFT-01 미완료 시 AFT-01만 진행해. AF-02를 대조군으로 보존하고 LangChain create_agent + LangGraph + Pydantic으로 단일 비서 경로를 추가해. PydanticAI는 제외해.
기존 Python 환경의 의존성 호환성을 확인하고 버전과 잠금 파일을 고정해. 기존 고정을 풀어야 한다면 이유와 대안을 보고하고 중단해.
합성 모델과 get_order, get_latest_order, get_kitchen_load만 연결해. 문장별 정답 도구 매핑 없이 등록·권한·입출력·근거·한도를 검증해. 매장 혼합, 오래된 화면, 잘못된 결과, 반복 호출과 쓰기 거부 테스트부터 실패시켜.
AF-03은 AFT-01의 main 병합과 완료 기록, 새 경로의 회귀 통과 근거까지 확인하고 별도 요청을 받은 경우에만 진행해. 같은 S0-A·B 관측으로 AF-02와 AFT-01을 비교하고 기존 의도 분기와 비교 가능한 범위도 밝혀.
운영 DB, 고객 원문, 실제 모델·외부 추적 전송, 유료 자원, 실 MCP 등록, 업무 쓰기와 배달앱 조작은 제외해. S1, Redis, 학습, 새 도구 구현으로 확장하지 마.
카드별 검사와 ./kino check 후 PR, 최신 SHA, Claude 리뷰, 실패 사례·분모·미검증 범위·복구 방법을 보고해. 자동 병합하거나 다음 카드를 시작하지 마.
```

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
