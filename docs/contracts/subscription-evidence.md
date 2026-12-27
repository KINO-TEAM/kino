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

## 승인 후 장착할 주방 조회 경로

[Core 장착 함수](../../apps/core-api/src/core_api/kitchen_channel.py)는 기본 앱에 등록하지 않는다. D07 승인 후 조립 담당자가 ASGI 시작 전에 다음처럼 호출한다. `enabled`가 참이 아니거나 설정·인증자·저장소가 빠지면 경로를 만들지 않는다.

```python
feed = mount_kitchen_channel(
    app, enabled=approved, settings=settings, authenticate=verify_kitchen, read=read_all
)
```

- `ChannelSettings`에 화면의 HTTPS Origin, 전체·매장별 연결 수, 대기열 크기, 재검사·입출력 제한 시간을 지정한다. 같은 Origin의 `/v1/stores/{store_id}/kitchen/{epoch}`에서 WSS와 HTTPS GET을 받는다. 신뢰한 TLS 종단만 ASGI의 scheme과 Host를 정할 수 있어야 한다. WSS는 Origin 필수다. GET에서 Origin이 생략되면 `Sec-Fetch-Site: same-origin`을 요구한다. 쿼리를 허용하지 않는다.
- 비동기 `verify_kitchen(connection)`은 매번 현재 세션·등록 기기·소속·주방 조회 권한을 검증하고 `KitchenAccess(Grant(store, user, device, epoch), expires_at)` 또는 `None`을 돌려준다. 만료 시각에는 시간대를 포함한다. 경로의 매장과 세대는 대조용이다. 세대는 세션 교체 시 재사용하지 않는 공개 정수다. 토큰 발급·전달 방식은 별도 승인한다.
- 비동기 `read_all(grant)`은 같은 매장의 전체 페이지를 일관되게 읽고 기존 `subscription.Ticket` 목록을 반환한다. 부분 조회·장애 시 예외를 내며 빈 목록으로 대체하지 않는다. 응답은 권한 재검사 후 `no-store`로 보낸다. 접근 거부는 403, 조회 장애는 503이다.
- 커밋이 확인된 소비자만 같은 ASGI 루프에서 `await feed.committed(store, order, version, event, at)`을 호출한다. 전송 실패로 주문을 다시 실행하지 않는다. 다중 서버 전달·Outbox 소비자 연결과 운영 한도는 별도다. 배포 시 WebSocket을 지원하는 ASGI 실행 환경이 필요하다. 현재 Core 단독 의존성에는 Uvicorn의 WebSocket 구현 패키지가 없다.

[주방 화면](../../apps/web/src/companions/ConnectedKitchen.tsx)은 `mountKitchen(element, channel)`로 열고 반환된 함수로 해제한다. 기존 복구 화면에서는 `<KitchenRecovery channel={channel} />`을 쓴다. 신뢰한 호스트가 `enabled`, `origin`, `store`, `epoch`, `pollMs`, `reconnectMs`, `timeoutMs`, `logout`(AbortSignal)을 주입하고 로그아웃 즉시 중단한다. 연습 경로와 기본 빌드는 바꾸지 않는다.

[브라우저 클라이언트](../../apps/web/src/companions/kitchenChannel.ts)는 구독 직후와 재접속 때 전체 목록을 읽는다. 신호 유실은 주기 조회로 보완한다. 개정 공백은 한 번 더 읽고 계속 어긋나면 미확인으로 남긴다. 연결 실패 중에도 HTTPS 조회를 유지하며 1008·401·403 또는 로그아웃 때 화면과 재시도를 지운다. 타이머·직원 실측·발송 결과와 쓰기는 이 조회 계약에 없다.

로컬 임시 인증서와 합성 권한·저장소로 Uvicorn과 격리 Chrome 두 탭에서 WSS, 연결 한도 초과 시 HTTPS 대체 조회, 개정 갱신과 유휴 권한 철회를 확인했다. 임시 인증서는 해당 브라우저 문맥에서만 검사를 생략했다. 실기기·운영 인증·DB 커밋·다중 서버와 공인 인증서 검증은 미실행이다.

