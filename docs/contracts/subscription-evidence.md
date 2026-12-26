# WIRE-04 · KDS-04 합성 구독 복구 근거

기존 SIM-14의 `Subscription`과 테스트용 `Socket`을 사용한다. 구독을 먼저 열고 원천의 전체 페이지를 읽는다. 알림은 주문별 최소 버전을 올리는 신호로만 쓴다. 같은 세션에서 `connect`를 다시 호출하면 최소 버전을 유지한다. 명시적 종료나 세션 교체 시에는 지운다.

- 전체 조회 중 공백이 생기면 한 번 더 읽는다. 공백이 남으면 `current()`는 미확인(`None`)이다. 원천이 따라온 뒤 같은 버전의 알림이나 명시적 재조회로 복구한다. 첫 조회에서 예외가 나면 해당 구독을 해제한다.
- `confirmed_on_both`는 서로 다른 기기 UUID를 지정한 두 구독에서 권한을 다시 확인한다. 마지막으로 완료한 전체 조회 양쪽에 기대한 티켓이 매장·주문·버전·내용까지 일치해야 참이다. 이 함수는 조회를 새로 시작하지 않는다. 기기 UUID는 합성 입력이며 실제 기기 인증이나 화면 표시를 증명하지 않는다.
- 선택적으로 `LocalMetrics(capacity=...)`를 주입한다. 구독 등록과 전체 재조회에 성공한 경우에만 단조 시계로 잰 지연을 나노초로 보관한다. 재조회는 추가 읽기까지 한 건으로 잰다. 버퍼가 차면 가장 오래된 지연부터 버린다. 오류·공백·중단 건수와 오래된 알림 건수는 지연과 구분한다. 식별자, 주문 내용, 예외 원문은 수집하지 않는다. 시계나 기록기 오류는 구독 결과에 영향을 주지 않는다.

## 로컬 재현

```sh
.venv/bin/python -m pytest -q packages/business-core/tests/workflows/test_subscription.py
.venv/bin/ruff check packages/business-core/src/restaurant/workflows/subscription.py packages/business-core/tests/workflows/test_subscription.py
.venv/bin/ruff format --check packages/business-core/src/restaurant/workflows/subscription.py packages/business-core/tests/workflows/test_subscription.py
```

대상 테스트 21건과 두 파일의 Ruff 검사를 통과했다. 단절 중 취소와 복귀 중 추가 주문, 한 기기의 반영 지연, 매장 전환 중 늦은 응답, 계측 중단과 버퍼 포화를 합성 경로에서 확인했다. 주입한 시계 값은 동작 검사용이다.

실제 두 서버·기기, REST·WSS, DB 커밋·워커, 주문 저장, 주방 화면·기한 복원, Host와 OBS-01 수집기는 검증하지 않았다. 운영 성능이나 카드 완료 근거로 사용하지 않는다.

## 두 합성 연결의 변경 신호와 재조회

[별도 ASGI 시험 앱](../../apps/core-api/src/core_api/kitchen_signals.py)은 기본 Core에 등록하지 않는다. HTTPS 조회와 WSS 구독은 같은 합성 권한·기기·세션을 확인한다. 브라우저에서 임의의 인증 헤더를 붙일 수 있다고 가정하지 않는다. 시험에서는 TestClient가 Origin과 합성 인증 헤더를 넣는다. 운영용 접속권 발급과 Electron 전송 경계는 D07에 남긴다.

신뢰한 서버 코드가 커밋 후 전달한 매장으로 구독을 찾아 `kitchen.changed`만 보낸다. 구독을 먼저 열고 전체 조회한다. 주방 내용은 소켓으로 전달하지 않는다. 권한 교체·세션 만료·클라이언트 명령은 종료하며, 대기열 초과 시 1013으로 종료하고 재접속·전체 조회로 복구한다. 연결 수와 대기열 32개, 5초 점검·전송 제한은 시험값이다. 프로세스 하나와 이벤트 루프 하나에서만 사용한다.

[ASGI 시험](../../apps/core-api/tests/test_kitchen_signals.py)에서는 격리, 재접속, 권한 교체와 두 연결의 과부하를 확인한다. TLS 자체와 기기 인증, 실제 Outbox·Worker·점포망 전송, 화면까지의 도달은 범위 밖이다.
