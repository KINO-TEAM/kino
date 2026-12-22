# ADR-021 · AFT-01의 비동기 실행과 Context·Tool 확장 경계

Status: accepted, 2026-12-22 (KST). 오현석이 AFT-01에 비동기 처리와 두 확장 인터페이스를 보강하는 방향을 승인했다. 구현은 별도 작업이다.

## Context

전화 주문을 보며 비서에게 질문한 뒤 창을 바꾸거나 새 주문을 받을 수 있다. [ADR-020](ADR-020-agent-tools.md)의 호스트 권한과 세 조회 계약을 유지하면서 응답 대기 중에도 POS를 사용할 수 있어야 한다. 맥락 수집 방식과 업무별 도구 목록은 계속 달라질 수 있다.

## Decision

B안을 목표 구조로 삼는다. [실행 설계](../architecture/agent-tools.md)에 따라 단일 비서가 요청별 비동기 실행, ContextProvider, ToolRegistry와 ToolExecutor를 통해 합성 자료를 읽는다. 질문 시점을 고정하고, 취소·만료·권한 및 대상 변경 뒤 늦게 도착한 결과를 폐기한다.

AFT-01 한 건에서 합성 화면 제공자 하나와 기존 조회 세 개로 교체 가능성을 검증한다. AF-02를 보존하고 AF-03에서 비교한다. CTX-02·PROMPT-01의 순서와 MEM-01의 보류를 유지한다. 실모델·실제 POS·Windows UI Automation·외부 API 연결, 쓰기, S1 재개는 승인 범위 밖이다.

## Alternatives and consequences

고정된 대조군은 단순하지만 자료원 교체와 응답 경합을 검증하기 어렵다. 전체 관리자 계층을 먼저 만들면 미정인 맥락과 기억 정책까지 고정하게 된다. 이번에는 두 경계의 대역 교체와 취소·시간 제한 시험 비용을 감수한다. 속도 개선 여부와 운영 한도는 미확인이다. 실패하면 추가 경로를 끄고 AF-02와 기존 잠금으로 복구한다.

## Evidence

2026-12-22 기획 대화에서 오현석이 기존 계획과 ORCA 지시문에 “AFT-01에 비동기 처리랑 Context·Tool 확장 인터페이스 보강”을 요청했다. [AF-02](../../tasks/completed/AF-02.json)와 [CLEAN-04](../../tasks/completed/CLEAN-04.json)는 선행 검증 근거다.
