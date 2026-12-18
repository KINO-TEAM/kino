# ADR-012 키노 AI 비서의 실행 프레임워크로 LangGraph 채택

Status: accepted, 2026-12-19 (KST). 오현석 승인. 결정 범위는 제품 AI 비서의 실행 프레임워크다. 런타임 구현은 후속 작업이다.

## Context

사장님이 키노에게 여러 단계의 일을 맡기면, 키노는 어디까지 진행했는지 보여 주고 사람의 확인을 기다렸다가 작업을 이어가야 한다. 기다리는 동안에도 직원은 POS에서 주문을 받을 수 있어야 한다. 승인 대기 중 주문이나 메뉴 상태가 바뀔 수도 있다.

## Decision

[Agent Runtime](../architecture/repo-layout.md)의 작업 흐름을 Python LangGraph로 구성한다. 그래프는 도구 선택, 확인 대기, 재개, 결과 보고를 조정한다. 업무별 계산과 변경은 [Core API](../architecture/overview.md)의 허용된 MCP 도구를 통해 REST와 같은 Application Service가 처리한다.

- **권한과 승인** — [D04](open-questions.md)가 정해지기 전에는 사람이 확인한다. Core는 실행 직전에 인증된 행위자와 매장, 업무 권한, 승인 대상·입력·만료, 최신 상태를 다시 검사한다. 그래프의 재개 신호만으로 권한을 부여하지 않는다.
- **중단과 복구** — LangGraph는 재개 시 중단했던 노드를 처음부터 실행할 수 있다. 승인 대기와 실제 변경을 분리한다. 동일 작업에는 같은 멱등 키를 쓰고, 응답이 유실되면 [ADR-010](ADR-010-shared-writes.md)에 따라 결과부터 확인한다. 체크포인트에 저장된 진행 단계만으로 거래 성공을 판단하지 않는다.
- **격리** — Runtime은 운영 DB 자격 증명을 갖지 않으며 DB 드라이버나 Business Core를 직접 사용하지 않는다. 체크포인트 저장 방식도 이 경계를 지켜야 한다. AI가 중단돼도 POS 핵심 거래는 계속 동작해야 한다.

### 첫 검증 제안

단일 에이전트로 시작해 연습 데이터에서 다음 흐름을 확인한다. 예시는 “페퍼로니 피자를 품절 처리해 줘”라는 요청이다.

1. 대상 메뉴를 확인하고 현재 상태와 변경안을 POS에 표시한다. 이름이 모호하면 사용자에게 대상을 묻는다.
2. 확인을 기다리는 동안 POS에서 다른 주문을 받는다. 거절하면 변경 없이 종료한다.
3. 승인 후 Core가 권한과 상태를 재검사한다. 승인한 내용과 달라졌다면 변경을 멈추고 최신 내용을 보여 준다.
4. 변경 후 Core에서 결과를 확인하고 보고한다. 재개 요청이 중복되거나 응답이 유실돼도 변경이 한 번만 기록되는지 검사한다.

비서 창과 캐릭터에는 실제 진행 단계에 맞춰 조회 중, 확인 대기, 처리 중, 완료 또는 확인 필요를 표시하는 방안을 검토한다.

## Alternatives and consequences

Pydantic AI의 도구 승인 기능도 검토했다. 키노는 승인 전후의 분기와 장애 후 재개 지점을 하나의 그래프로 표현하고 각 경로를 검증하기 위해 LangGraph를 선택했다. 그만큼 실행 상태 관리와 중복 재개 테스트가 필요하다.

LLM 제공자, 라이브러리 버전, MCP 서버 구현체, 체크포인트 저장소·보존 기간, 화면 전송 방식과 다중 에이전트 도입은 미정이다. [D04와 D09](open-questions.md)는 별도로 검토한다.

## Evidence

2026-12-19 프로젝트 대화에서 오현석이 프레임워크 비교 후 LangGraph 채택과 Git·Notion 기록을 요청했다. [LangGraph 중단과 재개](https://docs.langchain.com/oss/python/langgraph/interrupts), [체크포인트](https://docs.langchain.com/oss/python/langgraph/persistence), [KINO 보안과 복구](../architecture/security-reliability.md)를 참고한다.
