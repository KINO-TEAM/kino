# KINO 실행 구조와 모듈 경계

[주문 개정과 원장](domain-storage.md) → [커밋 후 사건](domain-events.md) → [비서의 조회 근거](../contracts/domain-context.md). DATA-01·RELAY-01·TICKET-01·FACT-01에서 먼저 검증할 설계다.

[여섯 업무 상태와 커밋 후 전달](domain-state.md) · [ADR-032](../decisions/ADR-032-domain-state-plan.md)

[관찰 자료의 흐름과 보존](gui-observation.md) · [ADR-030](../decisions/ADR-030-gui-observation.md). 업무 이벤트 전달, 질문 순간의 화면 맥락, 비동기 분석은 별도 경로로 처리한다.

[담당별 아키텍처와 인계 기준](../architecture/parallel-ownership.md) · [개발 분담 ADR-029](../decisions/ADR-029-parallel-ownership.md) · [ORCA 실행 순서](../context/HANDOFF.md)

[ADR-028](../decisions/ADR-028-cloud-host.md) · [GUI와 Agent Host의 Context 계약](../contracts/gui-agent-context-v1.md) · [WIRE 개발 순서](../roadmap.md#클라우드-비서-연결-순서). 질문과 화면 맥락은 WSS, 주문 저장과 재조회는 REST를 사용한다. 클라우드 Host가 MCP Client를 관리하고 Core API가 내부 MCP Server를 제공한다.

**Windows POS** — [ADR-023](../decisions/ADR-023-electron-pos.md)에서 Electron을 채택했다. [독립 창과 도구 동기화](desktop.md)에 창별 책임, Bridge 분리, 장애 시 복귀와 성능 검증을 정리했다. 아래 그림은 목표 구조다.

**개발 순서 변경** — [ADR-019](../decisions/ADR-019-agent-first.md)에 따라 [Agent First](agent-first.md)를 먼저 검증한다. [ADR-020](../decisions/ADR-020-agent-tools.md)에 따라 AF-02 뒤에 [조회 도구 계약과 실행 구성](agent-tools.md)을 적용한다. [ADR-021](../decisions/ADR-021-agent-async-boundaries.md)의 B안에서 비동기 실행과 Context·Tool 확장 경계를 먼저 검증한다. 아래의 전체 구조와 S1~S8은 장기 참고 설계다. 첫 비서의 필수 구성이나 착수 순서로 사용하지 않는다.

[ADR-024](../decisions/ADR-024-mvp-six.md)에서 후속 대화의 Redis 단기 참조를 채택했다. [여섯 업무](../mvp-six.md)의 주문 원장·예약 발송·승인·중복 방지는 Core와 PostgreSQL이 맡는다.

[통합 아키텍처 · 관찰에서 업무 제안까지](integrated-store.md)에서 실시간 처리와 후속 검증 범위를 확인한다.

[Architecture Baseline v1.0](baseline-v1.md)에서 확정 범위·검토안·구현 근거를 구분한다. [ADR-018](../decisions/ADR-018-integrated-store-state.md)의 아홉 상태 모듈은 논리적 구분이다. 아래 그림은 배포와 호출 경계를 설명한다.

기술과 업무 후보의 승인 여부는 해당 ADR을 따른다.
Monorepo, Modular Monolith, 도메인 소유권, Contract-First를 기본 방향으로 사용한다.

```mermaid
flowchart LR
  Staff[사장님·직원] --> Desktop[Electron POS · 독립 업무 창]
  Staff --> Web[웹 검증 화면 · 태블릿 KDS]
  Desktop <-->|WSS| Gateway[Core API 내부 WSS 접점]
  Gateway <-->|질문과 맥락·응답| Agent[클라우드 Host · 비서 실행기 · MCP Client]
  Gateway <-->|WSS| Web
  Desktop -->|REST| API
  Agent --> LLM[외부 LLM]
  Agent -->|제한된 MCP| API[Core API · REST · 내부 MCP Server]
  Web -->|REST| API
  API --> Core[Business Core]
  Worker[Core Worker] --> Core
  Core --> DB[(PostgreSQL)]
  Worker --> DB
  Worker -->|커밋된 변경 신호 · 전달 방식 D07 검토| Gateway
  Core --> Cache[(Redis · 단기 참조)]
  Mock[Mock Adapter] --> API
  Bridge[Windows KINO Bridge · 계획] -->|등록 기기 인증| API
  Bridge --> Printers[승인된 매장 프린터]
```

Core API와 Worker는 같은 Business Core와 릴리스 버전을 사용한다. Runtime은 별도 실행 자원·권한을 갖고 DB에 직접 연결하지 않는다. 기존 POS·실배달 플랫폼·결제는 현재 연결되어 있지 않다.

## AI 비서 실행 흐름

[매장 세계관과 업무 맥락](store-assistant.md)에서 POS 선택, Core 사실, 지침 조립, 기억 철회와 반복 제안의 실행 경계를 정리한다.

[ADR-038](../decisions/ADR-038-openclaw.md)에 따라 합성 비서는 OpenClaw를 사용하고 [기존 LangGraph](../decisions/ADR-012-langgraph-agent-runtime.md)는 비교·승인 예행에 남긴다. 클라우드 연결과 운영 재개는 설계안이다. 도구 실행 시 Core가 권한·승인·최신 상태를 검사한다. [ADR-017](../decisions/ADR-017-release-operations.md)의 권한과 건별 확인 기준을 적용한다. 운영 목표는 AWS 서울의 ECS Fargate·RDS PostgreSQL·Cognito·S3·CloudWatch다.

[컨텍스트 설계안](agent-context.md)은 POS의 선택 정보와 Core의 최신 상태를 대조해 대상을 정하는 방법을 다룬다. [의도 해석 지침과 평가 사례](agent-intent.md)는 같은 발화가 화면에 따라 달라지는 경우와 입력 길이 비교 방법을 제안한다.

## Dependency direction

진입점 → 업무 흐름 → 모듈 공개 Application Service → Domain/Port. DB·외부 Adapter가 Port를 구현한다. 업무 흐름 계층만 승인된 교차 모듈 트랜잭션을 조정한다.

Python core 경로는 `packages/business-core/src/restaurant/`다. 모듈의 진입점은 `public.py`, 공통 식별자 등은 `shared`, 조정은 `workflows`로 제한한다. 모듈 내부 접근·순환 의존을 금지한다. Domain은 프레임워크·ORM·LLM SDK, DB 공통 기반(`shared.db`), 자기 모듈의 바깥 계층(service·repository 등)을 import하지 않는다. 트랜잭션은 Application Service가 `UnitOfWork`로 연다([사용법](../../packages/business-core/README.md)). 진입점(`apps/core-api`, `apps/core-worker`)은 모듈의 `public`, `workflows`, `shared`만 사용해 REST와 MCP가 같은 Application Service를 호출하게 한다.

기계 규칙의 정본: [architecture-rules.json](../../harness/architecture-rules.json). Python 정적 import를 검사한다. 동적 import·SQL·네트워크·런타임 권한까지 증명하지 않는다.

## Contracts

[ADR-013](../decisions/ADR-013-python-api-contracts.md)에 따라 HTTP API 계약은 `packages/contracts`의 Python 모델을 정본으로 삼는다. OpenAPI를 거쳐 `packages/api-client`의 TypeScript 타입을 생성한다. 공통 계약 생성과 CI 검증은 기반 PR 4에서 시작한다. 메뉴·주문 타입이 준비되면 별도 PR에서 POS를 전환한다.

계약을 먼저 리뷰하고 REST/MCP가 같은 업무 서비스를 호출한다. store_id는 권한 증명이 아니다. 멱등 키·오류·승인 조건·동기/비동기 결과를 계약에 포함한다.

## Future layout; do not create empty folders

`apps/{web,core-api,core-worker,agent-runtime}`, `packages/{contracts,business-core,api-client}`, `migrations`는 제품 구현 시 필요한 것만 만든다. 각 폴더의 자리·모듈 안쪽 계층·담당은 [레포 폴더 구조](repo-layout.md)를 따른다.
