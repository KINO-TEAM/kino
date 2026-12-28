# 외부 주문·준비 통지·출력·토스 대조의 서버 연결

[ADR-033](../decisions/ADR-033-store-policies.md)과 [운영 저널](../architecture/domain-storage.md)의 선택 경로다. 기본 서버에서는 연결하지 않는다. D02·D05·D11·D13 검토, DBA의 선택 스키마·역할 승인, 각 공급자의 허용 경로와 매장·기기별 승인을 각각 확인한 뒤 구성한다. 이 코드에는 DDL, 계정, 네트워크 클라이언트, 장치 드라이버가 없다. 운영 설치와 실제 발송은 승인 범위 밖이다.

## 서버에서 조립하기

[StoreAdapters](../../packages/business-core/src/restaurant/workflows/operating_adapters.py)는 로그인한 사용자와 매장에 묶인 `Operations`를 받는다. 서버가 검증자와 연결 포트를 선택한다. HTTP 본문이나 장치가 이 객체들을 지정할 수 없다. 아래 인자는 모두 서버가 제공하며 자동 등록은 없다.

```python
from restaurant.workflows.operating_adapters import StoreAdapters
from restaurant.workflows.operating_toss import TossReader

adapters = StoreAdapters(
    operations,
    allow=authorize_action,
    verify=verify_input,
    current=read_confirmed_order,
    bind=resolve_endpoint,
)
routes = adapters.routes(Route)
link = adapters.receive(envelope, original_request_key, reprint=is_reprint)
report = TossReader(operations, allow=authorize_toss, read=read_verified_batch).compare()
```

- `verify(store, envelope)`는 승인된 경로의 진위·계정·매장·입력 형식을 검증하고 `VerifiedOrder(links.Link, kind, owner)` 하나만 반환한다. `links.Source.number`에는 표시번호와 구별한 채널의 고유 ID만 넣는다. 같은 매장·채널·고유 ID의 상점 UUID나 영업일이 바뀌면 충돌로 보류한다. 고객 식별자, 메모, 본문, URL, 인증값을 번호나 요청 키로 사용하지 않는다. 원문·SDK 예외를 로깅하지 않는다.
- `allow(ctx, action, subject)`와 `Operations.can_issue(ctx)`는 잠금 안에서 실행하는 로컬 권한 검사다. 순수한 판정으로 여러 번 호출할 수 있어야 한다. 수신은 `external.receive`와 검증한 주문, 전송·조회는 신호 주제와 `Dispatch`에 대해 정확히 `True`가 필요하다.
- `current(store, order)`는 원 수신과 독립적으로 대조한 현재 주문 한 건을 반환한다. 외부 참조와 원 주문의 일대일 관계, 승인된 품목·옵션·금액 대조, 개정과 배달 책임을 확인할 수 없으면 거부한다. 버전은 대조한 KINO 개정이다. 외부 순번을 그대로 대입하지 않는다. DB에서 준비한 원 주문이 없거나 취소·날짜·개정·책임이 다르면 연결하지 않는다. `links.receive`가 매장별 양방향 매핑과 최초 명령 결과, 감사 및 최초 `external.linked` 신호를 기록한다. 재출력으로 신규 주문이나 배차를 만들지 않는다.

## 전송과 재조회

서버의 `Route` 생성자를 받아 릴레이에 등록할 튜플을 돌려준다. 릴레이만 선점한 신호로 콜백을 호출한다. 매장별 소비자 이름을 재시작 후에도 유지한다. 릴레이가 시도 식별자, 늦은 응답 처리, 미확인 조회, 최초 외 최대 3회 한도와 최종 상태를 관리한다. SDK의 독립 재시도는 끈다.

| 주제와 소비자                      | 대상과 확인 근거                                                                                                                                                                                                                                     |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `order.ready` · `external_ready`   | 저장된 준비 신호와 대기 중인 통지, 원 주문과 개정을 대조한다. 배민·쿠팡이츠·요기요·땡겨요의 플랫폼 배달과 앱 포장은 해당 채널 하나, 가게배달은 `agency` 하나다. 가게배달에는 앱 키를 넘기지 않는다. 배차 요청과 홀·직접 포장 통지는 처리하지 않는다. |
| `receipt.print` · `receipt_bridge` | `Operations.issue`가 만든 사본과 버전, 발급 권한과 기기별 승인을 확인한다. 최초 단말기 등록 UUID에 묶어 사본 참조만 사용한다. 기기 교체·철회 후 자동 재출력하지 않는다. 출력 결과는 발급 이력과 수금을 바꾸지 않는다.                                |

