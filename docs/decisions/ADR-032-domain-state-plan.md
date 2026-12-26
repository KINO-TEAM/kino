# ADR-032 · 현석의 38건에 업무 상태와 비동기 처리 검증 반영

Status: accepted, 2026-12-26 KST. 오현석이 여섯 업무 상태와 세 프레임워크를 현석 담당 계획에 반영하도록 결정했다. 적용 범위는 계획과 검증 기준이다.

## Context

[ADR-031](ADR-031-virtual-store.md)의 가상 매장 44건과 후속 감사 보완이 [기준 커밋](https://github.com/KINO-TEAM/kino/commit/f2699bc5d23dcabe21eb092b12cac307bca00c92)에 반영됐다. 현석의 나머지 38건에는 영속 저장, 권한, 복구, 외부 연동과 실측이 남았다. [이전 후보 비교](../architecture/integrated-store.md#7-기술-선택과-중단-기준)를 실제 카드의 검증 조건으로 좁힌다.

## Decision

- 현석이 주문·주방·결제 및 수금·배달 및 인계·예약·알림의 상태, 기기에서 관찰한 선택과 도메인 실행 근거를 담당한다. 여섯 상태의 설계와 기존 카드 연결은 [업무 상태와 전달 계획](../architecture/domain-state.md)을 따른다.
- EVENT-01에서 Procrastinate의 예약·재시도와 OpenTelemetry의 실행 계측을 검증한다. KDS-03에서 python-statemachine으로 주방 전이를 먼저 대조한다. WIRE-04에서 기기 갱신까지 추적한다. 기술별 통과·보류·복귀 근거를 남긴 뒤 적용 범위를 결정한다.
- 공통 계약은 현석이 먼저 정리해 인계한다. [ADR-029](ADR-029-parallel-ownership.md)에 따라 성근이 LangGraph 실행·재개, Agent Task State, Context Builder와 의도 판단, MCP 및 Agent 계측을 담당한다. 작업 예약 상태와 비서 실행 상태는 분리한다. 이 구분은 기존 책임의 경계만 설명한다. 공통 DB 요청 전달로 성근의 신규 작업 수락이나 운영 변경이 확정되지는 않는다.
- [기존 작업표](../../tasks/backlog.json)의 담당·선행·보류와 DESK-01 검증 SHA를 유지한다. 44건 일괄 병합 범위는 확대하지 않는다. S1~S8, PM4Py, Redis 운영 전환, 훈련을 재개하지 않는다.

## Alternatives and consequences

하나의 상태로 통합하면 주방 완료와 통지 수신, 배차와 인계가 뒤섞인다. 각각의 근거를 분리하면 조회 시 버전과 출처 대조가 필요하다. 기존 전이 함수와 Outbox 직접 조회를 비교 기준으로 보존한다. 실험 결과가 나쁠 때 라이브러리 없이도 같은 업무 규칙을 지켜야 한다.

## Evidence

- 오현석의 2026-12-26 요청에서 LangGraph 담당을 분리하고 남은 38건의 개발 계획·작업표·ORCA 지시문 갱신을 지정했다.
- [GUI와 업무 결정](ADR-030-gui-observation.md), [공개 조회 기준](../contracts/six.md), [합성 구현 대조표](../virtual-store-plan.md), [미결정 항목](open-questions.md). 거래 경계·DB 변경·운영 환경·실발송 결정은 각 카드의 기존 근거를 따른다.
