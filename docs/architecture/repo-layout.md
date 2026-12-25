# 레포 폴더 구조

상태: 합의안, 2026-12-16. 전체 아키텍처([개요](overview.md), [도메인](domains.md), [런타임](runtime.md))를 폴더로 옮긴 지도다. 폴더는 미리 만들지 않는다. 기능을 만들 때 이 문서의 자리에 필요한 파일만 만든다([AGENTS.md](../../AGENTS.md): 제품용 빈 폴더 금지). 자리를 바꿀 때는 이 문서를 같은 PR에서 고친다.

표기: ✅ = 이미 있음, 🔧 = 열린 PR에 있음, ⏳ = 아직 없음(기능을 만들 때 생김), ❓ = 자리 미정.

## 1. 전체

```text
kino/
├── apps/                          실행되는 프로그램(진입점)
│   ├── core-api/                  🔧 FastAPI 서버. REST와 MCP 입구 (PR 22)
│   ├── core-worker/               ⏳ 백그라운드: Outbox 전달·정기 작업·배달앱 주문 가져오기
│   ├── agent-runtime/             ⏳ AI 직원. LLM 호출, DB 연결 없음, Core에는 MCP로만
│   ├── kino-bridge/               ⏳ BRIDGE-01에서 경계를 정의하고 PRINT-01에서 검증할 Windows 매장 장치 앱. 출력 대기열과 결과 대조
│   └── web/                       ✅ POS·KDS·사장님 폰 화면. 반응형 앱 하나 (지금은 POS 주문 MVP + Mock)
├── packages/
│   ├── business-core/             ✅ 업무 규칙과 데이터(Python, restaurant 패키지)
│   ├── contracts/                 ⏳ HTTP API의 Python 계약 모델 (ADR-013)
│   └── api-client/                ⏳ OpenAPI에서 생성하는 웹용 TypeScript 타입 (ADR-013)
├── migrations/                    🔧 Alembic (PR 22)
├── fixtures/seed/                 ✅ 개발용 시드(피자뉴스 메뉴). 실매장 개인정보 금지
├── docs/                          ✅ 제품·설계·결정·계약 문서
├── harness/                       ✅ 검사·스킬·도구 설정
├── scripts/                       ✅ ./kino 명령이 쓰는 개발 스크립트
└── tests/                         ✅ 하네스·시드 검사 (제품 테스트는 각 패키지 안)
```

## 2. 진입점 (`apps/`)

진입점은 모듈의 `public`, `workflows`, `shared`만 부른다([architecture-rules.json](../../harness/architecture-rules.json)의 `entry_roots`가 검사). 업무 규칙을 두지 않는다.

```text
apps/core-api/src/core_api/
├── main.py, dependencies.py, health.py   🔧 서버 뼈대 (PR 22)
├── rest/                                 ✅ 메뉴 라우터 rest/catalog.py. 주문은 후속
└── mcp/                                  ⏳ AI용 MCP Tool. 예: mcp/orders.py
apps/core-worker/src/core_worker/         ⏳ outbox/, schedules/, adapters 폴링 실행
apps/agent-runtime/src/agent_runtime/     ⏳ AI 직원 동작. restaurant·DB 드라이버 import 금지
apps/web/src/                             ✅ pos/, shared/(api·mock·styles) / ⏳ kds/, owner/(사장님 폰)
```

- REST 라우터와 MCP Tool은 같은 Application Service(`<module>/public.py`)를 부른다. 입력 변환과 권한 문맥만 다르다.
- [LangGraph](../decisions/ADR-012-langgraph-agent-runtime.md)로 작업 흐름을 구성할 `agent-runtime`은 `restaurant`, SQLAlchemy, DB 드라이버를 import하지 못한다(`agent_forbidden`). 실행은 Core API의 MCP로만, 승인은 [ADR-017](../decisions/ADR-017-release-operations.md)의 건별 확인과 업무별 권한을 따른다.
- `web`은 React + TypeScript + Vite로 시작했다(2026-12-17, POS 화면 MVP). UI 부품은 SEED, 글꼴은 Pretendard([ADR-007](../decisions/ADR-007-ui-library-font.md)). 라우팅은 화면이 늘 때, 브랜드 색은 [D12](../decisions/open-questions.md)에서 정한다. 위 `pos/`·`kds/`·`owner/`는 화면 묶음 후보다. 기기 역할은 [제품 기획](../product.md).
- [ADR-028](../decisions/ADR-028-cloud-host.md)에 따라 Core API에 WSS 접점과 내부 MCP Server를 두고 Agent Runtime에서 MCP Client를 관리한다. 운영 게이트웨이는 [D07](../decisions/open-questions.md)에 남아 있다.

## 3. Business Core (`packages/business-core/src/restaurant/`)

```text
restaurant/
├── shared/          ✅ 금액·ID·시각, idempotency.py(쓰기 계약), db/(Base·UnitOfWork·쓰기·만료 정리)
├── access/          ✅ 매장·사용자·소속·역할·권한·개발용 인증·run_write·run_change
├── catalog/         ✅ 메뉴·옵션·가격·판매 상태
├── orders/          ✅ 주문·항목 스냅샷·주문 이력
├── kitchen/         ⏳ 주방 티켓·조리 상태
├── inventory/       ⏳ 식자재·단위·레시피 버전·재고 원장
├── operations/      ⏳ AI 실행·승인·일정·기억·실행 이력
├── integrations/    ⏳ 외부 ID 매핑·수신 이력·Adapter
│   └── adapters/    ⏳ mock/(MVP), 플랫폼별(baemin/ 등)은 검증 후
└── workflows/       ⏳ 여러 모듈을 묶는 흐름(예: 주문 접수 → 주방 티켓)
```

