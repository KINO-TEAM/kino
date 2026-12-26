# ADR-033 · 직원 완료 기준 재고와 현석 담당 24건의 운영 정책

## Status

2026-12-27 KST 현석 승인. 15개 추천안에서 완료 후 사유, 보관 대상, 재고 차감 시점을 수정했다. ADR-017·027의 조리 시작 시 소비와 모든 취소의 사유 필수 규칙은 아래 기준으로 대체한다. 이전 합성 시험 결과는 당시 코드의 근거로만 남긴다.

## Context

피자 두 판을 접수하고 한 판으로 변경한 뒤 마지막 피자를 오븐에 넣는다. 6분 뒤 준비 통지가 먼저 나가더라도 재고 한 판은 예약 상태다. 직원이 완료를 누른 뒤에만 한 판을 소비한다. 같은 버튼을 다시 누르거나 백그라운드 작업이 재시작돼도 소비와 통지는 각각 한 번이다. 이후 취소하면 폐기 여부를 확인하고 사유는 받지 않는다.

## Decision

### 주문과 수금

1. **ORD-06·07** 주문 UUID와 번호를 유지한다. 기존 수량의 접수 가격을 보존하고 추가·교체분에는 현재가를 쓴다. 조리 전 수정은 허용하고 조리 중에는 주방 확인을 받는다. 완료 전 취소는 사유와 점주 PIN이 필요하다. 직원 완료 후 수정·취소는 점주 PIN 확인을 유지하되 사유를 묻거나 저장하지 않는다. 취소 시 폐기 여부는 명시적으로 받는다. 권한, 개정, 시각, 변경 내용 감사는 유지한다. 타이머 만료만으로 완료 예외를 열지 않는다.
2. **PAY-01** 주문과 별도로 현금·외부 카드 확인·부분 수금·미수를 기록한다. 주문 영업일과 실제 수금일을 분리하고 앱 선결제는 직접 수금 합계에서 제외한다. 금액 변경은 점주 PIN, 수금 후 변경은 정정과 차액 대조가 선행한다. 자동 환불은 없다.
3. **ORD-05·POS-05·POS-04·SOURCE-01** 서버의 주문 복구용 기록만 [ADR-010](ADR-010-shared-writes.md)의 KST 달력 3개월을 적용한다. 실패는 최초 기록, 성공은 성공 시각이 기준이며 성공 전환 때 한 번 다시 계산한다. 재시도와 조회는 연장하지 않는다. 만료 월에 같은 날짜가 없으면 말일로 맞춘다. 기기 미저장 초안은 암호화해 최대 24시간 보관하고 접수 확정 시 폐기한다. 다른 매장·사용자는 복구할 수 없다. 결과 불명은 기존 키로 조회하고 만료 후에도 새 주문으로 자동 전송하지 않는다. 주문·수금 원장, 고객 자료, 백업에 일괄 삭제를 적용하지 않는다. 마감은 점주 PIN과 매장·영업일을 확인한다. 허용된 CSV·Excel만 읽고 공통 키 또는 비교 기준 미확인 시 주문별 연결을 금지한다.

### 메뉴와 재고

4. **CAT-03·PRICE-01** KINO 카탈로그를 기준으로 매장·채널·사이즈별 전후 금액을 보여 준다. 피자 인상 요청에 토핑·사이드·세트는 기본 제외한다. 관리자만 변경하며 가격 변경은 점주 PIN과 개정 일치가 필요하다. 채널별 성공과 미확인을 나눈다.
5. **INV-03** 도우는 중량, 음료·박스는 개수, 소스는 제공 정책, 나머지는 레시피 추정과 실측 보정으로 다룬다. 실제 재료량과 포장 환산값은 현석이 제공할 때까지 미확인이다. 누락값을 0으로 계산하지 않는다.
6. **INV-04** 접수 시 예약하고 수정은 차이만 조정한다. 조리 시작·오븐 투입·시간 경과·외부 응답은 차감 근거가 아니다. 직원 완료 시 해당 개정의 예약을 한 번만 소비한다. 취소 시점별 처리는 아래 표를 따른다. 부족 시 경고만 한다.

