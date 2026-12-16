---
name: kino-database-change
description: 실제 DB schema, migration 또는 persistence 작업을 할 때 사용한다.
---

1. 소유 모듈·store_id·참조·트랜잭션 경계·권한 역할을 확인한다.
2. 미결정 정책은 질문하고 구현하지 않는다. 운영 DB 자격 증명을 AI Runtime에 주지 않는다.
3. 실제 공급자의 문서와 PostgreSQL 버전 요구를 확인한다.
4. migration, 데이터 보존/복구 방법, 단일 head를 검토한다.
5. 실제 제한 역할에서 두 매장 교차 접근·연결 풀 문맥·제약을 테스트한다.
6. 기존 버전에서 upgrade와 복구 시나리오를 검증한다. 파괴적 downgrade를 관성적으로 만들지 않는다.
   로컬 개발 DB는 `./kino db up`(Docker PostgreSQL, [가이드](../../../docs/development.md#local-database-docker))으로 띄운다. 운영 DB는 구성되지 않았으며 이 지침만으로 검증 완료라고 보고하지 않는다.
7. migration과 함께 가짜 매장 2개 seed를 두고 `./kino db reset --yes`가 둘을 실행하도록 넓힌다. 실매장 데이터는 seed에 넣지 않는다.
