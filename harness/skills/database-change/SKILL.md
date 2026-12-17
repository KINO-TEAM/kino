---
name: kino-database-change
description: 실제 DB schema, migration 또는 persistence 작업을 할 때 사용한다.
---

1. 소유 모듈·store_id·참조·트랜잭션 경계·권한 역할을 확인한다.
2. 미결정 정책은 질문하고 구현하지 않는다. 운영 DB 자격 증명을 AI Runtime에 주지 않는다.
3. 실제 공급자의 문서와 PostgreSQL 버전 요구를 확인한다.
4. 새 migration은 [공통 기반 사용법](../../../packages/business-core/README.md)을 따른다. 테이블마다 `kino_app`에 필요한 권한만 명시적으로 GRANT하고, 매장 테이블에는 RLS와 policy를 같은 migration에 넣고([ADR-008](../../../docs/decisions/ADR-008-access-and-store-isolation.md)), 모델 모듈을 migrations/env.py에 등록한다. migration, 데이터 보존/복구 방법, 단일 head를 검토한다.
5. 실제 제한 역할에서 두 매장 교차 접근·연결 풀 문맥·제약을 테스트한다.
6. 기존 버전에서 upgrade와 복구 시나리오를 검증한다. 파괴적 downgrade를 관성적으로 만들지 않는다. 통합 테스트는 `./kino db test`로 돌린다.
   로컬 개발 DB는 `./kino db up`(Docker PostgreSQL, [가이드](../../../docs/development.md#local-database-docker))으로 띄운다. 운영 DB는 구성되지 않았으며 이 지침만으로 검증 완료라고 보고하지 않는다.
7. `./kino db reset --yes`는 migration과 가짜 매장 2개 seed까지 실행한다. 실매장 데이터는 seed에 넣지 않는다.
