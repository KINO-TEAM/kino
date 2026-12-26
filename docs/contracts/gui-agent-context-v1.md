# GUI와 Agent Host 사이의 Context 계약 v1

[ADR-028](../decisions/ADR-028-cloud-host.md)에서 배치와 통신 방향을 확정했다. WIRE-01은 아래 메시지를 합성 검증용 v1.0으로 고정한다. 현재 제품에 열린 API가 아니다. [기존 주문 API](pos-agent-v1.md)와 [SIX-01 참조 계약](six.md)은 유지한다.

## WIRE-01 사용법

[Python 정본](../../packages/contracts/src/kino_contracts/wire.py)의 `WireFrame.model_validate_json(data).root`로 수신하고 [생성 타입](../../packages/api-client/schema.ts)의 `components["schemas"]["WireFrame"]`을 `type`으로 분기한다. [합성 입력](../../fixtures/mvp/wire.json)은 개별 프레임 모음이다. JSON 배열 순서는 통신 순서와 무관하다. 생성 타입만으로 런타임 검증을 대신할 수 없다.

- 합성 질문·답변·조각은 정본에 열거한 문구만 허용한다. 원문 정제기를 제공하지 않는다. 거부 시 입력이나 검증 예외 전문을 기록하지 않는다. WireFrame은 x-kino-proposal로 표시한다. 자유 문장 지원은 별도 계약 검토 후 schema_version을 올리고 기존 1.0 소비자를 분리한다.
- 저장 주문 편집은 order와 edit, 신규는 draft와 new, 대상 없음은 entity와 task 모두 null이다. UUID는 소문자 하이픈 표기, 창·시트·임시 줄 키는 win_, sheet_, line_ 뒤 숫자 1~12자리다. 시각은 Z로 끝나는 UTC만 받는다.
- dirty는 changed_fields가 비어 있지 않을 때만 참이다. 견적 요청 fields는 menu_id·options·quantity 세 필드를 각각 한 번씩 포함해야 한다. 부분 요청은 거절한다. 추가 조회 성공은 ok와 견적 줄 1~100개, 각 줄에 메뉴 UUID·중복 없는 옵션 최대 32개(각 option_id와 quantity 1~10)·수량 1~999를 담는다. 이 한도는 합성 전송용이다. 후속 Host는 응답이 요청한 필드와 일치하는지 검사한다. 활성 surface는 visible에 포함한다. visible·capabilities·changed_fields·fields는 중복 없이 보낸다. 동작 요청의 sheet_id와 draft_revision은 질문 시점의 원본 시트와 대조하며 시트가 없으면 둘 다 null이다. 동작 대상은 버전이 확정된 저장 주문 참조로 한정한다. succeeded와 ok는 함께만 허용한다.
- Host와 GUI는 세션·창·세대·개정·버전·기한을 다시 확인한다. 프레임 검증만으로 권한이나 실행 성공을 보장하지 않는다. 수신자는 실패 시 동작을 실행하지 않는다. 재연결, 중복 제거, 31번째 행동의 로컬 퇴출과 잠금 후 응답 폐기는 후속 검증 대상이다.
- `./kino contracts` 후 `.venv/bin/python -m pytest packages/contracts/tests/test_wire.py`로 Python과 생성 TS에 같은 예시를 대조한다. G1은 42번 편집·43번 알림·직접 전환·복귀 시 표본의 세대와 거절 상태를, G2는 두 초안의 분리와 10건·300초 경계를 검사한다.

## 통신 책임

1. 매장 기기는 인증된 세션으로 실시간 게이트웨이에 WSS 연결을 연다. 서버가 세션에서 매장·기기·권한을 결정한다. 본문이나 모델이 보낸 매장·권한은 사용하지 않는다. 공용 계정에서 개인을 추정하지 않는다.
2. GUI는 비서 전송 직전 활성 업무 창과 선택·초안을 함께 읽는다. Host는 이 시점의 맥락을 고정한다. 모델에는 업무에 필요한 값과 요청 안에서만 유효한 대상 별칭을 준다. MCP 조회 전후에 Core에서 매장·대상·버전을 검증한다.
3. 주문·메뉴·수금 거래는 Core REST 경로와 기존 멱등 키·버전·승인을 사용한다. 비서는 내부 MCP를 통해 같은 업무 서비스를 호출한다. 비서 스트림·화면 요청으로 결제나 가격 변경을 승인하지 않는다.
4. 상세 화면 맥락은 질문과 추가 조회에만 전송한다. [ADR-030의 세 경로](../architecture/gui-observation.md)에 따라 주요 업무 변화는 커밋 직후 알림으로, 선별 분석 자료는 별도 비동기 경로로 전달한다. 분석 자료를 질문 프레임에 덧붙이지 않는다. 클릭마다 서버·LLM을 호출하지 않는다. 화면에 보일 수 있는 정보와 모델에 전달할 수 있는 정보를 구분한다. [일곱 맥락](../architecture/agent-context.md)의 시간·매장 상태·대화·기억은 GUI가 대신 확정하지 않는다.

