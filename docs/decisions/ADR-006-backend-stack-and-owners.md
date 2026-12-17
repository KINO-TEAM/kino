# ADR-006: Backend stack and first-phase owners

Status: accepted, 2026-12-16. 사용자(오현석) 결정: 백엔드는 PostgreSQL + FastAPI + SQLAlchemy + Alembic. 1차 분담은 기반(A) 박성근, 메뉴·주문(B) 오현석.

추가 결정, 2026-12-16 (출처별 구분은 [Evidence](#evidence)):

- 팀 합의(박성근·오현석): 첫 목표와 개발 순서.
- 구현 단계 선택(박성근, **오현석 리뷰 필요**): 드라이버 psycopg 3, 동기 SQLAlchemy.

## Context

[아키텍처](../architecture/overview.md)와 [기계 규칙](../../harness/architecture-rules.json)은 FastAPI·SQLAlchemy 같은 이름을 금지 목록·경로 규칙에 이미 쓰고 있었지만 제품 스택으로 승인된 적은 없었다. 로컬 개발 DB는 [ADR-003](ADR-003-local-dev-database.md)으로 PostgreSQL 17(Docker)이다. 첫 구현(공통 기반 PR)을 시작하려면 스택과 담당이 정해져야 한다([D14](open-questions.md)).

## Decision

- 백엔드 스택: PostgreSQL, FastAPI(REST 진입점), SQLAlchemy(DB 접근), Alembic(마이그레이션). Python 버전은 [toolchain](../../harness/toolchain.json)을 따른다.
- DB 호출은 동기 SQLAlchemy Session, 드라이버는 psycopg 3이다(구현 단계 선택, 박성근). FastAPI 경로는 일반 `def`로 쓴다. 패키지 버전은 각 `pyproject.toml`과 `uv.lock`에 고정한다.
- 첫 목표와 개발 순서(팀 합의): 첫 목표는 메뉴 → 주문 → DB 저장 → 화면 조회이고, POS DB·API → POS 화면 → 소규모 AI 에이전트 검증 → POS 확장 순서로 간다. 단계별 세부 기능, 일정, AI 검증 범위, 확장할 기능의 순서는 합의하지 않았다.
- 1차 분담(첫 목표 "메뉴 등록 → 주문 → DB 저장 → 화면 조회"):
  - A 기반(박성근): 서버 골격·DB 연결·Alembic, 매장·매장 격리·개발용 인증, 멱등 키·감사 기록·공통 오류.
  - B 메뉴·주문(오현석): 메뉴·주문 계약, 메뉴 등록·목록, 주문 저장·조회, 이후 그 API를 쓰는 POS 화면.
  - 서로의 PR을 교차 리뷰한다.
- 이 결정은 다음을 정하지 않는다: 계약 정본·코드 생성(D08), 인증 공급자·클라우드(D06), 프론트엔드 UI 라이브러리(D12), 모듈 간 트랜잭션 범위(D13), 모듈별 DB 스키마. 모두 [미결정 목록](open-questions.md)에 남는다.

## Alternatives and consequences

- Django: 관리자 화면이 빠르지만 ORM·앱 구조가 모듈 경계 규칙(모듈 공개 서비스, Domain 프레임워크 금지)과 덜 맞는다.
- SQLModel 등 얇은 래퍼: 시작은 쉽지만 RLS 문맥 설정·트랜잭션 제어를 SQLAlchemy로 직접 다루는 편이 [보안·신뢰성](../architecture/security-reliability.md) 요구에 분명하다.
- 비동기 SQLAlchemy: 동시 연결이 아주 많을 때 유리하지만 모든 서비스·테스트가 async가 되고 지연 로딩 오류 같은 함정이 는다. 매장 POS 요청량에는 동기로 충분하다고 보며, psycopg 3은 나중에 비동기로 바꿔도 그대로 쓸 수 있다.
- 결과: Domain 계층은 여전히 FastAPI·SQLAlchemy를 import하지 않는다(architecture-rules.json). 진입점과 Repository 구현만 이 라이브러리를 쓴다.

## Evidence

2026-12-16 프로젝트 대화에서 사용자 결정("A(기반) 담당 성근, 백엔드 스택 PostgreSQL + FastAPI + SQLAlchemy + Alembic 확정", 앞서 "B를 맡아서 진행"). 노션 D14 논의안과 0단계 공통 기반 논의안의 후보를 근거로 했다.

- 팀 합의: 첫 목표·개발 순서·역할 A/B는 2026-12-16 팀 회의와 카카오톡에서 합의했다. 박성근이 기반 PR 작업 대화에서 전달했고, 노션 논의안에는 아직 반영되지 않았다.
- 구현 단계 선택: 같은 날 기반 PR 계획 검토에서 박성근이 동기 SQLAlchemy를, 이 문서의 추천을 따라 psycopg 3을 골랐다. 팀 합의가 아니므로 기반 PR에서 오현석이 리뷰한다.
