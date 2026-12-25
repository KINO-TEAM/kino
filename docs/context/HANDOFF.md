# 작업 인계와 재개

## 현석 · 가상 매장 일괄 실행

[47건 대조표](../virtual-store-plan.md) · [고정 범위와 병합 절차](../../tasks/release-loop.md#현석-가상-매장-44건) · [ADR-031](../decisions/ADR-031-virtual-store.md)

현석이 아래와 같이 일괄 실행을 지시하면 개별 카드 예시보다 이 범위를 우선한다. 이 계획과 #152가 main에 반영된 뒤 사용한다.

```text
$kino-milestone-runner 현석 가상 매장 44건을 M9까지 진행해 줘. Codex 구현, Claude Code 독립 리뷰.
tasks/release-loop.md의 현석 가상 매장 44건만 구현·검증하고 해당 구현 PR은 조건 통과 시 건별 확인 없이 squash 병합해.
재개 시 이전 PR과 main 완료 기록부터 확인하고 WIRE-01을 먼저, 이후 현석 loop --through M9 순서로 한 건씩 반복해.
실제 정책은 주입 가능한 대역으로 분리해. 성근 작업, #127, 실제 데이터·기기·채널, 운영 DB·배포는 건드리지 마.
CI·리뷰 실패는 수정하고 같은 PR에서 재검사해. 각 병합 후 main을 확인하고 다음 카드로 계속해.
44건이 끝나면 합성 결과와 실제 검증이 남은 원래 ID를 구분해서 보고해. 중단되면 ID·SHA·PR·재개 명령을 남겨.
```

## ORCA 병렬 개발

[ADR-026](../decisions/ADR-026-parallel-development.md) · [개발 순서](../roadmap.md) · [작업표](../../tasks/backlog.json) · [예약 절차](../../tasks/README.md)

[AF-03](../../tasks/completed/AF-03.json)과 [BASE-09](../../tasks/completed/BASE-09.json)는 main에 있다. [점주·주방 연습 앱](../../apps/web/companion.md)은 합성 주문만 사용한다. 실기 검증 중인 [#127](https://github.com/KINO-TEAM/kino/pull/127)의 코드나 완료 기록을 다른 PR로 가져오지 않는다. 예전 AFT-01·AF-03 지시문은 실행하지 않는다.

두 사람은 각자 최신 main에서 시작하는 독립 작업 폴더와 ORCA 세션을 사용한다. 폴더를 만들 때는 각 환경의 작업 공간 지침과 [공통 절차](../../tasks/README.md)를 따른다. 아래 개별 명령은 단건 요청용이다. 현석 일괄 실행에서는 같은 검증 기준을 적용한다. 역할 조합은 각자 바꿀 수 있다.

### 두 세션의 경계

[분담 결정](../decisions/ADR-029-parallel-ownership.md)과 [아키텍처](../architecture/parallel-ownership.md)를 먼저 확인한다. 현석은 업무 모델·REST·GUI·워커·기기 WSS, 성근은 Agent Host·맥락·도구·평가와 인증 기반을 맡는다. 최신 main에서 `./kino tasks context`, `./kino tasks board`, `./kino tasks next 담당자`와 열린 PR을 대조한다. 아래 예시는 새 분담이 병합된 뒤 첫 후보가 일치할 때만 사용한다.

### GUI Observation · ORCA 공통 지시문

[ADR-030 결정 01~40](../decisions/ADR-030-gui-observation.md) → [파이프라인과 G1~L2](../architecture/gui-observation.md) → [GUI 계약](../contracts/gui-agent-context-v1.md) → [개발 순서](../roadmap.md)를 대조한다. 아래 문구는 담당별 명령과 함께 사용한다.

```text
최신 main에서 요청한 담당자와 카드의 선행·수락·보류·열린 PR을 확인해. 작업표 scope 안에서 한 카드만 구현해.
합성 시계, 가짜 채널, 매장 두 곳과 기기 두 대로 해당 사례를 재현해. 원문 질문·연락처·주소·키 입력·고객 메모·인증값은 fixture와 로그에서도 제외해.
주문·조리·배차 커밋과 알림, 질문별 화면 맥락, 비동기 분석을 분리해. 워커와 Host를 끈 상태에서도 POS 결과를 대조해.
실제 운영 계정, 라이브 채널, 장치, 모델 훈련이나 외부 전송을 합성 사례로 대체 승인하지 마.
카드 verify 명령, 실행한 사례 ID와 실제 결과, 미검증 범위, 기능을 끄는 절차와 다음 담당자에게 넘길 예시를 PR에 남겨.
```

### 현석 · 공통 계약 먼저

```text
$kino-task-runner 현석 WIRE-01 한 건을 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘.
docs/contracts/gui-agent-context-v1.md와 기존 SIX-01을 기준으로 Pydantic 모델, OpenAPI 구성요소, 생성 TS와 합성 예시를 제공해.
주문 42번 편집 중 43번 알림, 저장 전 초안, 대상 없음, 권한 없는 동작과 늦은 응답을 구별해.
recent_actions는 0~300초의 허용 행동 최대 10건이야. 5분·30건은 GUI 메모리 한도야. 초과·임의 필드·원문이 거절되는 예시를 포함해.
기존 생성기를 두 번 실행해 차이를 확인하고 성근이 사용할 예시 경로와 검증 명령을 PR에 남겨. Host와 #127은 수정하지 마.
```

이후 전체 작업표 기본 순서는 CLOSE-02 → CLOSE-03 → POS-03 → FIELD-02다. 마감 계산과 API부터 화면까지 현석 한 명이 맡는다. M7만 요청한 경우 WIRE-01 병합 뒤 `./kino tasks milestone 현석 M7 --json`에서 WIRE-02를 확인한다. 단계 한정 예약에는 `--milestone M7`을 사용한다. WIRE-02는 합성 대역에서 선택 고정과 허용한 화면 동작만 검증한다.

### 현석 · 합성 검증 후속 명령

각 블록은 해당 카드가 열리고 요청받은 경우에만 개별 실행한다. GUI-01과 OVEN-01은 상호 의존하지 않는다. 기존 Windows 초안과 실제 POS 데이터는 사용하지 않는다.

```text
$kino-task-runner 현석 GUI-01 한 건을 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘.
WIRE-02에 허용 행동 수집기를 연결해. G1·G2에서 두 초안, 알림과 직접 전환, 중단·복귀, 저장 ID 연결, 31번째 행동, 300초 경계, 잠금 후 늦은 응답을 검증해.
```

```text
$kino-task-runner 현석 OVEN-01 한 건을 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘.
DEMO-07에서 마지막 판 투입·6분·연장·직원 완료를 재생해. K1~K3에서 목적지별 전송 횟수, 타이머와 실측, 재시도와 상태 대조를 따로 검사해. 실제 배차와 앱 호출은 금지해.
```

```text
$kino-task-runner 현석 TRACE-01 한 건을 Codex로 구현하고 Claude Code 리뷰용 PR까지 올려줘.
GUI-01과 OVEN-01 결과를 합성 대역에 넣어. L1·L2에서 개인정보 차단, 중복·누락, 피크 중 필수 알림, 큐 포화와 제안 정정을 대조해. DB와 Host에 실제 연결하지 마.
```

TRACE-02는 TRACE-01·EVENT-01·SIM-24 병합과 보류 해제 뒤 격리 DB에서만 L1을 다시 검증한다. 자료 수집과 훈련을 시작하지 않는다. 후속 KDS·SYNC·LOAD·EXT·WIRE-04는 작업표의 독립 승인 조건을 따른다.

### 성근 · Agent부터

```text
/kino-task-runner 성근 EVAL-01 한 건을 Claude Code로 구현하고 Codex 리뷰용 PR까지 올려줘.
내 요청과 수락 범위를 확인하고 EVAL-00 및 WORLD-01의 합성 사례로 대상·의도·확인·금지 호출과 질문률을 평가해.
실제 GUI·DB·Redis·외부 LLM을 기다리지 말고 기존 AF-03 재생 입력을 사용해. 업무 계산과 앱 수집 코드를 만들지 마.
L2의 무응답과 거절, 실측 결측을 구분해. GUI 수집기는 현석 담당이야.
다음 CTX-02에서 추가할 근거를 실패 사례 ID로 인계해. 이번 PR에는 다음 카드의 구현을 섞지 마.
```

- Claude Code 예시의 역할은 성근이 선택한다. Codex로 구현하는 경우 `$kino-task-runner`와 Claude Code 리뷰를 쓴다. 본인의 명시적 실행 요청이 있는 카드만 `accept_on_claim`에 따라 `--accept-assignment 성근`으로 예약한다.
- 다음은 CTX-02 → PROMPT-01 → INTENT-01 → TOOLS-01 순으로 가능한 카드부터 진행한다. CTX-02는 화면 수집 없이 합성 입력으로 동작한다. TOOLS-01은 공개 서비스 대역을 호출한다. 업무 계산과 도구를 함께 구현하지 않는다.
- WIRE-01·CTX-02·AF-03 병합 후 WIRE-03에서 Host를 합성 연결로 시험하고 공개 호출 규격·취소와 실패 사례를 현석에게 전달한다. 모델·인증·DB 인프라 승인은 관련 카드별로 확인한다.

### 합류와 중단 기준

- 계약 생산자는 입력·성공·실패 예시와 검증 명령을 전달한다. 소비자는 병합 SHA를 확인하고 연결한다. 다른 담당자의 브랜치나 생성물을 복사하지 않는다. 같은 파일 변경은 분리한다.
- WIRE-04는 현석이 맡는다. WIRE-02·03, AUTH-01·EVENT-01과 D07 다중 서버 전달·위임 검토와 격리 시험 승인 전에는 보류한다. 운영 Redis의 용도를 임의로 늘리지 않는다.
- 각각 요청받은 한 건을 검증하고 `./kino check`와 해당 카드의 추가 검사를 실행한다. 완료 기록과 PR을 함께 올린다. 병합 지시가 없으면 PR과 SHA를 공유하고 멈춘다. 리뷰와 필수 검사를 통과한 뒤 병합하고 최신 main에서 다음 후보를 조회한다.

## 여섯 업무 인계

- SIX-01의 결정은 완료됐다. 구현 완료와 병합은 #129에서 확인한다. 다른 카드의 담당 수락은 본인 근거가 필요하다.
- 현석의 QA-01·WORLD-01·CLOSE-01·EXT-03은 병합됐다. DEMO-01~07은 병합됐다. 성근의 EVAL-01과 현석의 WIRE-01은 독립적이다.
- 첫 카드 이후에는 `./kino tasks milestone 담당자 M번호 --json`의 `next`와 `accept_on_claim`을 따른다. 직접 요청받은 범위의 후보만 예약하고 보류된 정책이나 비용·권한을 대신 결정하지 않는다. 두 담당자를 함께 넣은 `loop`는 한 건만 반환하므로 두 세션은 각각 `--owner` 한 명으로 조회한다.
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
