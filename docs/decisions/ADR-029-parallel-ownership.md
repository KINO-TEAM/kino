# ADR-029 · 매장 업무 구현과 Agent 개발 분담

Status: accepted, 2026-12-26 KST. 오현석이 매장 업무와 Agent를 나눠 병렬 개발하고 본인이 구현을 더 맡는 방향을 확정했다. 아래 카드 배치는 이 요청을 반영한 개발 계획이다. 성근의 개별 수락과 실환경 승인은 별도다.

## Context

[ADR-028](ADR-028-cloud-host.md) 이후에도 성근에게 마감 비교와 주문 복구, 이벤트 전달, 기기 알림과 Agent 구현이 함께 배정돼 있었다. GUI와 Host가 같은 화면 파일을 고치면 두 사람이 독립적으로 검증하기 어렵다.

## Decision

- 현석은 POS·주방·점주 앱, Windows 장치, 업무 모델·REST·Core 계산과 거래, 기기 실시간 연결을 맡는다. CLOSE-02·03, ORD-05, EVENT-01, WIRE-04, PUSH-01을 성근에게서 넘겨받고 DESK-03·04도 담당한다.
- 성근은 Agent Host, MCP Client·Server, 맥락 조립·의도 분석·프롬프트·기억·평가를 맡는다. DESK-02의 도구 조회 대조도 이 범위다. 인증·공통 DB 마이그레이션·운영 기반은 기존 담당을 유지하되 합성 Agent 시험의 선행으로 추가하지 않는다.
- WIRE-01은 두 경로의 공통 입력이므로 작업표 P0로 먼저 인계한다. 성근은 EVAL-01로 시작하고 M7 안에서 CTX-02 → PROMPT-01 → INTENT-01 → TOOLS-01 → WIRE-03 순으로 가능한 작업을 우선한다. 우선순위는 의존성이 아니다. [작업표](../../tasks/backlog.json)의 선행과 보류가 적용된다.
- [분담 아키텍처](../architecture/parallel-ownership.md)와 [ORCA 인계](../context/HANDOFF.md)가 담당 경계와 합류 기준을 설명한다. [ADR-026](ADR-026-parallel-development.md)의 본인 수락, Windows 대기와 카드별 PR 규칙을 유지한다.

## Alternatives and consequences

현석에게 매장 업무와 전달 경로를 함께 맡기면 성근은 모델·도구의 품질을 독립적으로 검증할 수 있다. 현석의 작업이 늘어나는 만큼 계약과 합성 예시를 먼저 전달한다. 인프라와 실기 승인이 늦어져도 합성 시험을 계속한다. 운영 연결은 별도로 검증한다.

## Evidence

- [기준 main #148](https://github.com/KINO-TEAM/kino/pull/148)과 2026-12-26 KST 현석의 후속 분담 요청. 운영 리소스 생성·모델 전송·실거래 승인은 포함하지 않는다.
- 기준 main의 미완료 63건 중 현석 35건, 성근 25건, 미정 3건을 현석 43건과 성근 20건으로 배정한다. 카드 수는 공수 추정치가 아니다. 진행 수치는 `./kino tasks context`에서 조회한다.
