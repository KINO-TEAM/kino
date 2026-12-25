# 매장 A 포장 주문 데모

관리자가 합성 데이터만 넣은 전용 프로젝트에서 실행한다. 실매장 정보나 결제 수단을 입력하지 않는다. 기본 연습, `?core`, 배포 빌드, 일반 API와 개발 토큰 경로는 그대로 유지한다. [ADR-008](decisions/ADR-008-access-and-store-isolation.md)의 매장 권한 검사를 사용한다. [ADR-017](decisions/ADR-017-release-operations.md)의 출시 인증이나 운영 DB 구성으로 사용하지 않는다.

## 관리자 실행

서버 전용 프로세스에 아래 네 값을 비밀 관리 도구로 주입한다. 파일이나 셸 명령 이력에 값을 남기지 않는다. `.env`, `PG*`, `KINO_DB_*`, 개발 토큰을 사용하지 않는다.

- `KINO_DEMO_PASSWORD`는 전용 풀러 앱 계정의 암호다.
- `KINO_DEMO_CA`는 신뢰할 수 있는 CA 파일의 절대 경로다.
- `KINO_DEMO_SESSION`은 실행할 때마다 안전한 난수 생성기로 새로 만든 URL-safe ASCII 문자열이다. 영문, 숫자, 밑줄, 하이픈으로 32자 이상 준비한다. 프로세스 시작 후 최대 8시간 유효하다. 서버는 형식과 길이를 검사하며 난수 생성과 재사용 방지는 관리자가 담당한다.
- `KINO_DEMO_INPUT_SECRET`은 멱등성 입력 해시용 독립 난수 키다. 32자 이상으로 만들고 재시작 후에도 같은 값을 유지한다.

저장소 루트에서 `.venv/bin/python apps/core-api/pos_demo.py`로 한 프로세스만 실행한다. 별도 개발 화면에서 [매장 A 데모](http://127.0.0.1:5197/?demo)를 열고 세션만 제공한다. URL, 빌드 변수, 로그, 트레이스에 세션이나 요청 원문을 남기지 않는다. 중단 시 서버를 종료하고 세션을 폐기한다.

API 기준 주소는 `http://127.0.0.1:8197/v1/stores/00000000-0000-0000-0000-000000000001`이다. 브라우저 Origin은 `http://127.0.0.1:5197`만 허용한다. 요청은 Authorization Bearer로 인증하며 JSON 쓰기에는 Content-Type을 지정한다. 생성마다 새 Idempotency-Key를 쓰고 같은 요청을 재시도할 때만 재사용한다. 응답의 Idempotent-Replayed를 확인할 수 있다.

## 관리자 확인 항목

1. 서울 Session pooler `aws-0-ap-northeast-2.pooler.supabase.com:5432`의 `postgres` DB와 `kino_app.duadkbhffvlulynqzrlz`만 사용한다. TLS verify-full과 지정 CA를 적용하며 GSS 암호화 협상은 끈다. 시작과 새 물리 연결마다 실제 역할 kino_app, 상승 권한 여부, access 스키마 설명 `kino-synthetic-demo-42c716727c9d`, 대상 테이블 RLS를 검사한다. 실패하면 권한을 올리거나 TLS를 완화하지 말고 데모를 중단한다.
2. 합성 사용자 `00000000-0000-0000-0000-000000000003`이 매장 A 사장인지 확인한다. 시작과 업무 트랜잭션마다 소속과 역할을 검사한다. 다른 매장과 인증 누락·만료 요청이 거부되는지 확인한다.
3. 메뉴와 장부를 열고 필요하면 메뉴 그룹과 메뉴를 등록한다. 견적을 확인한 뒤 포장 주문을 접수한다. 다시 접속해 장부와 상세에서 같은 주문 ID와 금액을 확인한다. 응답이 끊기면 장부부터 대조한다.
4. 단위 테스트는 `.venv/bin/python -m pytest -q apps/core-api/tests/test_pos_demo.py`로 실행한다. 실제 TLS, 재연결, DB 격리, 주문 저장과 재조회는 별도 검증한다.