| 취소 시점             | 폐기 확인      | 취소 직후 재고                           |
| --------------------- | -------------- | ---------------------------------------- |
| 조리 시작 전          | 불필요         | 예약 즉시 해제                           |
| 조리 중, 직원 완료 전 | 예             | 예약 보류, 폐기 대조 대상                |
| 조리 중, 직원 완료 전 | 아니오         | 예약 보류, 잔량 대조 대상                |
| 직원 완료 후          | 예 또는 아니오 | 소비 이력 유지, 이중 차감·자동 복원 금지 |

조리 중 보류분은 매장 마감 때 점주가 실측과 대조할 대상으로 표시한다. 폐기 응답만으로는 일반 소비나 복원을 실행하지 않는다. 실측 보정·보류 해제의 쓰기 권한과 DB 처리는 D03·D13 검토에 남긴다.

### 주방·장치·전달

7. **KDS-03·04** 마지막 판 투입부터 6분이며 만료 전에 연장한다. 직원이 먼저 완료하면 바로 통지하고 이미 통지한 경우 직원 시각과 재고만 반영한다. 직원 확인이 없으면 만료와 예상 포장 대기, 통지 결과를 따로 보인다. 누락된 직원 확인은 마감 때 대조한다.
8. **LOAD-01** 초기 제안 기준은 미완료 0~2판 여유, 3~5판 보통, 6판 이상 혼잡이다. 혼잡 시 시간 연장을 제안하고 10분 지속되면 일시 중지를 제안한다. 추정 포장 대기를 분리하고 불완전한 근거로 자동 중단하지 않는다.
9. **EXT-02·SYNC-01** 매장·출처·외부 키와 원 주문을 대조한다. 가게배달과 플랫폼 배달의 통지 대상을 구분한다. 확정된 일시 실패만 최초 외 최대 3회 재시도한다. 불명은 조회부터, 한도 소진·확인 불가·목적지 변경은 수동 대조다. 재시작으로 한도를 초기화하지 않는다.
10. **RES-01** 주문 참조는 orders, 일정은 operations, 기한 처리는 워커로 분리하는 방향이다. 기본 30분 전 알림을 변경할 수 있다. 취소와 개정은 이전 작업을 무효화한다. 실기 발송 동의와 DB 경계는 별도다.
11. **BRIDGE-01·RCP-02** Windows Bridge는 Electron과 분리한다. DB 직접 접근을 금지한다. 고객·주방·배달용 사본, 정정·재출력, 기기 시도와 수금 이력을 구분한다.
12. **EVENT-01** PostgreSQL Outbox 직접 조회를 기본으로 한다. Procrastinate와 python-statemachine은 비교 시험에 두고 OpenTelemetry는 장애 격리 후 단계적으로 도입한다.
13. **WIRE-04** WSS는 변경 신호, 인증된 REST는 재조회 경로다. 단일 서버에서 Redis를 필수로 두지 않는다. 다중 서버 신호 전파와 비서의 짧은 문맥에 한해 Redis를 비교한다. Redis 중단이나 신호 유실이 주문 확정을 막거나 주문 재생성을 일으켜서는 안 된다.

### 관찰과 비서

14. **DESK-03·TRACE-02** 질문 당시 선택과 최신 접수를 분리한다. 최근 행동은 메모리에 최대 5분·30건만 둔다. 키 입력·화면 전체는 수집하지 않는다. 합성 시험에서만 관찰 30일·비식별 집계 1년을 가정한다. 실제 수집·보관 승인과 복구 기록 3개월은 별개다.
15. **FLOW-01** 분석 가능한 수동 마감 영업일에서 5회 이상이면서 80% 이상인 반복 흐름만 후보로 한다. 피크에는 보류하고 거절 후 7일은 숨긴다. 수락 자체로 업무 실행 권한을 주지 않는다.

## Alternatives and consequences

