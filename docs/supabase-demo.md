# 전용 PostgreSQL 합성 데모

관리자가 빈 PostgreSQL 17 한 곳에서만 실행한다. 실자료, 기존 프로젝트, 개발 DB와 공유하지 않는다. 새 앱 계정은 클러스터 범위이므로 클러스터도 전용이어야 한다. 서버를 열지 않고 FastAPI TestClient가 프로세스 안에서만 유효한 임의 토큰 두 개로 고정 합성 소속을 사용한다. 개발 인증, Agent Runtime, POS 클라이언트에 접속 정보를 주지 않는다.

## 격리 로컬 리허설

Docker와 `./kino bootstrap`을 준비한 뒤 저장소 루트에서 실행한다.

```bash
bash apps/core-api/demo-local.sh
```

로컬 포트 55439에 임시 PostgreSQL을 실행한다. API 역할의 기본 함수 권한을 재현하고 매번 다른 임시 암호를 생성한다. 실행이 끝나면 컨테이너를 내리고 메모리 DB를 폐기한다. 앱은 관리자 암호를 받지 않는다. 기존 `KINO_DB_*`, `KINO_ENV`, `PG*` 변수가 있으면 거부한다. 루트 .env는 읽지 않는다.

성공 시 문맥 없는 조회 차단, 매장 A 메뉴와 주문 등록, 새 엔진에서 금액과 메뉴명 재조회, B 사용자의 A 접근과 B 경로로 A 주문 조회 거부, A 메뉴를 이용한 B 주문 거부를 확인한다. 원격에서는 실행할 때마다 새 요청 키로 데이터가 추가된다. 실패해도 이미 커밋된 거래는 남으므로 임의 재시도하지 않는다.

## 관리자 전용 신규 Supabase 프로젝트

1. 사용자가 만든 스키마와 데이터가 없는 전용 프로젝트인지 먼저 확인한다. Data API는 비활성화하고 네트워크는 데모 서버만 허용한다. `public`에 기존 관계·타입·함수가 있거나 KINO 스키마 또는 역할이 있으면 초기화가 실패한다. 기존 객체를 삭제하거나 권한을 바꾸지 않는다.
2. 관리자가 `.venv/bin/python apps/core-api/demo_db.py sql` 출력을 검토하고 인증서를 검증한 관리자 세션에서 한 번만 실행한다. 첫 리비전 6ef67926d6ac의 전역 권한 변경은 제외하고 이후 42c716727c9d까지 Alembic upgrade를 사용한다. 새 객체의 소유자는 실행 계정이다. 기존 public 소유자와 기존 역할의 권한은 유지하고 새 kino_app에 USAGE를 준다. 새 함수의 API 역할 실행 권한을 회수한다. 실패 시 트랜잭션을 롤백한다. 버전 테이블을 만들지 않으며 기존 DB 업그레이드용으로 쓰지 않는다.
3. 관리자 psql의 `\password kino_app`으로 별도 암호를 설정하고 관리자 세션을 닫는다. 암호나 연결 문자열을 SQL 파일, 명령 인자, 로그, Git에 남기지 않는다.
4. 서버의 별도 프로세스에 비밀 저장소로 `KINO_DEMO_PASSWORD`, 프로젝트 직접 연결 주소 `KINO_DEMO_HOST`(db.프로젝트참조.supabase.co), 해당 프로젝트 CA 파일 절대 경로 `KINO_DEMO_CA`만 주입한다. 관리자가 프로젝트 참조를 대조하고 `.venv/bin/python apps/core-api/demo_db.py remote`를 실행한다. postgres DB의 5432 직접 연결과 kino_app, TLS verify-full을 고정한다. 풀러나 인증서 검증 완화로 우회하지 않는다.

## AWS 이전

[ADR-017](decisions/ADR-017-release-operations.md)의 서울 ECS Fargate, RDS PostgreSQL, Cognito 계획을 유지한다. 합성 DB와 계정은 폐기하고 AWS 전용 자격 증명과 승인된 마이그레이션 경로로 빈 RDS에 Alembic 정본을 다시 적용한다. 운영 인증과 매장 격리, 14일 백업과 PITR 복구는 별도로 검증한다. 기존 로컬 명령이나 개발 토큰을 원격에 사용하지 않는다.

이식성 시험에는 빈 별도 PostgreSQL에 같은 구조만 초기화한 뒤 합성 매장 삽입을 생략한다. 원본에서 `access`, `catalog`, `orders`, `shared`만 `pg_dump --data-only --no-owner --no-acl`로 추출해 한 트랜잭션으로 복원한다. 행과 주문 합계, 매장 간 접근 거부를 다시 확인한다. Supabase 시스템 스키마와 로그인 역할은 옮기지 않는다. 이 절차는 운영 RDS 이전 승인을 포함하지 않는다.
