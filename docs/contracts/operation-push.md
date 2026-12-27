# RES-01 · PUSH-01 예약 알림 연결 계약

[운영 연결 코드](../../packages/business-core/src/restaurant/workflows/operation_push.py)는 [ADR-033 §10·12](../decisions/ADR-033-store-policies.md)의 예약 일정과 PostgreSQL 직접 조회를 따른다. [선택 저장소](../../deploy/optional/store_operations.sql) 안에서만 동작한다. 공통 migration, 배포 설정, 실기 등록, 발송 권한은 변경하지 않는다. D09의 수신 대상·동의·채널·보관과 D13의 저장 경계·워커 권한은 별도 승인이 필요하다.

## 서버에서 연결하는 순서

1. 인증된 매장 문맥으로 [Operations](../../packages/business-core/src/restaurant/workflows/operating.py)를 구성한다. POS는 `ops.book(Booking(store, ref, version, at, minutes=30), key)`로 등록·변경한다. 최초 버전은 0이다. 변경·취소에는 현재 개정을 넣고 취소에는 `cancel=True`를 준다. 시간대가 있는 시각만 받으며 UTC 기한과 KST 영업일을 계산한다. `read_schedule(ops, ref)`는 주문 조회 권한으로 최신 일정을 반환한다. 미등록은 `None`, 취소는 새 개정의 `due=None`이다. 이전 발송 신호는 무효가 된다. 기한 처리는 조리 상태를 바꾸지 않는다.
2. 서버가 승인한 세 함수를 `ReservationPush(ops, allow, bind, verify_receipt)`에 주입한다. 하나라도 없으면 등록과 수신 확인을 거부하고 발송 경로를 만들지 않는다. 기본 공급자와 모의 대체 경로는 없다.
3. 기기 등록 때 서버가 확인한 `Registration(store, device, generation, endpoint)`와 멱등 키를 `register`에 준다. 매장·기기·연결 참조는 UUID, 동의 세대는 양의 정수다. `endpoint`는 서버의 불투명한 등록 참조다. 토큰, 연락처, 고객명, 주문 내용, 원본 증명과 공급자 오류 원문은 저장하거나 로그로 넘기지 않는다.
4. 매장별 워커가 매 주기 `poll(limit=20)`을 호출한다. 활성 기기 경로를 다시 구성하고 `ops.release_due(limit)` 후 기기별로 [Relay](../../packages/business-core/src/restaurant/workflows/relay.py)를 실행한다. 한도는 1~100이며 기한 처리와 각 경로에 따로 적용된다. 공용 Worker를 사용하면 매 주기에 `routes()`로 갱신한 Route를 넘기고 Worker가 기한 처리와 조회를 맡는다. 두 경로를 중복 실행할 필요가 없다.
5. 기기에서 도착한 증거는 `acknowledge(proof, key)`로 검증한다. `status(registration, ref, version)`의 `state`와 `received_at`을 별도 표시한다. 개정·취소 후에도 권한이 있는 사용자는 이전 개정의 이력을 조회할 수 있다.

## 신뢰 경계

| 서버 함수                                  | 필수 확인                                                                                                                                                                                                                                                                          |
| ------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `allow(ctx, action, registration, signal)` | 현재 매장 소속과 업무 권한에 더해 행위자·기기·세대·승인 대상을 검사한다. `register`, `revoke`, `route`, `status`에는 signal이 없다. `send`, `check`, `ack`에는 해당 신호가 들어간다. 등록 요청 자체를 동의 근거로 쓰지 않는다. 트랜잭션 내 로컬 검증이며 정확히 `True`만 허용한다. |
| `bind(store, device)`                      | 서버 등록부에서 매번 현재 `Endpoint(registration, consented, enabled, send, check)`를 반환한다. 매장·기기·세대·연결 참조가 일치하고 동의와 활성 값이 모두 `True`여야 한다. 토큰 해석은 승인된 공급자 연결부 안에서만 한다.                                                         |
| `verify_receipt(store, proof)`             | 인증된 기기 증거와 발송 키를 검증하고 해당 `Notice`만 반환한다. 클라이언트가 주장하는 기기 ID, 공급자 접수 응답, 브라우저 표시만으로는 승인할 수 없다.                                                                                                                             |

`send(notice)`는 승인된 SDK의 발송을, `check(notice)`는 같은 `notice.key`의 결과 조회만 호출한다. 키는 신호 UUID와 매장·기기·동의 세대·연결 참조·예약·개정으로 정해진다. 공급자 응답의 대상을 실제로 확인한 뒤에만 `Reply(notice, state)`를 반환한다. SDK 자체 재전송은 꺼 둔다. 잠금 화면에는 고객 정보 없이 예약 알림 종류와 불투명한 참조만 사용한다.

## 철회·경합·복구

- 등록, 철회, 수신 확인은 매장·행위자·업무·키에 입력과 결과를 묶고 변경과 감사를 함께 커밋한다. 같은 키의 다른 입력은 거부한다. `revoke(registration, key)`는 서버 권한을 확인하며 공급자 장애 중에도 가능하다. 재등록은 더 큰 세대만 허용한다. 같은 등록의 재요청은 시작 시각을 옮기지 않는다.
- 서버 시계로 등록 전 기한을 차단한다. PostgreSQL의 `clock_timestamp()`로 기록한 등록 경계와 같거나 이전인 신호도 제외한다. 재등록 뒤 새 소비자가 이전 신호를 선점해도 발송할 수 없다. 예약 시각이 지난 뒤 최초 발송은 차단하고 기존 건의 대조와 수신 확인은 허용한다.
- 등록부 조회 전후로 매장·권한·세대, 살아 있는 신호, 현재 예약 개정·기한·해제 여부, Relay 임대를 대조한다. 동일 임대에서 발송 키를 먼저 커밋한다. 등록부 조회, SDK 호출과 기기 증거 검증은 매장 거래 밖에서 한다. 커밋과 외부 호출 사이의 취소 경합이나 이미 접수된 알림의 회수는 DB로 보장할 수 없다. 기기는 표시 전에 최신 개정을 다시 확인해야 한다.
- `accepted`만 Relay의 `confirmed`로 기록한다. 이때 수신 시각은 비어 있다. 유효한 기기 증거가 같은 발송 기록과 현재 예약·기기에 연결될 때 최초 확인 서버 시각을 한 번 기록한다. 발송 미확정이면 `NOT_SENT`로 거부한다. 개정·취소·철회 후 늦게 온 증거는 반영하지 않는다.
- 응답 유실이나 대상 불일치는 `unknown`으로 남긴다. 재시작 후 미확정 건이나 임대가 만료된 `sending` 건은 원래 발송 키로만 조회한다. 발송 기록 부재, 조회 불명, `rejected`, `not_delivered`, 대상 변경은 `manual`로 넘긴다. 승인된 푸시 재전송 정책이 없어 자동 재발송하지 않는다. 중단할 때는 워커 경로를 제거하고 기존 예약·시도·수신 기록을 보존한다.

## 검증 범위

[회귀 테스트](../../packages/business-core/tests/workflows/test_operation_push.py)는 합성 데이터만 사용한다. 단위 검사는 `.venv/bin/python -m pytest -m "not integration" packages/business-core/tests/workflows/test_operation_push.py`로 실행한다. PostgreSQL 통합 사례는 관리자가 `./kino db test`로 전용 `kino_test`에서 실행한다. 두 매장, 동시 선점, 재등록, 등록부 조회 중 개정·철회, 응답 유실과 중단 후 대조를 다룬다. 실제 공급자와 실기 수신, 운영 권한, 실환경 장애 복구는 별도 검증 대상이다.
