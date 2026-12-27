# BRIDGE-01 · 사본과 장치 시도 대조

[ADR-033 11번](../decisions/ADR-033-store-policies.md)과 [기존 서버 연결](operating-adapters.md)에 따른 선택 경로다. 기본 API와 Electron에서 실행하지 않는다. 인증 수단·발급, 출력 항목, 기종, 전송 방식과 Windows 설치는 승인 전이다. 전표 본문과 수금 정보는 이 계약에 없다.

## 사본 하나를 식별하는 방법

[Python 계약](../../packages/contracts/src/kino_contracts/bridge.py)이 정본이다. `./kino contracts`로 [OpenAPI 구성 요소](../../packages/contracts/openapi.json)와 [TypeScript](../../packages/api-client/schema.ts)를 만든다. 새 HTTP 경로는 없다. 모든 식별자는 UUID다. 요청의 매장과 기기는 인증된 범위와 대조할 때만 쓴다.

| 계약                 | 필수 값과 의미                                                                                                                   |
| -------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `BridgeRegistration` | `store_id`, `device_id`, `action`. 이미 검증된 등록 세대를 `register` 또는 `revoke`한다. 철회된 UUID는 재사용하지 않는다.        |
| `BridgeCopy`         | 매장·기기와 `copy_id`. 발급 이력의 사본 UUID다. 고객·주방·배달용, 정정본·재발급본은 각각 다른 사본이다.                          |
| `BridgeQueueItem`    | 사본과 `status`. 미착수는 `queued`, 기기 철회 뒤 보류는 `held`다. 시도 ID가 없다.                                                |
| `BridgeAttempt`      | 사본과 `attempt_id`. 서버가 전송 전에 한 번 기록한다. 릴레이 신호 키와 장치 시도를 구별한다.                                     |
| `BridgeResult`       | 매장·기기·사본·시도와 `status`. 시작 후 미확인 `unknown`, 처리 중 `waiting`, 출력 확인 `printed`, 실패 확인 `failed`를 구분한다. |

## 서버와 독립 장치 연결

[BridgeService](../../packages/business-core/src/restaurant/workflows/operation_bridge.py)는 승인된 [운영 저널](../architecture/domain-storage.md)의 매장 잠금과 감사 기록을 사용한다. 기존 선택 스키마와 역할 검토가 선행돼야 한다. 추가 DDL, 자격 증명이나 권한 부여는 없다.

```python
from core_api.bridge import BridgeChannel, BridgeService
from restaurant.workflows.relay import Relay

channel = BridgeChannel(submit_on_verified_channel, inspect_on_verified_channel)
bridge = BridgeService(operations, allow=authorize_locally, exchange=channel)
bridge.registration(verified_registration)
bridge.enqueue(approved_copy)
for route in bridge.routes():
    Relay(operations, route).poll()
progress = bridge.progress(approved_copy.copy_id)
```

- 서버는 로그인한 매장의 `Operations`와 검증된 기기별 채널을 구성한다. `allow(ctx, action, subject)`는 서버가 확인한 행위자·매장·기기·사본별 권한과 현재 승인을 로컬에서 판정한다. 정확히 `True`일 때만 허용한다. 등록·철회는 `STORE_SETTINGS` 권한도 필요하다. `bridge.progress`는 철회 뒤에도 이력을 대조할 권한이 있는 운영자용이다.
- `allow`, `exchange`, `Operations.can_issue` 중 하나라도 없으면 릴레이 경로가 없다. `Operations.issue`로 발급한 사본을 승인된 기기에 명시적으로 배정한 뒤 소비한다. 배정 전에 릴레이가 신호를 소비하면 수동 대조가 필요하다. 자동 재발행하지 않는다.
- `StoreAdapters`가 `receipt.print` 대상을 최초 등록 세대에 고정한다. 이어서 사본별 시도와 `unknown`을 저장하고 거래를 닫은 뒤 채널을 호출한다. 두 채널 함수는 매장 UUID, 등록 세대 UUID, 시도 JSON 바이트를 받아 결과 JSON 바이트를 돌려준다. 같은 인증 경로에서 유한한 제한 시간을 적용하고 독립 재시도는 끈다.
- [장치 모듈](../../apps/kino-bridge/kino_bridge.py)은 별도 Python 프로세스에서 `kino_contracts`와 함께 로드한다. 인증된 호스트가 아래 함수를 연결한다. 장치에 서버 객체, DB 연결이나 DB 설정을 전달하지 않는다.

```python
from kino_bridge import BridgeDevice

device = BridgeDevice(store_id, device_id, claim_over_verified_channel, submit_copy, inspect_copy)
reply = device.handle_json(request, lookup=False)
```

전송은 `lookup=False`, 대조는 `lookup=True`로 별도 처리한다. 호스트의 `claim_over_verified_channel(attempt, lookup)`은 매번 인증된 기기 문맥으로 서버의 `bridge.claim`을 호출한다. 전송은 최초 선점만 허용하고 대조는 선점한 시도에서만 허용한다. 응답을 캐시하거나 로컬에서 승인을 대신하지 않는다. 장치 함수에는 사본 UUID만 전달하고 동일한 UUID와 결과 상태 쌍을 받는다. 기기 응답 유실, 잘못된 사본, 불명 상태는 출력 증거로 쓰지 않는다.

## 실패와 중단

- 네 식별자 중 하나라도 다르거나 인증·배정이 바뀌면 결과를 반영하지 않는다. 동일 보고는 추가 기록 없이 끝내고, 확정한 결과와 다른 보고는 거절한다. 중복 JSON 키와 계약 외 필드도 거부한다. 원문·장치 오류를 로그에 남기지 않는다.
- `printed`만 기존 릴레이의 `confirmed`가 된다. 미확인은 같은 시도로 조회하고 확인되지 않으면 수동 대조한다. 조회할 때까지 장치가 선점하지 않은 시도는 닫아 뒤늦게 도착한 첫 요청도 차단한다. 출력 결과가 원래 발급 상태, 주문 총액, 수금을 변경하지 않는다.
- 철회 후 아직 대상이 고정되지 않은 보류 사본만 `bridge.transfer` 승인과 명시적 배정으로 옮길 수 있다. 최초 대상 고정 뒤 중단된 경우에도 새 기기로 자동 전송하지 않는다. 중단할 때는 소비와 장치 진입을 끄고 발급 이력·대상·시도·결과를 보존한다.
- [합성 연결 검사](../../apps/core-api/tests/test_bridge_device.py)와 [독립 프로세스·금지 의존성 검사](../../tests/test_bridge_boundary.py)는 실기 검증을 대체하지 않는다. [하네스](../../harness/check.py)는 Python 직접 참조와 프로젝트 의존성 선언을 검사한다. OS 권한 격리, PostgreSQL 동시성·복구, 실제 인증·인쇄는 별도 검증 대상이다.

실시간 소비자가 있을 때는 BridgeService.issue로 발급과 기기 배정을 한 거래로 처리한다. 기기 미등록 또는 권한 거부 시 발급과 신호를 모두 되돌린다. 기존 발급과 나중 배정 사이에 소비자가 먼저 사본을 읽을 수 있으므로 두 호출을 나눠 사용하지 않는다. 한 번 배정된 사본을 다른 기기로 바꿔 같은 키로 발급할 수 없다.
