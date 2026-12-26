# Core 업무 근거 조회 계약 초안

[GUI와 Host v1](gui-agent-context-v1.md) · [여섯 업무 참조 v1](six.md) · [저장 책임](../architecture/domain-storage.md) · [이벤트](../architecture/domain-events.md)

**FACT-01 설계안** · 질문이 가리키는 주문과 실제로 확인된 업무 상태를 분리한다. 아래 `domain-evidence.v1`은 합성 시험용 이름이다. 아직 공개 API나 MCP Tool로 등록되지 않았다. 이 문서는 [WireFrame](../../packages/contracts/src/kino_contracts/wire.py)의 질문 열거형, 견적 전용 `ContextRequest`, [SIX Reference](../../packages/contracts/src/kino_contracts/six.py)의 대상 집합을 바꾸지 않는다.

## 질문 한 건의 경로

1. GUI가 질문 순간의 창·선택 대상·시트 개정과 허용 행동 요약을 고정한다. 마우스 이동·모든 키 입력·화면 원본은 보내지 않는다. 화면 선택은 대상을 찾는 단서다.
2. 성근의 클라우드 Agent Host가 질문과 화면을 조합한다. “이 주문”은 질문 당시 선택한 저장 주문, “방금 받은 주문”은 서버가 확인한 최신 접수다. 팝업·재출력·업데이트 시각으로 최신 접수를 바꾸지 않는다. 순서 근거가 없거나 후보가 여럿이면 확인 질문을 한다. 초안은 소유 창의 견적 경로에 남긴다.
3. Host의 MCP Client가 허용된 조회를 요청한다. MCP Server와 REST는 같은 Core 조회 서비스를 사용한다. 신원 위임과 사용 권한은 매 요청 재검사한다. Agent는 운영 DB에 접속하지 않는다. FACT-01은 이 경로의 합성 입출력만 제공한다.
4. Core는 요청한 영역만 공개 조회로 조립한다. 한 DB 안에서는 같은 읽기 스냅샷을 사용한다. 지연 반영본은 주문 개정과 원천 버전을 대조한다. 충돌하면 새로 한 번 조회하고 여전히 다르면 해당 근거를 보류한다. 다음 행동은 별도 명령으로 권한·현재 개정·금액·승인을 다시 확인한다.
5. Host는 근거가 있는 내용만 요약한다. GUI는 세션·창·선택 세대·시트 개정·응답 기한을 다시 비교한다. 바뀐 창에는 늦은 응답이나 제안을 적용하지 않는다. 단절 후에는 REST 재조회로 복구한다.

## 입력과 결과

| 항목      | 계약과 제한                                                                                                                                                                                                                                                                                                                                                                        |
| --------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 공통      | `schema`는 `domain-evidence.v1`, `request_id`는 질문별 UUID. 전달 인증의 매장·행위자·권한·만료를 서버가 결정한다. 모델이 보낸 매장·역할을 신뢰하지 않는다.                                                                                                                                                                                                                         |
| 대상      | `target.kind`는 `selected` 또는 `latest_accepted`. 전자는 주문 UUID와 선택 시점의 양수 `expected_revision`이 필요하다. 후자는 `target.acceptance_ref`만 받는다. 두 형식의 필드를 섞지 않는다.                                                                                                                                                                                      |
| 조회 범위 | `include`는 order, kitchen, collection, handoff, reservation, notice 중 중복 없는 1~6개다. 주문 한 건으로 한정한다. 허용되지 않은 필드·버전·대량 조회는 거부한다.                                                                                                                                                                                                                  |
| 응답      | `outcome`은 ok, partial, clarify, stale, unavailable, denied 중 하나다. 조회 성공 시 서버가 확정한 `order_id`, `order_revision`, `as_of`와 `facts`를 반환한다. 모든 시각은 UTC다.                                                                                                                                                                                                  |
| 근거      | 각 근거는 `domain, source, source_version, order_revision, observed_at, basis, value`를 갖는다. `reason`은 unknown과 not_applicable에서만 필수이며 그 외에는 생략한다. 출처와 값은 도메인별 허용 목록으로 닫는다. 서로 다른 출처의 버전을 숫자만으로 비교하지 않는다.                                                                                                              |
| 확실성    | `basis`는 confirmed, calculated, estimated, unknown, not_applicable 중 하나다. 뒤 두 값은 `value=null`과 이유 코드를 주고 출처 버전·관측 시각이 없으면 null로 둔다. 누락을 미수·0원·전송 실패로 해석하지 않는다.                                                                                                                                                                   |
| 오류      | selected의 미존재 UUID·타 매장 UUID·권한 철회는 모두 denied다. 같은 요청 식별자라면 전송 상태와 본문·오류 코드가 동일해야 한다. 다른 매장의 존재 여부는 조회하지 않는다. 대상 지정 전 후보가 모호할 때만 clarify, 기대 개정 충돌 시 stale, 조회 실패 시 unavailable이다. 이 네 결과에 업무 본문을 붙이지 않는다. 일부만 미확인이면 partial로 확인된 근거와 미확인 이유를 구분한다. |

