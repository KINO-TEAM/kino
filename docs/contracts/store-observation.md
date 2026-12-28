# 매장 관찰·주방 부하·마감 조회의 내부 연결

[ADR-033](../decisions/ADR-033-store-policies.md) 3·8·14·15번과 [운영 저장소](../architecture/domain-storage.md)의 매장 거래를 사용한다. 새 HTTP 경로, Worker 실행 등록, 권한 부여와 자동 설치는 없다. [선택 SQL](../../deploy/optional/store_operations.sql)의 기존 entries와 history를 사용한다. 신호는 티켓 최초 등록 시각 확인에만 읽는다.

## 호출 전제

인증된 매장과 사용자로 만든 [Operations](../../packages/business-core/src/restaurant/workflows/operating.py)를 아래 세 진입점에 전달한다. 요청자가 매장 설정이나 권한 판정 함수를 제공할 수 없다. 각 호출은 ORDER_READ로 소속을 다시 확인하고 같은 매장 잠금 안에서 별도의 허용 여부를 확인한다. 허용 함수가 없거나 반환값이 정확히 True가 아니면 차단한다. 모든 확인 함수는 서버가 관리하는 로컬 증빙만 대조한다. 네트워크 호출과 파일 읽기는 거래 밖에서 끝낸다.

### TRACE-02 · FLOW-01

[Observations](../../packages/business-core/src/restaurant/workflows/operation_observation.py)에 매장별 capacity, retention, allow(ctx, action)을 명시한다. 허용할 작업은 collect, manual, read, backup, recover, erase, withdraw, proposal, reject, pressure 중 따로 정한다. 동의 철회 뒤에도 삭제·복구 대조 담당의 권한은 수집 권한과 독립해 확인한다. D09·D13 승인 전에는 합성값으로만 시험한다. 운영 보존 기간에 기본값이 없다. 현재 TraceBook이 받는 기한의 상한은 합성 시험의 30일이다. 주문 복구 기간은 적용하지 않는다.

1. POS 거래가 끝난 뒤 별도 소비자가 `collect(ref, {"count": n}, deadline)`을 호출한다. 매장별 UUID, 음수가 아닌 정수 한 개, 시간대가 있는 기한만 받는다. 자유 입력·키 입력·화면·메모·연락처를 넘기지 않는다. 재시도에는 같은 키와 최초 기한을 사용한다. 한도 초과와 만료, 삭제한 키는 수집하지 않는다.
2. `backup()`은 현재 요약만 복구용으로 복사한다. 재시작과 주기적인 정리에서 `recover()`가 삭제·철회·기한과 접수 기록을 대조하고 미처리분만 반영한다. `results()`는 반영한 일반 건수만 돌려준다. 조회 때도 만료를 확인한다. `erase(ref)`와 `withdraw()`는 현재 자료와 복구용 사본, 연결된 제안 근거를 정리한다. 철회는 매장 단위로 후속 수집을 막는다.
3. 복구용 사본과 처리 기록·삭제 키는 같은 DB의 별도 항목이다. 물리 백업 전체를 과거로 되돌린 경우 이 코드만으로 이후 철회를 알 수 없다. 별도로 보전한 최신 삭제·철회 기록을 대조할 때까지 조회와 재생을 닫아 둔다. 삭제 키 보관 및 회수 정책과 정기 실행 주기는 별도 승인 대상이다.
4. 수동 마감은 `manual(row, deadline)`에 전달한다. 서버의 verified_manual(ctx, row)가 매장·사건·영업일·수동 실행·성공 여부를 원장과 대조해야 한다. 정해진 워크시트 열기 → 합계 두 번 입력 → 장부 복귀 순서만 받는다. 단계 원문은 저장하지 않고 기한 안의 건수와 영업일·성공 여부·관찰 시각만 연결한다.
5. 점주에게 `proposal(peak=False)`를 호출하기 전에 피크 여부를 확인한다. 매장 주방 조회도 별도로 허용해야 한다. 피크, 주방 미확인·혼잡, 같은 근거의 재노출은 보류한다. 분석 가능한 수동 영업일마다 성공을 최대 한 번 세고 5일 이상이면서 80% 이상이면 후보를 반환한다. `reject(ref)`는 표시한 제안과 남은 근거를 확인하고 같은 매장·작업자의 다음 제안을 7일간 숨긴다. 매출을 반환하거나 일정을 등록하지 않는다.

