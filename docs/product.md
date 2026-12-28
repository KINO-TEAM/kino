# Product scope

[문제 정의와 검증할 가설](problem-definition.md) · [목표와 완료 기준](goals.md)

[ADR-033 · 매장 운영 15개 결정](decisions/ADR-033-store-policies.md) 직원 완료 때만 재고를 차감한다. 완료 후 취소는 사유 없이 폐기 여부만 확인한다.

[GUI Observation과 Context 설계](architecture/gui-observation.md) · [40개 결정 ADR-030](decisions/ADR-030-gui-observation.md)에 따라 마지막 판 투입 기준으로 준비 통지를 예약한다. 검증과 승인이 끝난 채널만 자동 발송하며 그전에는 모의 또는 수동으로 처리한다. 실제 완료 시각은 직원 확인으로만 기록한다.

**비서 개발의 첫 단계** — [Agent First 실행 계획](architecture/agent-first.md) · [ADR-019](decisions/ADR-019-agent-first.md) · [도구 설계](architecture/agent-tools.md) · [ADR-020](decisions/ADR-020-agent-tools.md) · [ORCA 지시문](context/HANDOFF.md). 단일 비서를 합성 주문으로 검증한 뒤 필요한 만큼 확장한다.

## Vision

Kino는 음식점 사장님의 반복 업무와 관리 부담을 줄이는 24시간 상주형 AI 직원을 목표로 한다. 매장 상태를 관측하고, 필요한 업무를 판단하고, 허용된 권한 안에서만 실제 업무를 실행한다. 자체 POS GUI는 이 AI 직원이 일하는 기반이며 AI 없이도 핵심 업무가 돌아가야 한다.

[한 매장의 학습 범위](decisions/ADR-018-integrated-store-state.md)는 최소 입력과 자연어 대화로 시작해 관찰과 확인으로 매장 업무를 익히는 방향이다. [기준선 v1.0](architecture/baseline-v1.md)에서 첫 현장 시험과 합성 시연을 구분한다.

Windows POS는 [Electron 독립 프로그램](decisions/ADR-023-electron-pos.md)으로 만든다. 전화·홀·포장·배달을 한 장부에서 관리하는 것이 목표다. [창 구성과 업무 경계](architecture/desktop.md)를 참고한다. 연습 패키지는 [ADR-025](decisions/ADR-025-windows-practice.md)의 분리 환경에서만 시험한다. 채널별 실제 연동과 기존 POS 전환은 별도 검증한다.

## Goal priority

1. 사장님 업무량 감소가 먼저다. MVP 기능 선택과 우선순위는 "사장님이 직접 하던 일이 줄어드는가"로 판단한다.
2. 매장 운영 최적화와 수익성 개선은 장기 목표다. MVP 범위 밖이며 아래 초기 제외의 "고도 수익 최적화"와 같은 뜻이다.

결정 근거: [ADR-004](decisions/ADR-004-goal-priority.md). [ADR-017](decisions/ADR-017-release-operations.md)에 따라 한 매장에서 기존 POS와 병행하며 마감 차이 확인 시간을 비교한다. [목표와 출시 기준](goals.md)을 적용한다.

## Confirmed by user

- 2명, AI Coding Agent 기반 협업, GitHub 공동 관리. 팀원 운영 음식점에서 최초 검증.
- 목적: 재고·주문·메뉴 등 반복 업무와 관리 부담 감소. 장기적으로 매장 운영 최적화.
- 자체 POS GUI 개발 → 기존 POS와 함께 검증 → 검증 기준 충족 후 대체.
- POS GUI는 AI 없이 핵심 업무를 수행할 수 있어야 한다.
- 영수증 생성 포함. 실제 카드 결제 연동을 포함한다는 뜻은 아니다.
- 리뷰 관리는 추후 기능이며 초기 MVP 제외.

## Full product scope

전체 방향에 들어가는 업무 영역이다. 전부 MVP라는 뜻은 아니다.
주문, 주방(KDS), 메뉴, 식자재·재고, 발주, 리뷰, 외부 플랫폼 연동, 반복 업무 자동화.

발주는 이번 여섯 업무에 포함되지 않으며 추가 여부와 시점은 미정이다([D15](decisions/open-questions.md)). 리뷰는 추후 기능이다.

## MVP

[여섯 업무와 개발 분담](mvp-six.md) · [ADR-024](decisions/ADR-024-mvp-six.md)

