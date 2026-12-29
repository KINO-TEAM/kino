# KINO 개발 문맥

[피크 상황](../store-scenarios.md)과 [제품 범위](../product.md)를 함께 읽는다. [ADR-037](../decisions/ADR-037-store-autonomy.md)의 자율화 5단계는 장기 목표다. [정책 갱신](../dynamic-policy.md)·[학습](../agent-learning.md)·[비용 관리](../ai-cost-strategy.md) 제안으로 현재 업무 권한을 확대하지 않는다.

[KINO 문제 정의](../problem-definition.md)에서 매장 관찰, 제품 결정, 효과를 확인할 가설을 구분한다.

[여섯 업무의 완료 판정](../mvp-acceptance.md)과 `./kino tasks board --mvp`를 먼저 확인한다. DATA-01·RELAY-01·TICKET-01은 완료 기록이 있다. FACT-01은 #216의 검토와 공개 계약 대조를 확인한다. 과거 24·33·38·44·47건은 시점과 범위가 겹치므로 합산하지 않는다.

[기존 업무 상태와 검증 방법](../architecture/domain-state.md) · [ORCA 다음 단계](HANDOFF.md#현석-잔여-38건)

[현석의 47건 분리와 가상 개발 44건](../virtual-store-plan.md) · [ORCA 실행 지시문](../context/HANDOFF.md). 실제 진행률은 최신 main의 작업표에서 확인한다.

[GUI Observation과 Context 설계](../architecture/gui-observation.md) · [40개 결정 ADR-030](../decisions/ADR-030-gui-observation.md)을 먼저 대조한다. 기기 관찰은 현석, Host의 근거 선택은 성근이 맡는다.

[담당별 아키텍처와 인계 기준](../architecture/parallel-ownership.md) · [개발 분담 ADR-029](../decisions/ADR-029-parallel-ownership.md) · [ORCA 실행 순서](../context/HANDOFF.md)

[현석 33건과 데모 분리](../pos-demo-plan.md) 이후 [클라우드 비서 연결과 담당별 진행 순서](HANDOFF.md)를 확인한다.

비서 개발은 [Agent First의 M6 합성 검증 순서](../architecture/agent-first.md)와 [ORCA 지시문](HANDOFF.md)을 먼저 읽는다. S1은 보류 중이며 예약 기준은 최신 main 작업표다.

KINO는 음식점 사장님의 반복 업무를 줄이는 매장 비서와 POS를 함께 만든다. 첫 시험의 질문은 “기존 POS로 영업하면서 마감 차이가 난 주문을 더 빨리 찾을 수 있나?”다. 한 매장에서 기존 장부와 독립 자료를 읽기 전용으로 대조한다. 같은 주문을 다시 입력해야 하거나 비교 기준이 다르면 이유를 표시하고 도입을 보류한다.

[현재 MVP와 개발 분담](../mvp-six.md)을 먼저 대조한다. 현석은 POS·업무 서비스, 성근은 Agent·MCP·공통 기반을 맡는다. Redis는 대화 참조용이며 실제 파인튜닝은 후속 결정이다.

## 새 작업창에서 시작하기

1. [공통 지침](../../AGENTS.md)에서 요청 범위와 역할을 확인한다. 해당 요청과 PR 본문에서 구현·검증 역할을 확인한다. 역할이 불명확하면 조회만 하고 묻는다. [Orca 설정](../development.md#orca에서-처음-연결하기)이나 계정만으로 역할을 지정하지 않는다.
2. [Architecture Baseline v1.0](../architecture/baseline-v1.md)에서 합의와 미결을 구분하고 [KINO 장기 기억](MEMORY.md)에서 현장 시험과 제품 시연의 차이, 기존 검증 범위를 확인한다. 매장 정책은 [매장 업무](STORE.md), 시뮬레이터와 비서 설계는 [상태와 맥락](STATE.md)에서 필요한 절만 읽는다. 이 문서들은 과거 요청이나 계획을 새 실행 승인으로 넘기지 않는다.
3. [현재 단계](CURRENT.md)에서 담당과 선행 조건을 대조한다. 셸을 쓸 수 있는 구현 세션은 저장소 루트에서 `./kino tasks context`를 실행한다. 검증 전용 세션은 [인계 절차](HANDOFF.md)의 읽기 전용 경로를 따른다.
4. [실행 경계](CONSTRAINTS.md)를 확인한다. 작업과 관련된 행의 원문만 더 읽는다. [문서 지도](../index.md)에서 나머지 자료를 찾을 수 있다.

| 확인할 내용                                        | 먼저 열 문서                                                                                                      |
| -------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 피자 옵션·반반·세트와 주문 수정 시 원래 가격 유지  | [제품 범위](../product.md) · [주문 수정 결정](../decisions/ADR-014-order-edits-and-contacts.md)                   |
| 마감 비교 입력·검증 사례와 M6~M9 순서              | [출시 계획](../superpowers/plans/2026-12-20-release-readiness.md)                                                 |
| 매장 로그인·점주 PIN·AI 승인·재고·프린터·복구 목표 | [운영 결정 12개](../decisions/ADR-017-release-operations.md)                                                      |
| 매장 세계관·반복 업무·발화 검증                    | [비서 설계](../architecture/store-assistant.md) · [평가](../architecture/assistant-evaluation.md)                 |
| 제품 속 비서가 화면과 주문 문맥을 해석하는 방법    | [LangGraph 결정](../decisions/ADR-012-langgraph-agent-runtime.md) · [비서 설계](../architecture/agent-context.md) |
| 개발자의 다음 작업·검사·재개                       | [작업표](../../tasks/backlog.json) · [실행 절차](../../tasks/README.md) · [인계](HANDOFF.md)                      |

공유 문서는 합의한 방향과 근거를 담는다. 개인 대화 내역이나 세션 메모리 복사 없이도 다음 작업자가 판단할 수 있게 한다. 프로젝트 방향이 바뀌면 관련 정본과 이 문서의 연결을 같은 PR에서 갱신한다.