### LOAD-01

[KitchenMonitor](../../packages/business-core/src/restaurant/workflows/operation_pressure.py)에 allow(ctx)와 승인된 max_gap을 전달하고 `sample()`로 읽는다. 매장 마감 시각을 기준으로 당일 접수의 티켓 누락을 확인하고, 전날부터 남은 티켓도 포함한다. 미완료 행마다 현재 주문 개정·제조 매핑과 대조한다. 최초 주방 티켓 생성부터의 최장 대기와 연속 혼잡 시간은 별개다. 타이머 만료로 통지가 대기열에 들어가거나 발송된 판은 예상 포장으로만 센다. 발송 성공이나 직원 완료를 추정하지 않는다.

- 미완료 0~2판은 여유, 3~5판은 보통, 6판 이상은 혼잡이다. 근거가 불완전하면 결과가 없으며 연속 시간을 지운다. 표본 간격 초과나 시계 역행도 연속 시간을 끊는다. 최근 시각과 혼잡 시작만 매장별로 유지한다.
- 표시 직전에 `sample.suggest(at, enabled=..., rejected=...)`에 현재 설정과 거절 상태를 전달한다. 거절 여부가 미확인이거나 표본이 만료되면 숨긴다. 혼잡 시 시간 연장, 10분 지속 시 일시 중지만 제안한다. 채널 상태와 필수 알림을 변경하지 않는다.

### POS-04 · SOURCE-01

[ClosingDesk](../../packages/business-core/src/restaurant/workflows/operation_closing.py)의 `read(store, day)`는 점주 역할, 등록된 세션, allow(ctx, target), verified_pin(target)이 돌려준 유효한 PinEvidence를 모두 요구한다. 세션 해제나 교체 시 허용 함수가 즉시 거부해야 한다. 증빙의 매장·행위자·세션·영업일·매장 마감 시각이 요청과 일치해야 한다. PIN 원문이나 클라이언트의 확인 플래그를 받지 않는다. 조회는 원래 영업일의 접수를 페이지 끝까지 읽어 각 주문의 현재 총액만 한 번 합산한다. 준비가 누락되거나 원장 금액이 다르면 결과를 보류한다.

`source`를 추가하면 verified_source(ctx, target, source)가 승인된 독립 출처의 경로·참조·형식·금액을 대조해야 한다. CSV 또는 XLSX에서 정규화된 동일 매장·영업일·마감 시각의 POS 원화 주문 총액만 지원한다. 할인·취소 없는 최초 개정에서만 독립 자료 합계에서 현재 합계를 뺀 차이를 돌려준다. 원본 파일이나 주문 키를 저장하지 않고 주문별 연결을 하지 않는다. 실제 파일 수집·파서, 출처 승인, 세션·PIN 검증기 발급과 실매장 보존·복구 시험은 별도다.

## 검증 범위

[단위 시험](../../packages/business-core/tests/workflows/test_operation_observation.py)은 증빙, 최소 입력, 복구 기록과 제안 기준을 검사한다. [PostgreSQL 시험](../../packages/business-core/tests/workflows/test_operation_observation_db.py)은 관리자가 `./kino db test`로 격리된 kino_test에서 실행한다. 두 매장과 연결 재사용, 재처리·철회·백업 혼선, 주방 타이머와 직원 완료, PIN 및 승인 자료를 대조한다. 테스트 수집과 정적 검사는 실제 DB 실행 결과를 대신하지 않는다.

## 등록된 POS용 선택 라우터

[create_pos_router](../../apps/core-api/src/core_api/rest/pos_operations.py)는 서버가 신뢰하는 Desk가 있을 때만 등록한다. 기본 앱은 계속 비활성이다. 기존 사용자 인증과 기기 세션을 함께 확인하고, 매장·세션이 바뀌면 기존 화면 자료를 버린다. resolve는 등록 POS를 확인하고 active는 만료·철회된 세션을 차단한다. active, lookup, pin은 서버가 검증해 둔 로컬 증빙을 대조하는 함수이며 외부 I/O를 수행하지 않는다.