### Core와 Host의 신원 위임 초안

실시간 게이트웨이는 Core API 안의 논리적 WSS 접점이다. WIRE-03은 아래 흐름을 대역으로 검증한다. WIRE-04 착수와 운영 MCP 연결 전에 Core 계약 검토에서 기기 인증, 서비스 인증, 위임 수단과 만료·철회 조건을 승인받는다.

- 기기는 인증된 HTTPS 세션으로 짧은 수명의 일회용 접속권을 발급받아 WSS 첫 인증 프레임에서 제출한다. URL과 로그에 넣지 않는다. Core는 세션·기기·Origin을 확인하고 원자적으로 한 번만 소비한다. 인증 전에는 구독·질문을 받지 않고 실패·시간 초과 시 닫는다.
- Core는 상호 인증된 내부 채널로 Host에 요청과 불투명한 위임 참조를 전달한다. Core에서 세션·매장·기기·허용 도구·대상 범위·요청 ID·수신 서비스와 만료를 묶는다. 사용자 자격 증명을 전달하지 않는다. 참조는 모델 입력·도구 인자·로그에서 제외한다.
- Host의 MCP Client는 별도 서비스 신원과 위임 참조를 전송 계층에서 제시한다. Core는 호출마다 발급 대상·요청·유효기간·취소·현재 세션 권한과 실제 대상의 매장 소속을 재검증한다. 권한 변경·재접속 시 이전 참조를 거부한다. 민감한 변경은 별도 점주 확인이 필요하다.

## 메시지와 식별자

[ADR-013](../decisions/ADR-013-python-api-contracts.md)에 따라 Pydantic을 정본으로 삼고 판별 가능한 메시지 유형으로 TypeScript를 생성한다. 알 수 없는 버전·유형·필드, 잘못된 UUID·시간대, 음수 세대, 지나치게 큰 입력은 거절한다. 시간은 UTC RFC 3339, 영업일은 Core 기준이다.

WIRE-01에서는 [기존 생성 경로](../../packages/contracts/src/kino_contracts/schema.py)의 `openapi_document()`에 양방향 프레임 모델을 명시적으로 등록한다. Pydantic에서 OpenAPI 3.1 `components.schemas`를 만들고 `./kino contracts`로 `packages/contracts/openapi.json`과 `packages/api-client/schema.ts`를 함께 생성한다. WebSocket을 HTTP 경로로 노출하지 않는다. 두 번 생성한 결과가 동일한지, 기존 HTTP 타입이 유지되는지 확인하고 수기 편집을 금지한다.

- 모든 프레임에 `schema_version`, `type`, `message_id`(전송 메시지 UUID), `payload`가 있다. 재전달은 같은 ID를 유지한다. 같은 ID에 다른 내용이 오면 거부한다.
- 같은 세션·매장·기기·요청에서 동일한 질문 메시지를 다시 받으면 권한과 창의 유효성을 확인한 뒤 진행 중인 처리나 완료 결과를 재사용한다. 중복 검사는 모델 호출 전에 원자적으로 처리한다. 취소·만료·처리 여부 불명 시 자동 재호출하지 않고 새 질문을 요청한다.
- 질의 계열에는 `request_id`(질문 UUID), `conversation_id`(대화 UUID), `window_id`(업무 창), `focus_epoch`(업무 대상 변경 세대)를 추가한다. 이 조합을 응답까지 유지한다. 서버는 인증 세션·기기와 묶어 검증한다. 거래 멱등 키와 별개다.
- 선택 없음은 null, 정보 부족은 `partial`, 아직 관측하지 못한 상태는 `unknown`이다. 미확인 주문량을 0으로 답하지 않는다.

### ContextSnapshot · GUI에서 Host로

