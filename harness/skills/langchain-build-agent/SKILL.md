---
name: langchain-build-agent
description: 키노 비서 평가 전용 LangGraph 그래프, 노드, 상태와 승인 후 재개 흐름을 구현할 때 사용한다.
---

[ADR-038](../../../docs/decisions/ADR-038-openclaw.md)에 따라 LangGraph는 `harness/evaluations/reference`에서만 유지한다. 새 합성 조회 비서는 OpenClaw를 사용한다. [키노 비서 설계](../kino-agent-builder/SKILL.md)에 따라 [LangChain 원본](../vendor/langchain/langchain-build-agent/SKILL.md)의 LangGraph 관련 부분만 참고한다.

- 단일 그래프에서 조회, 확인 대기, 실행, 결과 확인을 분리한다. ADR-017에 따라 쓰기는 건별 사람 확인과 업무별 권한을 모두 검증한다. Core 접근에는 허용된 업무 MCP 도구만 쓴다.
- Deep Agents, 외부 문서 MCP와 추적 서비스는 추가하지 않는다. 원본의 `submit_feedback`을 호출하거나 대화·도구 결과를 외부에 전송하지 않는다.
- 가짜 모델과 도구로 거절·중복 재개·권한 변경을 검증한다. 실제 저장과 복구를 시험했는지 따로 밝힌다.
