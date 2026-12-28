# 한 매장 Core 실행과 연결 경계

[DB 이관](../architecture/domain-storage.md) · [등록 파일 준비](store-enrollment.md) · [주방 화면](kitchen-screen.md) · [근거 조회](store-facts.md) · [성근과 협의할 사항](../architecture/store-handoff.md)

## 서버 설정

기본 Lightsail 서비스에서는 추가 라우터가 꺼져 있다. [선택 구성](../../deploy/lightsail/compose.store.yaml)을 기본 compose.yaml 위에 겹쳐 쓸 때만 API가 `/run/kino/store.json`을 읽는다. 파일을 받지 못하거나 내용이 틀리면 서버를 시작하지 않는다. API는 kino_app만 사용한다. 서버 한 대에 매장 하나와 ASGI 프로세스 하나를 둔다. 사전 합의 없이 운영 서버에 적용하지 않는다.

1. 격리한 DB 복제본에서 Core 버전과 매장 계정, 소속, 복구 자료를 확인한다. 기본 migrate 뒤 별도 maintenance 서비스인 migrate-store가 같은 PostgreSQL 컨테이너의 루프백에 접속한다. 이미 데이터가 있는 무버전 스키마를 덮어쓰지 않는다.
2. [발급한](store-enrollment.md) profile.json만 서버의 secrets/store.json에 읽기 전용으로 둔다. 컨테이너 UID 10001만 읽도록 소유권과 권한을 설정한다. 준비 파일이나 기기 코드를 이미지에 넣지 않는다. 실제 토큰·PIN·쿠키·기기 코드와 요청 본문을 로그로 남기지 않는다.
3. 워커가 시작되기 전에 스키마 개정, 권한과 매장 격리를 확인한다. worker는 설정된 매장의 레시피 게시 권한을 가진 사용자다. 메뉴 UUID와 옵션 UUID·수량 조합마다 피자 여부와 레시피 개정을 지정한다. 중복 매핑, 기초 재고 누락, 단위 불일치, 같은 개정의 배합 변경은 거부한다. 기존 잔액을 덮어쓰지 않는다. 기초 재고는 첫 이동에서 고정되며 가용량은 기초량에서 예약량과 소진량을 뺀 값이다.
4. [주방 빌드](kitchen-screen.md)를 같은 HTTPS 출처에 제공한다. 신뢰한 프록시만 Host·프로토콜을 전달하고 WebSocket 업그레이드를 지원해야 한다. 외부 공급자 routes가 없으므로 주문 완료를 배달앱에 전송했다고 표시하지 않는다.
5. 중지할 때 신규 등록과 쓰기를 막고 대기 내역을 확인한 뒤 추가 서비스를 내린다. 기본 API로 복귀하더라도 주문·기기 이력은 남는다. 재활성화 전 기존 기기 철회와 이전 영업일 누락을 검토한다. 버전표 삭제나 강제 다운그레이드를 하지 않는다.

## 인증과 API

모든 경로는 같은 HTTPS 출처다. 변경 요청은 Origin 필수이며 URL에 인증 자료를 받지 않는다. 일반 POS의 주문 생성은 기존 Cognito 액세스 토큰과 멱등 키를 쓴다. 기기 쿠키로 일반 POS 로그인을 대체하지 않는다.

아래 표에서 매장 경로는 `/v1/stores/{store_id}`다.

| 경로                                   | 조건과 동작                                                                                                                                                             |
| -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| POST 매장 경로/devices/session         | 등록된 사용자 Bearer와 JSON의 device UUID, 일회용 code가 모두 일치해야 한다. MFA를 마친 계정의 기기 등록 클라이언트가 호출한다. 등록 코드는 기기별로 안전하게 제공한다. |
| GET /v1/store/session                  | HttpOnly·Secure·SameSite Strict 쿠키로 device, store, session, epoch, use, expires_at을 읽는다.                                                                         |
| DELETE 매장 경로/devices/session       | 해당 세션을 철회하고 쿠키를 만료시킨다. 재등록에는 새 코드와 더 높은 세대가 필요하다.                                                                                   |
| POST 매장 경로/devices/{device}/revoke | POS 세션, 같은 점주 Bearer와 이 요청의 PIN으로 대상 기기를 철회한다.                                                                                                    |
| GET 매장 경로/devices/stock            | 점주 POS만 name, unit, opening, reserved, consumed, available 목록을 본다.                                                                                              |
| GET 매장 경로/devices/shift            | 점주 POS 전용이다. 현재 영업일의 레시피별 재료 예약·사용 추정, 미집계·폐기 검토 건수, 조회 시점의 주방 혼잡도를 제공한다.                                               |
| POST 매장 경로/devices/closing/{day}   | POS 세션, 같은 점주 Bearer와 JSON의 pin으로 지정 영업일의 합계만 확인한다.                                                                                              |
| 매장 경로/desk                         | 로그인과 POS 세션을 모두 재확인한다. 주문 최신 개정과 예약 조회·변경을 연결한다. 금액 변경과 취소용 승인 발급기는 연결하지 않았다.                                      |
| 매장 경로/kitchen/{epoch}              | 주방은 pos와 kitchen만 조작한다. display는 읽기 전용이다.                                                                                                               |
| 매장 경로/facts/{epoch}                | POS 세션의 조회만 제공한다. 수금 영역은 제외한다. Agent Host에는 기기 쿠키나 DB 자격 증명을 전달하지 않는다.                                                            |