1. 모든 주문을 POS에서 관리하고 접수 확정 후 주방에 표시한다. 직원이 완료하면 승인된 채널에서만 조리완료를 전송하고 결과를 확인한다. 미확인은 원 앱에서 직접 처리한다.
2. 예약 주문을 휴대폰으로 알린다.
3. 메뉴 가격은 채널·품목별 견적을 확인한 뒤 변경한다.
4. 당일 판매 메뉴·옵션과 기초 레시피로 식재료 사용량을 추정한다.
5. 매장 직접 주문만 토스 POS·토스페이와 대조한다.
6. 혼잡할 때 점주에게 영업 일시중지를 제안한다. 사용 여부와 실제 중지·재개는 점주가 결정한다.

매장 인증·영수증·실행 이력·정기 업무·모의 외부 주문 어댑터는 공통 기반이다. 장기 매장 기억은 후속 선택 기능이다. 현석은 도메인·POS, 성근은 비서·MCP·공통 기반을 담당하는 방향이다. Redis는 대화 참조용이다. 의도 분석은 합성 평가부터 시작한다.

## External platforms

배달의민족·쿠팡이츠·요기요·땡겨요는 모의 계약을 먼저 검증한다. 실제 연동이 가능하다고 가정하지 않는다. 수신과 완료 전송 권한은 각각 확인한다. [관측 기록](contracts/delivery-observations.md)은 연동 승인과 구분한다. 가게배달의 꼬르륵 배차는 별도이며 자동 배차는 제외한다.

## Excluded initially

실제 카드 결제 연동, 권한 없는 배달 플랫폼 연동, 리뷰 자동화, 범용 Computer Use, 완전한 오프라인 동기화, Knowledge Graph/Ontology/GraphRAG, 대규모 마이크로서비스, 자체 LLM, 고도 수익 최적화.

## Long-term; not independent services yet

초기에는 독립 서비스나 범용 프레임워크로 만들지 않는다. MVP의 실행 이력·매장 기억·기초 레시피가 이후 엔진의 재료가 된다.

- Workflow Discovery: 실행 이력에서 반복 패턴을 찾아 워크플로우를 제안하고, 승인 후 자동화한다.
- Store Memory: 운영 방식·거래처·선호·규칙·과거 결과를 출처·확인 상태와 함께 기억한다. 관측·추정·확인된 규칙을 구분하고, 기억이 권한이나 승인을 대신하지 않는다.
- Adaptive Recipe: 판매량·실측 재고·입고·폐기로 메뉴별 사용량을 버전별로 역추정·보정한다. 적용·승인 방식은 미정이다.
- Cross-Platform Action: 여러 외부 시스템 작업을 하나의 업무 단위로 묶고 Adapter별 부분 성공·실패·복구를 추적한다.
- AI Cost Optimization: 사용량·비용을 기록하고 규칙 엔진, 모델 라우팅, 문맥 압축, 프롬프트 캐싱, 워크플로우 재사용을 검토한다. 검증된 반복 업무는 일반 코드로 전환한다.

## 매장 비서의 판단 기준

[매장 세계관과 맥락 설계](architecture/store-assistant.md)는 같은 말이라도 새 주문서와 접수된 주문에서 다른 제안을 만들고, 사장님이 확인한 매장 기억만 후보 정렬에 쓰는 방법을 다룬다. 반복 업무를 발견하면 이유와 거절 방법을 보여 준다. 첫 대상은 마감 차이 확인이다. 실제 모델과 운영 기억은 검증 전이며 [프롬프트 평가](architecture/assistant-evaluation.md)는 합성·역할극·실매장 결과를 구분한다.

## Principles

- 핵심 거래는 LLM 없이 동작한다.
- REST와 MCP는 같은 Application Service를 호출한다.
- 매장별 권한·데이터 격리, 멱등성, 감사 기록을 지킨다.
- 내부 거래 처리는 DB 트랜잭션을 우선 검토한다. 주문 생성은 [ADR-015](decisions/ADR-015-order-transaction.md)에 따라 메뉴 확인과 주문 저장을 한 트랜잭션에 묶는다. 그 외 범위는 [D13](decisions/open-questions.md)에 남긴다.
- AI는 권한 내 조회·분석·초안까지 자동으로 처리한다. 주문 저장·수정·품절 변경은 건별 사람 확인과 각 업무의 추가 권한이 필요하다. 별도 점주 승인 업무와 미지원 범위는 [ADR-017](decisions/ADR-017-release-operations.md)을 따른다.

## Pending

프린터 기종과 항목, 모듈 간 트랜잭션, 개인정보 보존 기간, 실제 제휴, 발주 시점과 POS 전환 시기는 [결정 목록](decisions/open-questions.md)에서 관리한다.
