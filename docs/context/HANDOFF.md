# 작업 인계와 재개

[ADR-033 · 매장 운영 15개 결정](../decisions/ADR-033-store-policies.md) 현석 담당 24건은 이 결정과 작업표를 함께 읽는다. 조리 시작 시 차감하던 기존 합성 시험과 구분한다. 타이머만 만료되면 재고는 예약 상태다. 완료 후 취소는 사유 입력 없이 폐기 여부만 확인한다. 운영 DB 변경·배포·실기 검증은 별도다.

## 현석 잔여 38건

[업무 상태와 기술 검증](../architecture/domain-state.md) · [개발 순서](../roadmap.md#지금-시작할-일) · [작업표](../../tasks/backlog.json) · [ADR-032](../decisions/ADR-032-domain-state-plan.md)

WIRE-01·02, GUI-01, OVEN-01, TRACE-01, 마감 4건과 SIM-01~35는 합성 범위에서 끝났다. [기존 44건](../../tasks/release-loop.md#현석-가상-매장-44건)의 실행·병합 지시는 후속 38건과 별도로 분리한 사전 검증 4건에 적용하지 않는다. 아래 첫 지시문은 조회만 한다.

```text
$kino-project-manager 현석의 남은 업무 상태·비동기 전달 계획을 확인해 줘.
AGENTS.md, docs/context/PROJECT.md, docs/architecture/domain-state.md, tasks/README.md를 읽어.
최신 main의 ./kino tasks context, ./kino tasks board, ./kino tasks next 현석과 열린 PR을 대조해.
사전 검증 4건과 원래 38건을 나눠서 완료·진행·선행 대기·보류를 구분하고 첫 후보의 ID, 선행, hold와 필요한 증거를 알려줘.
후보가 없다면 먼저 해소할 조건과 담당만 보고해. 예약, 보류 해제, 구현, 외부 전송은 하지 마.
```

### 사전 검증 네 건

[저장 설계](../architecture/domain-storage.md), [전달 순서](../architecture/domain-events.md), [조회 계약](../contracts/domain-context.md)을 먼저 읽는다. DATA-01과 FACT-01은 서로 독립적이다. DATA-01 뒤 RELAY-01과 TICKET-01이 열린다. 이 계획이 main에 반영된 뒤 **구현을 요청받았을 때만** 아래 문구를 사용한다.

```text
$kino-task-runner 현석의 사전 검증 중 현재 가능한 한 건을 Codex로 구현하고 Claude Code 독립 리뷰용 PR까지 진행해 줘.
./kino tasks context, ./kino tasks board, ./kino tasks next 현석과 열린 PR을 대조해.
대상은 DATA-01, RELAY-01, TICKET-01, FACT-01 네 건뿐이야. 진행 중인 예약이 있으면 인계와 최신 SHA를 먼저 확인해.
첫 후보가 범위 밖이면 자동으로 다른 제품 작업을 열지 마. ./kino tasks show ID와 보류·전체 선행을 확인한 뒤 한 건만 예약해.
DATA-01은 현재 마이그레이션에 시험 스키마를 분리하고 두 매장·동시 개정·응답 유실·원장 복구를 검증해.
RELAY-01은 직접 조회 기준선을 먼저 기록하고 소비자 둘, 중단, 임대 만료, 큐·계측 장애를 시험해.
TICKET-01은 연장 전 타이머, 수동 완료 경합, 목적지 변경을 같은 입력으로 비교해.
FACT-01은 문서·합성 예시로 시작해. 공유 모델·타입 변경 전에 성근의 호환성 검토 근거를 확인해. 근거가 없으면 공유 계약을 바꾸거나 완료 처리하지 마. 42번 선택과 43번 접수, 수금·실측 미확인, 권한 철회를 검증하고 v1 호환성과 성근 인계 예시를 남겨.
해당 카드의 실패를 먼저 재현해. 합성 데이터와 실행별 폐기형 로컬 시험 자원만 써. 기존 DB·실채널·장치·운영 계정·Agent 코드는 건드리지 마.
시험용 인스턴스와 역할·볼륨은 생성 ID가 이번 실행과 일치할 때만 성공·실패 모두 회수해. 실패 시 미회수 목록을 보고해.
./kino check와 카드별 verify를 실행하고 실제 명령·결과·미실행 범위·복구 방법을 남겨. 비교용 선택 의존성 없이 검사가 건너뛰어졌다면 검증 완료로 쓰지 마.
완료 기록은 해당 ID 한 건만 남겨. 최신 SHA의 Claude 리뷰·CI를 확인하고 별도 지시 전에는 병합하지 마.
```

### 원래 38건

기존 보류와 검증 대기 SHA는 유지한다. 승인이 필요한 항목은 [미결정 목록](../decisions/open-questions.md)과 카드 근거를 함께 확인한다. `depends_on`이 줄어도 `hold`가 남아 있으면 예약하지 않는다.

구현 요청이 있을 때 작업표가 허용한 ID로 아래 꺾쇠 부분을 바꿔 사용한다.

```text
$kino-task-runner 현석 <카드 ID> 한 건만 Codex로 구현하고 Claude Code 독립 리뷰용 PR까지 진행해 줘.
최신 main에서 ./kino tasks show <카드 ID>와 담당·선행·보류·열린 PR을 대조해. 막혔으면 원인과 필요한 근거를 보고해.
docs/architecture/domain-state.md의 해당 상태·비교 기준과 docs/virtual-store-plan.md의 SIM 사례를 먼저 찾아.
실패를 먼저 재현하고 scope 안에서 수정해. 주문 개정, 두 매장 격리, 재전달·재시작, 비서 중단 중 수동 처리를 관련 경로에서 대조해.
EVENT-01은 일회용 시험 DB에서 Procrastinate와 직접 조회, OpenTelemetry 켬·끔·중단을 각각 비교해. 실패해도 이번 실행에서 만든 일회용 PostgreSQL 인스턴스만 DB·역할과 함께 폐기해. 기존 인스턴스와 역할은 사용하거나 변경하지 마. 공통 DB 변경 필요사항은 성근에게 인계해.
KDS-03은 시험용 어댑터에서만 python-statemachine과 기존 함수를 대조해. ORD-07과 KDS-03에서 D02 미결 집계·외부 동기화 규칙을 가정하지 마.
WIRE-04는 FACT-01을 Core 조회에 연결하고 권한과 개정을 재검사해. 두 기기 복구와 진단 실패를 분리해. SYNC-01은 준비 통지 경합과 결과 불명을 모의 수신기로 검사해.
해당 카드에 필요한 비교만 해. 합성 데이터만 사용해. 실매장 개인정보, 운영 DB, 실채널·실기기 조작과 배포는 이 지시에서 제외해. 별도 승인이 필요한 검증은 보류로 남겨.
Agent Task State, LangGraph, Context Builder, 의도 분석, MCP와 성근의 OBS-01은 변경하지 마.
카드 verify와 ./kino check를 실행하고 입력·결과·미검증·복구·성근 인계 자료를 PR에 기록해.
합성 성공만으로 실기 카드를 완료하지 마. 최신 SHA에서 Claude 리뷰와 CI를 확인하고 별도 병합 지시 전에는 PR에서 멈춰.
```

- [대조표](../architecture/domain-state.md#현석-38건-대조표)의 내부·병행·환경 구분으로 보류를 해제하지 않는다. 공유 DB·권한·저장 경계는 기존 검토를 지킨다. 계획 PR에서는 완료 기록을 만들지 않는다.
- DESK-01은 [#127](https://github.com/KINO-TEAM/kino/pull/127) 초안과 작업표의 검증 SHA를 보존한다. 동일 업무를 새 PR로 중복 예약하지 않는다.

## ORCA 병렬 개발

[ADR-026](../decisions/ADR-026-parallel-development.md) · [개발 순서](../roadmap.md) · [작업표](../../tasks/backlog.json) · [예약 절차](../../tasks/README.md)

[AF-03](../../tasks/completed/AF-03.json)과 [BASE-09](../../tasks/completed/BASE-09.json)는 main에 있다. [점주·주방 연습 앱](../../apps/web/companion.md)은 합성 주문만 사용한다. 실기 검증 중인 [#127](https://github.com/KINO-TEAM/kino/pull/127)의 코드나 완료 기록을 다른 PR로 가져오지 않는다. 예전 AFT-01·AF-03 지시문은 실행하지 않는다.

두 사람은 각자 최신 main에서 시작하는 독립 작업 폴더와 ORCA 세션을 사용한다. 폴더를 만들 때는 각 환경의 작업 공간 지침과 [공통 절차](../../tasks/README.md)를 따른다. 아래 개별 명령은 단건 요청용이다. 역할 조합은 각자 바꿀 수 있다.

### 공통 계약은 현석이 먼저 구현

- 현석 담당 범위의 GUI ↔ Host, 주문 등 공유 데이터 계약은 현석이 Python 정본·생성 타입·통과 및 거부 입력·호환성 검사를 먼저 PR로 전달한다. 성근의 Agent·MCP 내부 계약이나 실행 코드를 대신 변경하지 않는다.
- PR에 **성근 인계** 항목을 두고 계약 버전과 필드 변화, 이전 버전 처리, 합성 예시·검사 명령, 소비 측 적용 위치 및 미검증 범위를 적는다. 병합 확인 후 main SHA·계약 링크와 적용 내용을 확인된 성근의 GitHub 계정에 해당 PR로 한 번만 알린다. 인계 시점의 담당과 GitHub 계정을 다시 확인한다. 기존 근거는 [담당 PR #91](https://github.com/KINO-TEAM/kino/pull/91)과 [#142](https://github.com/KINO-TEAM/kino/pull/142)다. 이미 안내했으면 중복하지 않고 계정 식별이 불명확하면 멘션 없이 인계 기록을 남긴다.
- 성근은 인계 전에는 합성 입력으로 독립 개발할 수 있다. 공통 계약 연결은 병합본 기준으로 한다. 인계는 업무 배정이나 수락 처리가 아니다. 현석의 다른 독립 작업은 회신을 기다리지 않는다.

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

### 현석 · 합성 사례 재사용

[WIRE-01](../../tasks/completed/WIRE-01.json)의 생성 타입·예시와 WIRE-02·GUI-01의 창 선택, OVEN-01의 K1~K3, TRACE-01의 L1·L2를 회귀 입력으로 사용한다. TRACE-02는 TRACE-01·EVENT-01·SIM-24·FACT-01과 D09·D13 조건 확인 후 격리 DB에서 검증한다. 기존 WIRE 계약을 임의로 늘리거나 실자료 수집·훈련을 시작하지 않는다.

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
- WIRE-04는 현석이 맡는다. WIRE-02·03, AUTH-01·EVENT-01·FACT-01과 D07 다중 서버 전달·위임 검토와 격리 시험 승인 전에는 보류한다. 운영 Redis의 용도를 임의로 늘리지 않는다.
- 각각 요청받은 한 건을 검증하고 `./kino check`와 해당 카드의 추가 검사를 실행한다. 완료 기록과 PR을 함께 올린다. 병합 지시가 없으면 PR과 SHA를 공유하고 멈춘다. 리뷰와 필수 검사를 통과한 뒤 병합하고 최신 main에서 다음 후보를 조회한다.

## 여섯 업무 인계

- SIX-01의 결정은 완료됐다. 구현 완료와 병합은 #129에서 확인한다. 다른 카드의 담당 수락은 본인 근거가 필요하다.
- 현석의 QA-01·WORLD-01·CLOSE-01·EXT-03은 병합됐다. DEMO-01~07은 병합됐다. WIRE-01은 완료됐고 성근의 EVAL-01은 본인 수락 후 진행한다.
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