등록 만료 10분, 기기 세션 기본 8시간, PIN 6~12자리와 5분간 실패 5회 제한은 시험 설정이다. 점주 인증은 매장·사용자·세션·영업일이 같은 단일 마감 요청에 한해 사용한다. 별도의 금액 변경·수금·취소 승인으로 재사용할 수 없다. [통합 시험](../../apps/core-api/tests/test_store_install.py)은 로컬 합성 계정으로 수행한다. 실제 MFA 발급, 운영 DB 적용, 실기, 결제, 푸시, 배달 플랫폼 전송은 별도다.

## 오늘의 운영 조회

등록 점주 POS의 `GET /v1/stores/{store_id}/devices/shift`는 쿼리 없이 현재 영업일만 조회한다. 기기 세션을 조회 전후에 대조한다. 응답의 `checks`는 영업일 내 확인할 주문별로 `number`(주문번호), `status`, `pies`를 한 번씩 담는다. 고객 정보나 주문 UUID는 제공하지 않는다.

- `queued`와 `sent`는 타이머 만료 뒤 직원 완료가 없는 통지 대기와 통지 완료다. `pies`는 해당 주문의 피자 판수다. 현재 주방의 `load.packing`은 이전 영업일 미완료 주문까지 포함하므로 이 판수를 더하지 않는다. 주방 근거가 부족하면 `load`는 null이다.
- `waste_review`와 `missing`은 각각 폐기 검토와 집계 누락이다. `pies`는 null이고 재료 합계에서 제외한다. 재고 근거가 부족하면 누락으로 분류하며 접수 원장에서도 번호를 확인할 수 없으면 `number`도 null이다.
- 화면은 서버 관측 시각과 기기 경과 시간을 모두 확인한다. 미래 시각, 10초 이상 지난 자료, 같은 시각의 재응답은 거부한다. 재연결 시 이전 요청과 제안을 폐기한다. 제안은 기본 꺼짐이며 재고, 주문, 접수 설정을 바꾸지 않는다.

## 시험 구성의 한계와 운영 전환

이 구성으로 D06·D13·AUTH-01·WIRE-04의 운영 정책을 확정하지 않는다. API는 쿠키와 HTTP 입력만 다루고 [세션 업무](../../packages/business-core/src/restaurant/workflows/device_sessions.py)가 매장별 트랜잭션에서 기기와 PIN을 대조한다. 레시피와 잔액은 [재고 모듈](../../packages/business-core/src/restaurant/inventory/public.py)의 공개 함수로 읽는다. 매장별 쓰기 잠금 안에서 PIN 시도를 먼저 예약하고 해시 계산 전에 잠금을 해제한다.

- 세션 만료·로그아웃·등록 응답 유실 시 일회용 코드를 다시 쓸 수 없다. 로그아웃 전에 재등록 가능 여부를 확인한다. 현재 발급 도구는 전체 묶음을 갱신하므로 영업 외 시간에 기존 세션을 철회하고 서버 설정 교체 후 모든 기기를 다시 등록한다. 운영 전에는 기기별 갱신 절차, PIN 길이 및 해시 파일과 독립된 추가 보호를 검토한다.
- TLS 종료 프록시를 쓰면 매장 전용 설정에서 Uvicorn의 FORWARDED_ALLOW_IPS에 실제 직전 프록시 주소만 지정한다. 프록시는 외부에서 온 전달 헤더를 덮어쓰고 원래 Host와 HTTPS 프로토콜을 전달한다. 전체 허용은 금지한다. 프록시를 거친 HTTPS·WSS 및 위조 헤더 거절을 배포 전에 확인한다.