```json
{
  "schema_version": "1.0",
  "type": "agent.query",
  "message_id": "00000000-0000-4000-8000-000000000001",
  "request_id": "00000000-0000-4000-8000-000000000002",
  "conversation_id": "00000000-0000-4000-8000-000000000003",
  "window_id": "win_02",
  "focus_epoch": 17,
  "payload": {
    "message": "이거 한 판 더 추가하면 얼마야?",
    "captured_at": "2026-12-25T09:30:00Z",
    "completeness": "complete",
    "window": { "surface": "order_editor", "visible": ["order_editor", "order_ledger"] },
    "entity": {
      "type": "order",
      "id": "00000000-0000-4000-8000-000000000042",
      "version": 3,
      "selected_item_id": "00000000-0000-4000-8000-000000000004"
    },
    "task": {
      "mode": "edit",
      "sheet_id": "sheet_02",
      "draft_revision": 5,
      "dirty": true,
      "changed_fields": ["quantity"]
    },
    "recent_actions": [{ "event": "order_item.selected", "seconds_ago": 3 }],
    "device": { "type": "pos", "capabilities": ["open_order_window", "highlight_item"] }
  }
}
```

- 활성 창은 마지막으로 직접 선택한 업무 창이다. 비서창과 자동 알림은 대상을 바꾸지 않는다. 창 닫기·선택 변경 시 이전 참조를 무효화한다. 후보가 모호하면 한 가지를 묻는다. 숨은 창, 배경 첫 행, 마우스 위치로 대상을 추정하지 않는다.
- 저장 주문은 UUID를 사용한다. 목록에 버전이 없으면 상세 조회 전까지 null이다. 신규 초안은 `entity.type=draft`와 임시 줄 키를 사용하며 저장 주문 UUID·버전을 만들지 않는다. 수정 중인 주문은 원본 버전과 초안 개정을 모두 유지한다.
- 최근 행동은 매장·기기·세션별 메모리에서 5분 이내 최신 30건까지 보관한다. 질문별 recent_actions는 같은 업무의 관련 항목 최대 10개로 제한한다. 각 원소는 event와 seconds_ago 두 필드만 가진다. event는 ASCII 32바이트 이내의 order_item.selected, order.selected, draft.created, task.interrupted, task.resumed, draft.saved만 허용한다. seconds_ago는 0~300의 정수다. 초과·원문·다른 필드는 거절한다. 로컬 이력의 만료와 주문서 수명은 독립적이다. 기기 기능은 표시 가능성의 힌트다. 원문 질문에 고객 정보가 섞이면 허용 필드로 정제하고, 분리할 수 없으면 로컬 입력을 안내한다. 주소·전화·메모 원문, 결제 정보, PIN, 토큰, 화면 캡처·키 입력 이력은 전송·로그·학습에서 제외한다.

### 추가 맥락, 응답과 실행 결과

| 메시지                             | 방향        | payload와 처리 조건                                                                                                                                                          |
| ---------------------------------- | ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `context.request`                  | Host → GUI  | `context_id`, `sheet_id`, `draft_revision`, `fields`, `expires_at`. 저장 전 견적에 필요한 메뉴·옵션 참조와 수량만 허용한다.                                                  |
| `context.response`                 | GUI → Host  | 같은 `context_id`·초안·개정, `status`와 허용한 `values`. 불일치·권한 철회·만료는 `stale/denied/expired`와 빈 값으로 종료한다.                                                |
| `agent.delta`                      | Host → GUI  | `seq`와 `text`. 질문별 1부터 증가한다. 중복은 버리고 누락 시 최종 응답을 기다린다. 스트림 조각을 명령으로 실행하지 않는다.                                                   |
| `agent.completed`                  | Host → GUI  | AgentResponse. `response_type`은 answer, clarification, proposal, action, error 중 하나다. 전체 `message`, 확인한 근거와 시각, 필요한 경우 오류 코드나 동작 참조를 포함한다. |
| `agent.cancel`                     | GUI → Host  | 질문을 중단한다. 이미 확정된 업무는 취소되지 않는다. 응답 전환·종료 시 대기 중인 추가 조회도 폐기한다.                                                                       |
| `action.request`                   | Host → GUI  | `action_id`, `name`, `target`, `expires_at`과 원본 버전·초안 개정. 최종 action 응답이 가리킨 동작만 한 번 처리한다. 허용 목록은 창 열기·항목 강조·알림 표시다.               |
| `action.result`                    | GUI → Host  | ActionResult. `action_id`, `status`(succeeded, failed, rejected, expired, unknown), 결과 코드. 실행을 확인하기 전에는 성공으로 답하지 않는다.                                |
| `order.changed`, `kitchen.changed` | 서버 → 기기 | 질문과 무관한 알림. `event_id`, `entity_id`, `version`, `occurred_at`만으로 최신 조회를 유도한다.                                                                            |
| `notification`                     | 서버 → 기기 | 승인된 알림 종류·참조·만료만 보낸다. 연결된 화면에서의 표시와 휴대폰 백그라운드 푸시 수신은 별도다.                                                                          |

호스트가 정한 응답 예시의 payload다. GUI는 action 응답만으로 실행하지 않고, 같은 질문의 별도 요청과 연결한다.

