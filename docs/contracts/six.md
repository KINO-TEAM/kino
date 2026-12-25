# SIX-01 · POS와 비서가 같은 대상을 가리키는지 확인하기

[여섯 업무](../mvp-six.md)의 조회와 초안에서 쓰는 [Python 계약](../../packages/contracts/src/kino_contracts/six.py)이다. 현석이 확정한 v1을 합성 입력으로 검증한다. HTTP 경로, 생성 타입, MCP 실행 도구, DB, 결제·플랫폼 전송은 바뀌지 않는다.

## 입력과 신뢰 범위

1. POS나 비서가 선택한 `Reference`에는 매장 UUID와 대상 전체, 양의 정수 버전이 있다. 표시 순번이나 대화 속 이름으로 대체하지 않는다.
2. Core는 인증된 세션에서 매장을 가져오고 그 매장 안에서 대상과 현재 버전을 다시 읽는다. `authenticated_store`와 `Evidence`는 서버 전용이다. 클라이언트나 모델이 두 값을 지정하면 안 된다. 권한·조회 범위를 먼저 확인하고 근거가 부족하면 `unavailable`을 쓴다.
3. `compare_reference`는 매장, 확정 근거, 대상, 버전 순으로 비교한다. 결과에는 판정과 사유만 들어간다. 원본 식별자·금액·메모를 오류에 복사하지 않는다.

| 업무 | 대상 구분                  | 현재 버전의 출처                    | 일치해도 추가 확인할 내용                                       |
| ---- | -------------------------- | ----------------------------------- | --------------------------------------------------------------- |
| 주방 | 주문 UUID와 원래 채널      | accepted_order · 접수된 주문        | 주방 완료와 플랫폼 통지 결과는 각각 조회                        |
| 예약 | 주문 UUID와 예약 UUID      | reservation · 예약 변경 차수        | 취소·이미 발송한 작업은 발송 제외                               |
| 가격 | 채널, 메뉴 UUID, 사이즈 키 | catalog · 카탈로그 개정             | 품목별 견적과 사용자 확인. 기존 주문 금액 유지                  |
| 재고 | 영업일과 레시피 버전       | inventory · 집계 개정               | 누락 재료와 추정량 구분                                         |
| 토스 | 직접 주문 UUID와 거래 참조 | direct_order_match · 대조 기록 개정 | 매장 직접 접수와 공통 키를 확인한 경우만 사용. 결제 상태는 별도 |
| 혼잡 | 매장 영업일                | kitchen_board · 관측 개정           | 기능 설정과 최신성 확인 후 제안만 가능                          |

- `matched / same_reference`는 같은 대상과 버전이다. 이 판정으로 쓰기·발송을 실행할 수 없다. 변경 시 Application Service가 권한, 명시적 확인, 입력·버전, 멱등 키와 감사 기록을 다시 검증해야 한다.
- `unknown / unconfirmed`는 재조회가 필요하다. 전표·재출력·팝업은 접수 증거로 사용할 수 없다. 신호에 확정 대상을 붙이거나 다른 업무의 출처를 붙이면 입력 검증이 실패한다.
- `rejected`는 다른 매장(`wrong_store`), 다른 대상(`wrong_target`), 버전 차이(`stale_version`)다. 후보를 자동 교체하지 말고 각각 접근 중단, 대상 재선택, 최신본 재조회로 처리한다.

## 적용과 검증

[결정 기록](../decisions/ADR-026-parallel-development.md)에 따라 현석이 v1을 확정하고 [성근에게 공유](https://github.com/KINO-TEAM/kino/pull/129#issuecomment-8061136189)했다. 추가 회신은 필요 없다. [주문 HTTP 계약](pos-agent-v1.md)을 쓰는 소비자는 선택된 주문의 상세에서 UUID, 원래 채널과 버전을 읽는다. 목록에는 버전이 없으므로 표시 번호나 임의 버전으로 대체하지 않는다.

[합성 예시 6건](../../fixtures/mvp/six.json)의 reference와 서버 근거를 따로 검증한다. expected는 테스트 전용이다. 예시의 예약 UUID와 합성 개정 번호는 실제 저장값으로 사용할 수 없다.

```sh
.venv/bin/python -m pytest -q tests/test_six_contract.py tests/test_mvp_fixtures.py packages/contracts/tests/test_orders.py
```

같은 번호의 다른 주문과 다른 채널은 대상 거부, 버전이 달라진 주문은 버전 거부다. 접수 전 출력과 팝업은 미확인이다. 이 검사는 외부 채널 통지나 실제 MCP 실행을 포함하지 않는다.