`reason`은 unknown일 때 `no_staff_confirmation`, `source_unavailable`, `revision_lag`, `unconfirmed_delivery` 중 하나다. not_applicable일 때는 `not_required`만 허용한다. 새 값은 계약 검토를 거친다.

`latest_accepted` 예시의 대상은 `{"kind":"latest_accepted","acceptance_ref":"00000000-0000-4000-8000-000000000043"}`이다. `acceptance_ref`는 Core가 발급해 신뢰된 호출부가 전달하는 불투명 UUID다. 주문 ID나 시각이 아니다. 질문 수신 시 인증된 매장·세션·요청과 그때 확인한 최신 접수의 UUID·개정을 기준점에 묶는다. 대기 중 다음 주문이 들어와도 같은 질문은 다시 선택하지 않는다. 다른 매장·세션·요청의 참조와 미존재 참조는 denied다. 만료는 stale, 순서를 입증하지 못해 기준점을 발급할 수 없으면 unavailable로 끝낸다. 클라이언트 시각이나 UUID 정렬을 근거로 삼지 않는다. FACT-01은 합성 기준점만 사용하고 실제 발급 경로는 WIRE-04에서 검토한다.

매장·세션·기기·요청·선택은 서버 측 요청 문맥에서 묶는다. 인증 토큰, 고객 주소·전화·메모, 자유 입력 원문, 결제 증빙 원문은 근거와 추적에 남기지 않는다. Redis를 쓰더라도 동일 매장·세션·대상·버전에 한정한 단기 참조만 두며 기한과 권한을 넘기지 않는다. 영구 학습 저장은 TRACE-02의 D09 검토와 별도다.

## 주문 42번에 대한 합성 예시

42번을 편집하는 중 43번 알림이 도착했다. 42번의 준비 통지는 확인됐지만 직원 완료 입력은 없다. 전송 성공과 실제 완료를 구분한다. 시간과 UUID는 합성값이다.

```json
{
  "schema": "domain-evidence.v1",
  "request_id": "00000000-0000-4000-8000-000000000001",
  "target": {
    "kind": "selected",
    "order_id": "00000000-0000-4000-8000-000000000042",
    "expected_revision": 3
  },
  "include": ["kitchen", "notice"]
}
```

```json
{
  "schema": "domain-evidence.v1",
  "request_id": "00000000-0000-4000-8000-000000000001",
  "outcome": "partial",
  "order_id": "00000000-0000-4000-8000-000000000042",
  "order_revision": 3,
  "as_of": "2026-12-26T09:06:10Z",
  "facts": [
    {
      "domain": "kitchen",
      "source": "ticket",
      "source_version": 7,
      "order_revision": 3,
      "observed_at": "2026-12-26T09:06:10Z",
      "basis": "unknown",
      "value": null,
      "reason": "no_staff_confirmation"
    },
    {
      "domain": "notice",
      "source": "ready_delivery",
      "source_version": 2,
      "order_revision": 3,
      "observed_at": "2026-12-26T09:06:04Z",
      "basis": "confirmed",
      "value": "received"
    }
  ]
}
```

기대 답변은 “42번은 준비 알림이 전달됐어요. 주방에서 실제 완료 버튼을 누른 기록은 없어요.”다. 답변 문구를 기존 합성 WIRE에 임의로 넣지 않는다.

## 인계 검사

| 입력                                      | 판정                                                                                                      |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| 42번 선택과 43번 새 접수                  | selected는 42, latest_accepted는 기준점에 포함된 43. 43번이 질문 뒤에 접수됐다면 제외한다.                |
| 같은 주문의 개정 3과 티켓이 참조한 개정 2 | 다시 읽어도 다르면 partial과 지연 사유. 오래된 티켓으로 실행하지 않는다.                                  |
| 주문액 2만 원과 직접 수금 5천 원          | 같은 개정의 확인 원장이면 미수 1만 5천 원을 calculated로 제공한다. 앱 선결제와 원장 조회 실패는 구별한다. |
| 포장 주문에 배차 질문, 예약 미연결        | 해당 없는 인계 경로와 예약 미확인을 구분한다. 가게배달 배차 응답 유실은 기사 미배정으로 단정하지 않는다.  |
| 시트 변경·세션 철회·타 매장·늦은 응답     | 결과 적용과 후속 실행 0건. 타 매장과 미존재 UUID의 응답은 요청 ID를 제외하고 동일하다.                    |

FACT-01은 합성 제공자를 주입해 근거를 조립하는 순수 함수부터 검증한다. WIRE-04는 해당 함수를 Core 공개 조회 서비스에서 권한·기한 검사와 연결한다. 아직 연결되지 않은 원천은 미확인으로 남기며 시험 대역을 운영에서 대신 쓰지 않는다. SIX-02는 실제 연결한 원천만 대조한다.

현석은 Python 모델·생성 타입·허용 및 거부 예시·검증 명령을 계약 PR에 남긴다. 성근의 CTX-02·WIRE-03은 기존 합성 계약으로 독립 진행한다. 실제 Host 조회는 TOOLS-02와 인증·위임 검토 이후에만 연결한다. 호환되지 않는 변경은 새 계약 버전과 소비자 이행 검토를 거친다.