`bind(store, destination, entity)`는 현재 승인된 계정 또는 단말기 등록 세대에 묶인 `Endpoint(store, destination, id, send, check)`를 반환한다. 누락·철회 시 거부한다. 신호와 대상 조회 후 잠금을 풀고 현재 책임과 포트를 확인한다. 다시 잠가 신호·대상과 권한을 재검사하고 최초 신호 UUID와 목적지를 저널에 고정한다. 커밋한 뒤에만 SDK 포트를 호출한다. 기기나 SDK에는 세션과 저널 접근 권한을 주지 않는다.

`send(job)`과 `check(job)`는 같은 `job.key`를 사용한다. 후자는 조회만 한다. 정규화한 `Acknowledgement(store, endpoint, key, entity, status)`의 네 식별자가 모두 일치해야 한다. 준비 통지는 `confirmed`, 기기는 `printed`만 성공이다. `not_delivered`는 공급자가 미전달과 일시 실패를 모두 확정한 경우에만 사용한다. 이때 준비 통지만 `retry`가 가능하다. 영구 실패·목적지 변경은 `manual`, 응답 유실·불일치는 `unknown`으로 조회부터 진행한다. 조회로 확인할 수 없으면 `manual`이다. 실기 결과 증거가 없는 발급·접수는 출력 성공으로 세지 않는다.

## 토스 읽기 대조

[TossReader](../../packages/business-core/src/restaurant/workflows/operating_toss.py)는 매장 조회 권한과 로컬 `allow(ctx)`를 확인하고 잠금 밖에서 `read(store)`를 한 번 호출한다. 승인된 두 자료에서 정규화한 `TossBatch`에 POS·Pay 통지, 독립적인 거래와 수금 참조 연결, 매장·주문·개정별 전화 또는 카운터 접수 근거를 넣는다. 잘못된 매장이나 형식은 배치 전체를 거부한다. 다시 권한을 검사하고 현재 주문의 항목·옵션·합계와 수금 원장을 읽어 `toss_collections.reconcile`로 대조한다. 앱 연결·선결제는 제외하고 누락·중복·충돌을 분리한다. 결과는 완전한 한 배치 기준이다. 원문 저장, 배치 간 누적, 자동 수금·승인·환불은 없다.

[단위 검사](../../packages/business-core/tests/workflows/test_operating_adapters.py)와 [격리 PostgreSQL 통합 검사](../../packages/business-core/tests/workflows/test_operating_adapters_db.py)를 분리한다. 통합 검사는 관리자가 로컬 `./kino db test`로 실행한다. 실제 릴레이와 공급자별 검증자, 장치 인증·결과 증거와 외부 권한은 별도 확인 대상이다. 중단할 때는 신규 수신과 소비를 멈추고 최초 키·미확인 기록을 보존해 원 경로에서 대조한다.

## 외부 취소 사실과 직원 대조

승인된 서버만 `verify_cancel(store, raw)`로 진위와 최종 취소가 확인된 고유 키를 검증해 Source를 반환한다. 현재 취소인지 확인할 수 없으면 거절한다. 이 경로는 기본 미설정이다. `StoreAdapters.cancellation(raw)`은 external.cancel 권한과 매장을 확인하고 기존 매장 잠금 안에서 취소 사실을 한 번만 표시한다. 접수 전에는 뒤늦은 연결을 거부한다. 이미 연결된 주문은 내부 주문·수금·재고를 바꾸지 않는다. `pending_cancellations()`는 주문 조회와 external.cancel.list 및 개별 권한이 있어야 읽는다.

- owner는 점주 확인, stop_kitchen은 주방 중단 긴급 확인, waste_refund는 실제 직원 완료 후 폐기·환불 확인이다. 이미 내부 취소된 주문과 미접수 차단은 대기 목록에서 제외한다.
- 취소를 확인한 뒤 새 준비 통지 선점은 수동 대조로 보낸다. 이미 외부에 전달 중인 호출은 회수할 수 없다. 재전송하지 말고 채널과 대조한다. 실제 발송 전에는 채널별 적용과 권한 검토가 필요하다.
- `ready_target`은 가게배달은 agency, 자체배달과 앱 포장은 해당 플랫폼, 전화·방문 포장은 pos, 홀은 hall로 구분한다. pos와 hall은 내부 안내로만 처리한다. 미승인 전송은 직원이 처리한다.

[ADR-035 Q16~18](../decisions/ADR-035-store-actions.md)에서 매장·플랫폼·고유 ID를 승인했다. 외부 채널의 고유 ID 증명과 D13 운영 반영은 별도다.
기존 연결은 확인되나 주문 상태를 읽을 수 없으면 review로 보류하고 확인된 취소 사실은 유지한다. 취소된 원주문은 재출력 목적의 신규 외부 연결도 차단한다. 기존 발급 사본의 조회·재출력은 별도 전표 권한을 따른다.
