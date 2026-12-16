# ADR-006: Backend stack and first-phase owners

Status: accepted, 2026-12-16. 사용자(오현석) 결정: 백엔드는 PostgreSQL + FastAPI + SQLAlchemy + Alembic. 1차 분담은 기반(A) 박성근, 메뉴·주문(B) 오현석.

## Context

[아키텍처](../architecture/overview.md)와 [기계 규칙](../../harness/architecture-rules.json)은 FastAPI·SQLAlchemy 같은 이름을 금지 목록·경로 규칙에 이미 쓰고 있었지만 제품 스택으로 승인된 적은 없었다. 로컬 개발 DB는 [ADR-003](ADR-003-local-dev-database.md)으로 PostgreSQL 17(Docker)이다. 첫 구현(공통 기반 PR)을 시작하려면 스택과 담당이 정해져야 한다([D14](open-questions.md)).

## Decision

- 백엔드 스택: PostgreSQL, FastAPI(REST 진입점), SQLAlchemy(DB 접근), Alembic(마이그레이션). Python 버전은 [toolchain](../../harness/toolchain.json)을 따른다.
- 패키지 버전 고정, DB 드라이버(psycopg 추천), 동기/비동기 방식은 첫 기반 PR에서 정하고 PR에 근거를 적는다.
- 1차 분담(첫 목표 "메뉴 등록 → 주문 → DB 저장 → 화면 조회"):
  - A 기반(박성근): 서버 골격·DB 연결·Alembic, 매장·매장 격리·개발용 인증, 멱등 키·감사 기록·공통 오류.
  - B 메뉴·주문(오현석): 메뉴·주문 계약, 메뉴 등록·목록, 주문 저장·조회, 이후 그 API를 쓰는 POS 화면.
  - 서로의 PR을 교차 리뷰한다.
- 이 결정은 다음을 정하지 않는다: 계약 정본·코드 생성(D08), 인증 공급자·클라우드(D06), 프론트엔드 UI 라이브러리(D12), 첫 기능과 개발 순서의 팀 확정(D14 나머지). 모두 [미결정 목록](open-questions.md)에 남는다.

## Alternatives and consequences

- Django: 관리자 화면이 빠르지만 ORM·앱 구조가 모듈 경계 규칙(모듈 공개 서비스, Domain 프레임워크 금지)과 덜 맞는다.
- SQLModel 등 얇은 래퍼: 시작은 쉽지만 RLS 문맥 설정·트랜잭션 제어를 SQLAlchemy로 직접 다루는 편이 [보안·신뢰성](../architecture/security-reliability.md) 요구에 분명하다.
- 결과: Domain 계층은 여전히 FastAPI·SQLAlchemy를 import하지 않는다(architecture-rules.json). 진입점과 Repository 구현만 이 라이브러리를 쓴다.

## Evidence

2026-12-16 프로젝트 대화에서 사용자 결정("A(기반) 담당 성근, 백엔드 스택 PostgreSQL + FastAPI + SQLAlchemy + Alembic 확정", 앞서 "B를 맡아서 진행"). 노션 D14 논의안과 0단계 공통 기반 논의안의 후보를 근거로 했다.
