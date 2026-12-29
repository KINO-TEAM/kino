# ADR-038 · 합성 매장 비서의 OpenClaw 실행 경로

## Status

accepted, 2026-12-29 KST. 오현석 승인. 오현석이 OpenClaw 도입, 기존 조회 도구 재사용, 47건 비교 후 전환과 정리를 요청했다. [ADR-012](ADR-012-langgraph-agent-runtime.md)의 실행기 선택을 합성 조회 비서에 한해 대체한다. 기존 승인 대기·재개 실험은 평가용으로 보존한다. 쓰기와 승인 재개 이관은 보류하며, 추후 권한·건별 확인·멱등성과 재시작 후 복구를 별도로 검증한다. [D16](open-questions.md)의 실행기 선택을 갱신한다. [ADR-020](ADR-020-agent-tools.md)의 LangChain 실행은 비교용으로 남긴다. [ADR-021](ADR-021-agent-async-boundaries.md)의 비동기·도구 경계를 유지한다.

## Context

피크 시간에는 키노가 먼저 상황을 확인하되 조리 중인 점주의 화면을 불필요하게 가로막지 않아야 한다. 기존 합성 비서는 선택 주문, 최근 확정 주문, 주방 대기량을 조회할 수 있다. 주문의 기준 시각과 매장·사용자·창은 호스트만 확정한다.

## Decision

- 새 합성 비서는 [OpenClaw Agent Core](../../apps/agent-runtime/openclaw/worker.mjs)를 사용한다. 모델은 기존 오프라인 대역이다. 세 가지 도구의 이름, 입력 스키마와 버전은 KINO가 관리한다. 권한과 일치하는 도구만 제시하고, 실행 전에 허용 범위와 호출 ID를 다시 검사한다.
- 요청마다 Node 프로세스를 시작한다. OpenClaw는 모델 턴, 도구 호출과 결과 메시지를 관리한다. Python 호스트는 실행 시한과 취소, 조회 근거 검증, 최종 표시를 담당한다. 둘을 별도 에이전트 루프로 중첩하지 않는다. 장애 시 답변을 숨기고 주문 경로는 유지한다.
- [혼잡 제안](../../apps/agent-runtime/src/agent_runtime/orchestration/proactive.py)은 기본 꺼짐이다. 호스트가 확인한 새 신호에서만 조회한다. 사용자가 이미 질문 중이거나 다른 매장·세션이면 시작하지 않는다. 표시 직전에도 만료·거절·단절·판수 불일치를 확인한다. 조리시간 연장이나 일시중지를 **제안만** 한다. 영업 중단, 재개, 주문 취소나 배차를 실행하지 않는다.
- 호스트가 활성화 여부와 제안 승인 상태를 관리한다. 대화·고객 메모를 자동 저장하지 않는다. 같은 혼잡 구간에서 이미 표시한 제안은 해당 감시 객체에서만 기억한다. [대화 기반 정책 갱신](../dynamic-policy.md)은 여전히 설계안이다.

## Alternatives and consequences

LangChain과 LangGraph를 계속 실행하는 대안은 기존 결과를 보존하지만 같은 업무 판단에 두 실행기가 필요해진다. [평가 전용 경로](../../harness/evaluations/reference/)로 옮겨 비교와 품절 승인 실험은 유지한다. 호스트의 직접 Python 의존성은 Pydantic이다. Node 설치 용량과 요청별 프로세스 기동 비용이 추가된다. 운영 지연과 토큰 비용은 실모델로 측정하지 않았다.

OpenClaw 2026.12.22(MIT)는 별도 잠금 파일에 고정한다. 배포 패키지에 pg와 Kysely 등도 따라오므로 설치 스크립트를 끄고, Agent Core를 불러오기 전 Node 모듈 해석 단계에서 해당 DB 모듈 로딩을 차단한다. 이 검사는 네트워크 격리를 보장하지 않는다. 잠금 파일에는 MPL-2.0과 jszip의 MIT 또는 GPL-3.0-or-later 선택 조건도 있다. 운영 배포 전에는 전이 의존성의 라이선스 의무와 격리도 검토해야 한다.

이 결정은 합성 비서용이다. OpenClaw Gateway, 외부 모델·메신저, 일반 도구, 운영 POS, 운영 MCP 전송과 DB를 연결하지 않는다. 백그라운드 상시 실행이나 새 권한을 부여하지 않는다. [기존 MVP와 위임 목표](ADR-037-store-autonomy.md)는 유지한다.

## Evidence

- [재현 방법과 한계](../../apps/agent-runtime/README.md) · [비교 코드](../../harness/evaluations/openclaw.py) · [기존 AF-03 평가](../architecture/af-03-replay.md)
- 최초 비교에서 두 실행기의 47건이 동일했다. 두 경로에 있던 주문 번호 단독 질문의 한계를 [기존 영업일 확인 규칙](../../apps/agent-runtime/src/agent_runtime/world.py)으로 보완했다. 최종 결과는 46건 동일, 1건은 영업일 재질문, 예기치 않은 차이 0건이다. 기존 채점 기준과 대조군 점수는 바꾸지 않았다.
- [OpenClaw 실행 방식](https://docs.openclaw.ai/concepts/agent-loop) · [팀 공유 #282](https://github.com/KINO-TEAM/kino/issues/282)