모듈 목록과 소유 데이터의 정본은 [도메인](domains.md)과 `architecture-rules.json`의 `modules`다.

### 아직 자리가 없는 영역 ❓

| 영역 | 후보                                                | 정할 때                               |
| ---- | --------------------------------------------------- | ------------------------------------- |
| 리뷰 | 새 모듈 `reviews` 또는 수집은 `integrations`가 맡음 | 리뷰 기능 범위를 정할 때              |
| 발주 | 새 모듈 `purchasing` 또는 `inventory` 안            | [D15](../decisions/open-questions.md) |

새 모듈은 설계 변경이다. 정하면 domains.md 표와 `modules`를 같은 PR에서 고친다([new-module](../../harness/skills/new-module/SKILL.md)).

## 4. 모듈 안쪽

모든 모듈은 같은 모양이다. 지금 있는 `catalog/domain/`, `orders/domain/`이 첫 계층이다.

```text
<module>/
├── public.py       유일한 입구. Application Service 함수와 입출력 타입을 내보냄
├── domain/         규칙(가격 계산, 옵션 검사, 상태 전이). 순수 Python
│   └── ports.py    필요할 때: 저장소·외부 Adapter 인터페이스(Protocol)
├── service/        일 단위("메뉴 등록", "주문 저장"). UnitOfWork로 트랜잭션을 연다
└── repository/     SQLAlchemy 모델과 쿼리. Port를 구현
```

| 계층          | 부를 수 있는 것                                          | 부를 수 없는 것                                                            |
| ------------- | -------------------------------------------------------- | -------------------------------------------------------------------------- |
| `public.py`   | 자기 `service`, `domain` 타입                            | 다른 모듈 안쪽                                                             |
| `service/`    | 자기 `domain`·`repository`, `shared`, 다른 모듈 `public` | 다른 모듈의 `domain`·`service`·`repository`                                |
| `repository/` | 자기 `domain`, `shared.db`                               | 다른 모듈 테이블(외래 키 포함, [테이블 설계](menu-orders-schema-draft.md)) |
| `domain/`     | 자기 `domain`, `shared`(db 제외)                         | FastAPI·SQLAlchemy·LLM SDK·HTTP, 자기 `service`·`repository`, 다른 모듈    |

- 의존 방향: 진입점 → `workflows` → 모듈 `public` → `service` → `domain`. `repository`가 `domain`의 Port를 구현한다.
- `./kino check`가 정적 import로 막는 것: 다른 모듈은 `public`으로만, `domain`의 금지 import와 자기 바깥 계층 import, `shared`의 모듈 의존, `agent-runtime`의 Core·DB import. 위 표 중 나머지(예: `repository`가 다른 모듈 테이블을 쓰는 것)는 리뷰로 지킨다.
- 여러 모듈을 한 트랜잭션으로 묶는 일은 `workflows`에서만 한다. 주문 생성은 [ADR-015](../decisions/ADR-015-order-transaction.md)를 따르고 나머지는 [D13](../decisions/open-questions.md)에 남긴다.
- 외부 API·LLM 호출과 화면 전송은 트랜잭션 밖에서 한다.

## 5. 테스트

```text
packages/business-core/tests/
├── shared/           ✅
├── catalog/          ✅ domain 규칙 테스트, 통합 테스트는 integration 표시
├── orders/           ✅
├── <module>/         ⏳ 모듈마다. 코드가 있으면 테스트가 하나 이상 있어야 함(check)
└── workflows/        ⏳
apps/<app>/tests/     🔧 진입점 테스트 (예: core-api health, PR 22)
```

- Domain 테스트는 DB 없이 빠르게, 다른 모듈은 공개 계약 fake로.
- DB·매장 격리·트랜잭션은 PostgreSQL 통합 테스트(`pytest.mark.integration`, `./kino db test`).
- TDD 필수 영역은 [AGENTS.md](../../AGENTS.md)와 [테스트 작성](../../harness/skills/test-writing/SKILL.md).

## 6. 1차 담당 ([ADR-006](../decisions/ADR-006-backend-stack-and-owners.md))

| 담당                | 폴더                                                                                                                                                                                     |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A 기반(박성근)      | `apps/core-api/` 뼈대(main·dependencies·health), `restaurant/shared/`(db·멱등 키·감사 기록), `restaurant/access/`, `migrations/` 설정. 다음 후보: `apps/core-worker/`, 배포 설정(D06 뒤) |
| B 메뉴·주문(오현석) | `restaurant/catalog/`, `restaurant/orders/`, `apps/core-api/src/core_api/rest/`의 메뉴·주문 라우터, 이후 `apps/web/` POS 화면                                                            |
| 1차 분담 당시 미정  | kitchen, inventory, operations, integrations, workflows, agent-runtime, 리뷰·발주                                                                                                        |

`migrations/versions/` 아래 migration 파일은 테이블을 만드는 사람이 쓴다(메뉴·주문 테이블은 B). 담당이 겹치는 파일은 교차 리뷰한다.

후속 개발의 카드별 담당은 [ADR-016](../decisions/ADR-016-local-validation.md)에 따른다. 이 분담은 모듈 전체의 운영 권한을 부여하지 않는다.