- GET /v1/stores/{store_id}/desk/orders/{order}는 주문 개정, 티켓 버전, 예약, 미수금, 수금 개정을 함께 읽는다. 투영이 없으면 409를 반환한다. 최초 주문 영수증과 혼합해 합산하지 않는다.
- 같은 경로의 /reservation에 예약 개정과 시간대가 포함된 시각, 알림 분과 취소 여부를 보낸다. 같은 요청은 같은 Idempotency-Key를 재사용한다.
- GET /v1/stores/{store_id}/desk/reservations는 해당 매장에서 주문과 연결된 알림 등록 전 예약을 기한과 주문 ID 순으로 최대 50건 반환한다. more는 이후 항목 존재 여부다. 이미 알림 대기로 넘겼거나 예약을 취소한 건은 제외한다. 목록을 열거나 새로고침할 때만 읽으며, 수정 전에는 선택한 주문을 다시 조회한다.
- GET /reservation은 해당 주문의 매장·주문 ID, 취소 여부, 최신 예약만 반환한다. 예약이 아직 없으면 null이다. 예약 취소 후에는 due가 null이며, released는 발송 대기 등록 여부만 뜻한다. 알림 발송 성공이나 제조 시작으로 해석하지 않는다.
- GET /slips는 등록 POS에서 별도 이력 조회 권한까지 확인한 뒤 사본 종류별 시도 순번·원본 ID·주문 개정·발급 유형과 출력 결과만 반환한다. 권한 함수가 없으면 403이다. 발급·재출력·수금은 실행하지 않는다. [전표 이력](../../packages/business-core/src/restaurant/workflows/slip_history.py)은 원본과 정정본의 재출력만 원본에 연결한다.
- POS 호스트는 조회 및 예약 저장 시 현재 등록 세션 UUID를 X-Kino-Session으로 함께 보낸다. 서버는 기존 인증·쿠키를 그대로 요구하고 헤더가 중복되거나 현재 세션과 다르면 403으로 거절한다. 새 GET 조회 3개는 이 헤더가 없으면 403을 반환한다. 기존 주문 조회와 예약 저장은 헤더가 없는 이전 호출과 호환된다. 다른 매장의 주문 ID로 예약이나 전표를 조회하면 없는 주문과 동일하게 404를 반환한다. 대기 목록의 매장이나 기한이 일치하지 않으면 일부 항목을 임의로 누락하지 않고 조회를 중단한다. 개정 충돌·결과 불명 시 새 명령으로 재시도하지 않고 재조회한다.
- /apply는 점주 승인 또는 수금 확인 서비스가 발급한 참조만 받는다. 참조는 요청 키와 같아야 한다. 검증자는 참조를 다른 명령에 재사용할 수 없고, 매장·사용자·등록 세션·만료와 승인 당시 티켓, 견적 및 개정을 고정한다. 정정·취소도 같은 절차를 따른다. HTTP에 PIN이나 수금 확인 플래그를 보내지 않는다. 응답 유실 시 해당 주문의 최신 개정을 확인한다.
- GET /v1/stores/{store_id}/desk/closing/{day}는 동일 점주·기기 세션과 영업일에 대한 유효 PIN 증빙이 있어야 합계를 반환한다. 외부 정산이나 결제 기능을 실행하지 않는다.

[격리 DB를 이용한 POS 검증](../../apps/core-api/tests/test_pos_operations.py)은 서버가 주입한 합성 승인만 사용한다. 실제 등록 디렉터리와 증빙 발급, 운영 세션 및 자료 연동은 별도 확인한다.

### POS 주문 상세 연결

인증을 마친 HTTPS 호스트에서만 `createApiClient`에 `baseUrl: ""`, `local: true`, 현재 매장·로그인과 `registered: { session, expiresAt, logout }`을 전달한다. 만료 시각은 Unix 밀리초이며 세션 철회·사용자 변경 시 기존 AbortSignal을 중단하고 화면과 클라이언트를 교체한다. 주문 상세에 예약 관리가 표시된다. 전표 이력을 연결한 호스트만 registered에 showSlips를 true로 설정한다. 이 값은 버튼의 표시 여부만 바꾼다. 예약 시각은 한국 시간이며 기본 알림은 30분 전이다. 서버는 `install_store`에 별도 조회 권한 함수 `can_read_slips`가 주입된 경우에만 이력 접근을 허용한다. 연습·공개 데모 및 기본 기기 화면에 로그인이나 권한을 추가하지 않는다.