인증자가 철회·만료를 확인한 경우 403 또는 1008로 구독을 종료한다. 인증 저장소 장애는 503 또는 1013으로 재시도하며, 동일 매장·사용자·기기·세대의 만료 연장은 허용한다.

## 서버와 주방 연결

[서버 조립 코드](../../apps/core-api/src/core_api/store_runtime.py)는 한 매장과 ASGI 프로세스 하나에서 사용하는 선택 기능이다. 기본 앱과 실습에는 등록하지 않는다. 승인된 운영 저장소와 메뉴·옵션별 제조 매핑, 검증된 기기 세션 디렉터리, 백그라운드용 계정이 준비됐을 때만 다음 순서로 연결한다.

1. create_app으로 앱을 만들고 시작 전에 mount_store_runtime(app, spec)을 한 번 호출한다. StoreRuntime의 rules로 매장을 고정한다. worker_user는 서버가 지정한 매장 구성원이다. 주문·주방·레시피별 권한을 따로 확인한다. 실시간 서버는 잠금 파일에 고정한 websockets를 설치한다.
2. authenticate는 HTTPS/WSS의 등록된 세션에서 현재 매장·사용자·기기·세대와 만료 시각을 매번 확인한다. 세션을 교체하면 세대도 교체한다. 권한 철회는 None, 인증 디렉터리 일시 장애는 예외로 분리한다. 프록시는 신뢰하는 경로에서만 원래 요청 스킴과 Host를 전달한다.
3. 쓰기 권한은 별도다. can_write가 없으면 POST를 만들지 않는다. 이 함수는 허용한 주방 사용자와 기기, 현재 세대의 권한을 서버에서 다시 대조하며 DB 잠금 안에서 네트워크를 호출하지 않는다. 조회 화면도 controls를 명시적으로 켜야 조리 버튼을 표시한다.
4. 주방 조회 주소 뒤에 주문 UUID를 붙인 POST는 Origin, Idempotency-Key와 action, version, seconds를 사용한다. start는 제조 시작, insert는 마지막 피자 투입, extend는 시간 연장, staff는 직원 완료다. 오븐이 필요 없는 메뉴는 조리 중 바로 완료할 수 있다. 204 응답 후에도 최신 저장 상태를 다시 읽는다. 409는 새 주문 상태 확인이 필요하며 전송 결과를 모르면 같은 요청 키와 내용으로만 확인한다.
5. routes는 서버가 선택한 수신처를 고정한다. 예를 들어 StoreAdapters의 routes에 relay.Route를 주입한다. 외부 호출 전에 전송 허용 및 대상과 제한 시간을 검증한다. 권한을 확인할 수 없는 수신처를 등록하지 않는다. 외부 I/O는 반드시 자체 시간 제한을 둔다. 서버 종료 시 현재 배치를 마친 뒤 DB 연결을 반납한다.
6. 로컬 갱신 신호의 버전은 주방 티켓 버전과 같다. 커밋 이후 같은 DB에서 전체 목록을 다시 읽는다. 주문 개정 번호나 전송 횟수를 갱신 버전으로 쓰지 않는다. worker_status는 한 주기의 처리 상태다. 누락·재처리 여부와 개별 전송 결과는 별도 대조한다. 여러 프로세스 또는 매장으로 확대하기 전에는 별도 배포 및 전달 설계가 필요하다.

[PostgreSQL 통합 시험](../../apps/core-api/tests/test_store_runtime.py)에서 합성 POS 접수 이후 변경 신호와 조회의 버전 일치, 쓰기 권한 분리, 직원 완료의 중복 처리와 로그인 철회를 검증한다. 실제 인증 발급, 배포 프록시, 외부 주문·알림 전송은 이 시험에 포함하지 않는다.

외부 전송은 주방 처리와 별도 루프로 매번 유효한 수신처를 조회한다. 디렉터리 장애가 발생해도 주문 준비와 주방 갱신은 독립적으로 실행한다. dispatch_status는 외부 루프의 직전 실행 상태이고, 과거 수동 대조 대상은 수신처별 Relay.manual로 확인한다.