```json
{
  "response_type": "action",
  "message": "43번 주문을 열게요.",
  "action_id": "00000000-0000-4000-8000-000000000043",
  "as_of": "2026-12-25T09:30:01Z",
  "basis": "latest_accepted"
}
```

동일한 동작 ID로 재수신하면 실행 결과를 재사용한다. 기기·창·세대·선택 버전이 달라지면 늦은 응답과 동작을 폐기한다. 창을 여는 동작 자체가 세대를 바꾼 경우 결과는 원래 요청에만 귀속한다. 연결을 잃으면 미완료 동작을 자동 재생하지 않는다. 취소·품절·금액·인쇄 등 외부 효과는 GUI Action 범위 밖이다.

## 연결과 복구

- TLS와 허용 Origin, 기기·세션 인증을 확인한다. 매장별 연결과 구독 권한을 분리한다. 인증 만료·로그아웃·매장 전환 시 기존 구독과 미해결 참조를 폐기한다. 로그에 원문·자격 증명을 기록하지 않는다.
- 연결 상태는 연결 중 → 동기화 중 → 준비 → 단절로 구분한다. 생존 확인과 무작위 지연을 섞은 지수 백오프로 재접속한다. 첫 연결과 복구 때 구독을 먼저 연 뒤 알림을 잠시 모으고, 권한을 확인해 최신 목록 모든 페이지를 읽고 버전을 대조한다. 복구 중 변경·누락·버퍼 초과 시 다시 읽는다. 조회 실패는 마지막 성공 시각과 미확인 표시를 남긴다.
- Worker가 커밋한 Outbox만 소비한다. 매장·소비자·이벤트 ID로 중복 효과를 막고 업무 갱신과 처리 기록을 같은 트랜잭션에 둔다. 같은 사건 재수신·역순은 버전으로 확인한다. DB 거래를 잡고 네트워크를 기다리지 않는다. 전송 실패·미확인은 대조 후 재개한다. Redis Pub/Sub만으로 복구하지 않는다.
- 연결이 끊겨도 Core가 정상이면 수동 REST와 새로고침을 유지한다. Core도 중단되면 [기존 POS 복귀 기준](../architecture/security-reliability.md)을 따른다. 비서 장애와 실제 접수 실패를 분리한다.

## 함께 검증할 사례

1. 42번 창에 43번 알림이 와도 ‘이 주문’은 42번, ‘방금 받은 주문’은 질문 시점까지 확정된 43번이다. 누락 시 범위를 표시하고 번호만으로 날짜가 모호하면 영업일을 묻는다.
2. 전화 초안 A의 5번째 개정 견적 중 6번째로 바뀌거나 다른 창 B로 이동하면 이전 답은 반영되지 않는다. 두 기기가 같은 계정을 사용해도 서로의 선택·응답을 받지 않는다.
3. 중복 접수 알림 3회, 역순, 재시작, 단절 중 취소를 거쳐 주방 티켓과 Core가 일치한다. WSS 중단 중에도 수동 조회·접수는 독립적으로 가능하다.
4. 허용하지 않은 필드·다른 매장 참조·조작된 기기 기능·만료 동작·원문 메모를 거절한다. 모델 호출, 외부 쓰기, 인쇄 없이 합성 대역에서 먼저 확인한다.

### 합성 창의 재연결과 세션 교체

- 같은 주문 작성창에서 저장을 여러 번 요청하면 마지막 요청만 초안을 주문에 연결한다. 이전 성공은 동일 세션의 장부와 대기창 재조회만 유도한다. 다른 창이 포커스를 얻어도 원래 창의 개정과 세션이 유효할 때만 연결한다.
- 장부와 대기창은 통지 번호 이상인 서버 재조회 결과를 주문별로 한 번씩 표시한다. 세션 잠금·교체 후에는 기존 구독을 폐기하고 재구독한다. 재조회 중 권한을 잃으면 화면에 반영하지 않는다.
- 주방은 같은 매장·세션에서 연결 객체가 바뀌어도 직전 정상 조회만 기억하고 이전 연결의 미검증 통지는 버린다. 대조 실패 시 다음 조회의 하한은 검증된 개정만 쓴다. 현재 합성 타이머는 한 세션에 한 이행 회차만 가정한다. 이전 개정, 같은 개정의 상충하는 주문, 조리 상태 역행, 직원 완료 철회, 미정 타이머 값은 미확인으로 남기고 새 조회를 기다린다.

검증 위치는 웹의 `orderWindows.test.ts`와 `kitchenRecovery.test.tsx`다. 실제 기기 인증, 외부 전송, Windows 창 연동과 공유 계약 확정은 별도다.
