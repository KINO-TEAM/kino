# ADR-020 · 단일 비서의 실행 구성과 조회 도구 계약

> [ADR-038](ADR-038-openclaw.md) 이후 합성 비서 실행기는 OpenClaw로 변경했고 기존 실행 경로는 비교 검증용으로 유지한다.

Status: accepted, 2026-12-22 (KST). 오현석이 실행 구성과 AF-02 유지, AF-03 전 적용 순서를 확정했다. 구현 및 병합 여부는 Git 완료 기록으로 확인한다.

## Context

[AF-01의 비교](../architecture/af-01-runtime-comparison.md)는 LangGraph를 유지했다. [ADR-012](ADR-012-langgraph-agent-runtime.md)의 중단·재개와 Core 권한 경계를 유지하면서, 진행 중인 AF-02와 같은 합성 매장 질문에 도구를 선택하고 검증하는 공통 경로가 필요하다.

## Decision

- [ADR-019](ADR-019-agent-first.md)의 M6 순서를 AF-01 → AF-02 → [CLEAN-01~04](../../tasks/cleanup.md) → **AFT-01** → AF-03으로 보완한다. AF-02는 원래 범위로 끝내고, 별도 구현 PR에서 [도구 설계](../architecture/agent-tools.md)를 적용한다. AFT-01은 CLEAN-04까지 병합·검증한 뒤 별도 요청으로 시작한다. AF-03의 선행 기록에 AFT-01을 추가한다.
- LangChain `create_agent`가 단일 비서와 도구 선택을 구성한다. LangGraph가 같은 루프의 실행 기반이다. Pydantic은 도구 입력과 결과 검증에 사용한다. AF-02의 비교 경로를 보존하며 실행 루프를 중첩하지 않는다.
- 이번 결정은 모의 모델과 합성 조회 세 개까지다. 운영 쓰기·승인 권한·실모델·외부 전송·비용·재개 저장소·S1 재개는 승인하지 않는다. 거래 규칙은 Core에 남긴다.

## Alternatives and consequences

LangGraph 단독은 기존 대조군이다. PydanticAI와 Strands는 이번 실행 경로에 도입하지 않는다. 기존 LangGraph 기반을 유지하면서 도구 선택과 검증을 재사용하는 선택이다. 의존성과 회귀 검사 비용이 늘며 품질이나 속도 우위는 미측정이다. 기존 고정 버전과 충돌하면 무단 교체 없이 AFT-01을 보류하고 AF-02로 복귀한다.

## Evidence

2026-12-22 기획 대화에서 오현석이 “LangChain + LangGraph + Pydantic으로 확정”하고 “AF-02는 그대로 진행”하며 “AF-03 전에” 도구 구조와 실행 구성을 반영하도록 요청했다. [기존 결정의 구현 근거](../../tasks/completed/AF-01.json)와 [#106](https://github.com/KINO-TEAM/kino/pull/106)은 비교 범위에 한한다. 같은 날 오현석은 AFT-01 전에 ORCA가 CLEAN-01부터 CLEAN-04까지 순차 진행할 수 있도록 계획과 인계를 바꾸도록 요청했다. CLEAN과 AFT-01의 현석 배정은 계획상 제안이다.