Redis Pub/Sub는 접속이 끊긴 구독자에게 과거 메시지를 재전달하지 않는다. Streams는 재처리가 가능하나 별도 보관·확인 체계가 필요하다. 두 번째 업무 원장을 두지 않는다. 단기기억은 매장·기기·세션 범위와 만료를 명시하고 캐시가 사라지면 재조회한다. 다중 서버 도입 시 같은 부하에서 지연, 복구 누락, 중복과 메모리 사용량을 비교한다.

## Evidence

[이벤트 직접 조회와 큐 실험](../../tasks/completed/RELAY-01.json) · [주방 전이 비교](../../tasks/completed/TICKET-01.json) · [Redis Pub/Sub](https://redis.io/docs/latest/develop/pubsub/) · [Streams](https://redis.io/docs/latest/develop/data-types/streams/) · [키 만료](https://redis.io/docs/latest/commands/expire/)

격리한 로컬 Redis 7.4.12에서 만료 후 키 부재, 구독 전 발행 유실과 접속 중 수신, Streams 미확인 항목 인계 후 확인을 관찰했다. 운영 성능이나 실제 서버 장애 복구 시험은 수행하지 않았다. 공통 DB·소비자 계약 검토와 실기 검증은 [작업표](../../tasks/backlog.json)에 남긴다.

### 로컬 Redis 확인 절차

미리 받아 둔 이미지에서만 실행한다. 서버 버전 7.4.12로 아래 세 단계가 통과했다. 결과는 컨테이너가 사라지기 전 표준 출력으로만 확인했다.

```sh
docker run --rm -i --pull never --network none --read-only --tmpfs /tmp:rw,nosuid,nodev,noexec,size=16m --tmpfs /data:rw,nosuid,nodev,noexec,size=16m --user redis --entrypoint sh redis:7.4-alpine -se <<'REDIS_CHECK'
set -eu
redis-server --version
redis-server --dir /tmp --bind 127.0.0.1 --port 0 --unixsocket /tmp/kino.sock --save "" --appendonly no --logfile /tmp/test.log &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for i in $(seq 1 40);do [ -S /tmp/kino.sock ] && break;sleep .05;done
rc(){ redis-cli -s /tmp/kino.sock --raw "$@"; }
test "$(rc ping)" = PONG
rc set demo:A:context 42 PX 200 >/dev/null
test "$(rc exists demo:B:context)" = 0
sleep .35
test "$(rc exists demo:A:context)" = 0
echo 'PASS independent namespaces and expiration'
test "$(rc publish demo:A:orders missed)" = 0
rc subscribe demo:A:orders >/tmp/messages &
sub=$!
for i in $(seq 1 40);do [ "$(rc pubsub numsub demo:A:orders | tail -1)" = 1 ] && break;sleep .05;done
test "$(rc publish demo:A:orders fresh)" = 1
sleep .2
kill "$sub"
grep -q fresh /tmp/messages
! grep -q missed /tmp/messages
echo 'PASS offline publication lost, online signal received'
rc xgroup create demo:stream worker 0 mkstream
rc xadd demo:stream 1-0 version 1
rc xreadgroup group worker a count 1 streams demo:stream '>' >/dev/null
test "$(rc xpending demo:stream worker |head -1)" = 1
rc xautoclaim demo:stream worker b 0 0-0 count 1 |grep -q '1-0'
test "$(rc xack demo:stream worker 1-0)" = 1
test "$(rc xpending demo:stream worker |head -1)" = 0
echo 'PASS Stream pending entry claimed, acknowledged'
REDIS_CHECK
```

### 직원 완료 적용 범위

[가상 매장 거래](../audit-orders.md)와 POS 주방 연습 화면에서 6번 결정을 적용한다. 2026-12-27 현석 승인으로 ADR-017·027의 조리 시작 소비를 대체한다. #227에서 확정한 정책에 따라 조리 시작은 예약 유지, 직원의 직접 완료만 한 번 소비한다. 취소 시 보류분의 실측 보정과 운영 DB 적용은 분리한다.
