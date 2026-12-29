# Knowledge map

[피크 시나리오](store-scenarios.md) · [현재 MVP와 장기 목표](product.md) · [ADR-037](decisions/ADR-037-store-autonomy.md)

[업무 위임](agent-autonomy.md) · [대화로 바꾸는 기준](dynamic-policy.md) · [매장별 학습](agent-learning.md) · [AI 비용 평가](ai-cost-strategy.md)

[KINO 문제 정의](problem-definition.md) · 매장에서 반복되는 확인 업무와 첫 현장 시험

[MVP 6개 업무의 완료 판정과 코드 근거](mvp-acceptance.md) · [ADR-034](decisions/ADR-034-mvp-acceptance.md) · [담당별 잔여 작업 조회](../tasks/README.md)

[ADR-036 · 혼잡·예약·영업 시작·실사·할인 운영 기준](decisions/ADR-036-store-followup.md)

[ADR-035 · 주문·재고·알림과 장애 대응 26개 결정](decisions/ADR-035-store-actions.md)

[ADR-033 · 매장 운영 15개 결정](decisions/ADR-033-store-policies.md) — 현석 담당 24건의 현재 기준.

[합성 주문의 수정 승인·수금·복구 계약](contracts/order-reconciliation.md)

[DB와 복구](architecture/domain-storage.md) · [사건과 워커](architecture/domain-events.md) · [Context 계약](contracts/domain-context.md) · [선행 재편](roadmap.md#선행-관계를-옮긴-이유)

[현석의 원래 38건과 여섯 업무 상태](architecture/domain-state.md) · [세 기술의 검증 결정](decisions/ADR-032-domain-state-plan.md) · [ORCA 후속 지시문](context/HANDOFF.md#현석-잔여-38건)

[현석의 47건 분리와 가상 개발 44건](virtual-store-plan.md) · [ORCA 실행 지시문](context/HANDOFF.md). 실제 진행률은 최신 main의 작업표에서 확인한다.

[GUI Observation과 Context 설계](architecture/gui-observation.md) · [40개 결정 ADR-030](decisions/ADR-030-gui-observation.md) · [ORCA 작업 인계](context/HANDOFF.md)

[서울 Lightsail 개발 서버 · 데이터 이전 · Electron POS](lightsail-pos.md)

[담당별 아키텍처와 인계 기준](architecture/parallel-ownership.md) · [개발 분담 ADR-029](decisions/ADR-029-parallel-ownership.md) · [ORCA 실행 순서](context/HANDOFF.md)

[ADR-028](decisions/ADR-028-cloud-host.md) · [GUI와 Agent Host의 Context 계약](contracts/gui-agent-context-v1.md) · [WIRE 개발 순서](roadmap.md#클라우드-비서-연결-순서)

[주문 HTTP 계약과 SIX-01 인계 기준](contracts/pos-agent-v1.md) · [Supabase 데모 개발 순서와 현석 35건 재개 조건](pos-demo-plan.md) · [데모 POS 연결](pos-demo.md) · [전용 DB 준비](supabase-demo.md)

[데모와 운영 검증 분리](decisions/ADR-027-demo-boundary.md) · [병렬 개발과 Windows 실기 대기](decisions/ADR-026-parallel-development.md) · [현재 순서](roadmap.md) · [담당별 ORCA 시작 지시문](context/HANDOFF.md)

[Windows POS · 독립 창과 MCP 동기화, 성능 측정](architecture/desktop.md) · [담당과 시험 결정](decisions/ADR-025-windows-practice.md) · [DESK-01 시험 절차](architecture/desk-01-readiness.md) · [Electron 채택 근거](decisions/ADR-023-electron-pos.md)

**현재 합성 비서** — [OpenClaw 도입 결정](decisions/ADR-038-openclaw.md) · [실행과 비교 방법](../apps/agent-runtime/README.md)

**비서 개발의 첫 단계** — [Agent First 실행 계획](architecture/agent-first.md) · [ADR-019](decisions/ADR-019-agent-first.md) · [도구 설계](architecture/agent-tools.md) · [ADR-020](decisions/ADR-020-agent-tools.md) · [B안의 비동기 실행과 확장 경계](decisions/ADR-021-agent-async-boundaries.md) · [저장소 정리](../tasks/cleanup.md) · [ORCA 지시문](context/HANDOFF.md). 단일 비서를 합성 주문으로 검증한 뒤 필요한 만큼 확장한다.

[MVP 여섯 업무 · 공통·현석·성근 개발 분담](mvp-six.md) · [ADR-024](decisions/ADR-024-mvp-six.md)

[통합 아키텍처 · 관찰에서 업무 제안까지](architecture/integrated-store.md)에서 실시간 처리와 후속 검증 범위를 확인한다.

[KINO Architecture Baseline v1.0](architecture/baseline-v1.md) · [통합 상태와 업무 학습 결정](decisions/ADR-018-integrated-store-state.md) · [미결정 사항](decisions/open-questions.md)

[개발 문맥](context/PROJECT.md) · [KINO 장기 기억](context/MEMORY.md) · [현재 단계 확인](context/CURRENT.md) · [작업 인계](context/HANDOFF.md) · [실행 경계](context/CONSTRAINTS.md)

[목표와 완료 기준](goals.md) · [단계와 의존성](roadmap.md) · [출시 준비 계획](superpowers/plans/2026-12-20-release-readiness.md) · [구현 근거](project-status.md) · [담당별 다음 작업과 인계](../tasks/README.md)

| 작업                                 | 먼저 읽을 정본                                                                                       |
| ------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| 매장 업무·인원·포장 예외             | [피자 매장의 하루](context/STORE.md)                                                                 |
| 시뮬레이터·상태 계산·비서 판단       | [상태와 맥락](context/STATE.md)                                                                      |
| 제품 기능·범위 확인                  | [제품 기획](product.md)                                                                              |
| 실행 환경·의존 방향                  | [아키텍처](architecture/overview.md)                                                                 |
| 모듈 책임·소유 데이터                | [도메인](architecture/domains.md)                                                                    |
| 폴더 자리·모듈 계층                  | [레포 폴더 구조](architecture/repo-layout.md)                                                        |
| 합성 주문의 시점별 피자 대기량       | [피자](pizza-replay.md) · [하루](day-replay.md) · [변형](scenario-replay.md)                         |
| 주문·취소·상태 전이                  | [런타임](architecture/runtime.md)                                                                    |
| 권한·장애·데이터 격리                | [보안과 복구](architecture/security-reliability.md)                                                  |
| 결정 배경                            | [기본 ADR](decisions/ADR-001-baseline.md)                                                            |
| 팀 작업 규칙                         | [ADR-002](decisions/ADR-002-team-workflow.md)                                                        |
| PR별 구현·리뷰 도구 선택             | [ADR-009](decisions/ADR-009-ai-roles.md)                                                             |
| 로컬 개발 DB                         | [ADR-003](decisions/ADR-003-local-dev-database.md)                                                   |
| 목표 우선순위                        | [ADR-004](decisions/ADR-004-goal-priority.md)                                                        |
| API 계약·POS 타입 생성               | [ADR-013](decisions/ADR-013-python-api-contracts.md)                                                 |
| 주문 생성 트랜잭션                   | [ADR-015](decisions/ADR-015-order-transaction.md)                                                    |
| 주문 수정·연락처                     | [ADR-014](decisions/ADR-014-order-edits-and-contacts.md)                                             |
| ID·금액·시간 규칙                    | [ADR-005](decisions/ADR-005-id-money-time.md)                                                        |
| 백엔드 스택·1차 담당                 | [ADR-006](decisions/ADR-006-backend-stack-and-owners.md)                                             |
| 화면 부품 라이브러리·글꼴            | [ADR-007](decisions/ADR-007-ui-library-font.md)                                                      |
| 매장 권한·격리                       | [ADR-008](decisions/ADR-008-access-and-store-isolation.md)                                           |
| 공통 쓰기·멱등 기록                  | [ADR-010](decisions/ADR-010-shared-writes.md)                                                        |
| 데스크톱 POS 연습 화면 제안          | [ADR-011](decisions/ADR-011-pos-preview.md) · [전화 대기창](../apps/web/phone.md)                    |
| 연습용 주문 장부                     | [기간 조회와 내보내기](../apps/web/ledger.md)                                                        |
| 예약 주문 연습                       | [예약과 주문 전환](../apps/web/reservations.md)                                                      |
| 취소 연습                            | [주문 취소와 이력](../apps/web/cancellation.md)                                                      |
| 공통 기반 사용법                     | [Business Core 안내](../packages/business-core/README.md)                                            |
| 메뉴·주문 API 초안                   | [계약 초안 v1](contracts/menu-orders-v1-draft.md) · [연습 수금 조건](audit-payment.md)               |
| 비서 도구 로컬 실험                  | [도구 계약](contracts/local-assistant-tools.md)                                                      |
| 외부 주문·영수증 예행                | [로컬 어댑터](contracts/local-adapters.md)                                                           |
| 메뉴·옵션 Python 모델                | [POS 대조표](../packages/contracts/README.md)                                                        |
| 주문 Python 모델                     | [주문 생성·조회 계약](../packages/contracts/orders.md)                                               |
| 메뉴·주문 DB 설계 초안               | [테이블 설계](architecture/menu-orders-schema-draft.md)                                              |
| 개발용 메뉴 시드                     | [fixtures/seed](../fixtures/seed/README.md)                                                          |
| 후속 16건 담당과 모의 검증           | [ADR-016](decisions/ADR-016-local-validation.md)                                                     |
| 제품 AI 비서 프레임워크              | [ADR-012](decisions/ADR-012-langgraph-agent-runtime.md)                                              |
| 매장 세계관·업무 맥락·기억·반복 제안 | [여섯 과제 설계](architecture/store-assistant.md)                                                    |
| 프롬프트와 발화 평가                 | [지침 초안](architecture/assistant-prompts.md) · [평가와 사례](architecture/assistant-evaluation.md) |
| 비서 컨텍스트 설계안                 | [문맥 구성과 실행 경계](architecture/agent-context.md)                                               |
| 비서 의도 해석·평가                  | [업무 지침과 비교 사례](architecture/agent-intent.md)                                                |
| 매장 운영 12개 결정과 출시 기준      | [ADR-017](decisions/ADR-017-release-operations.md)                                                   |
| 불확실한 정책                        | [미결정 목록](decisions/open-questions.md)                                                           |
| 설치·PR·검증                         | [개발 가이드](development.md)                                                                        |
| 주문 입력과 공통 코드 점검           | [2026-12-29 점검 기록](cleanup/2026-12-29-consistency.md)                                            |
| 현재 검사 증거                       | [검증 보고](verification.md)                                                                         |

제품 사실은 product, 현재 설계는 architecture, 선택 근거는 ADR, 실제 계약은 향후 contracts 패키지가 정본이다. OpenAPI/TS 생성물을 수동으로 중복 관리하지 않는다. 도메인 문서가 커지면 해당 코드 옆으로 옮기고 이 지도에서 링크한다.

## 매장 운영 회귀 검증

[PostgreSQL 재연결·격리](restart-checks.md) · [직원 실측과 재고](audit-orders.md) · [혼잡·마감 제안](pressure-and-closing.md) · [구독과 재조회](contracts/subscription-evidence.md) · [포장 접수 결과 확인](contracts/order-recovery.md)
