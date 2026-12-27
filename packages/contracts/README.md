# 메뉴·옵션 HTTP 계약

## 공통 계약 생성과 검증

[ADR-013](../../docs/decisions/ADR-013-python-api-contracts.md)에 따라 Python 모델을 [등록 목록](src/kino_contracts/schema.py)에 추가한 뒤 저장소 루트에서 `./kino contracts`를 실행한다. [OpenAPI](openapi.json)와 [TypeScript](../api-client/schema.ts)를 함께 커밋한다. 두 파일의 직접 수정은 다음 생성에서 사라진다.

- `./kino check`는 모델에서 생성할 두 파일을 바이트 단위로 대조하고 TypeScript 소비 예를 검사한다. CI는 한 번 더 생성해 Git 차이가 없는지 확인한다.
- Money, PageQuery, Problem과 메뉴·옵션·주문 요청 및 응답을 생성한다. 명세의 paths는 비어 있다. 실제 제공하는 경로는 Core 서버의 `/openapi.json`을 확인한다. POS는 생성 타입을 사용한다.
- 연습 화면에서 제안한 모델과 필드에는 OpenAPI의 `x-kino-proposal: true`와 생성 타입의 설명을 붙인다. 타입이 있어도 Core에서 제공하기 전에는 실제 요청에 사용하지 않는다. [타입 검사 예](../api-client/catalog-orders.test.ts)는 필수 수량 누락, 가격 주입과 생성 응답의 연락처 접근이 컴파일 단계에서 거부되는지 확인한다.
- Core는 단일 UUID 형식의 X-Correlation-Id를 받아 응답 헤더와 Problem 본문에 같은 UUID를 쓴다. 그 밖에는 새 UUID를 발급한다. 인증 오류의 Bearer와 메서드 오류의 Allow 헤더를 유지한다. 검증 입력과 예외 원문을 응답에 넣지 않는다. 상태 확인은 기존 status 응답을 유지한다.
- 생성기는 루트의 openapi-typescript와 호환되는 TypeScript 5를 쓴다. 웹 앱의 TypeScript 7은 그대로 사용한다.

[Python 모델](src/kino_contracts/catalog.py)을 [메뉴·주문 초안](../../docs/contracts/menu-orders-v1-draft.md)과 POS의 [공통 타입](../../apps/web/src/shared/api/types.ts), [클라이언트](../../apps/web/src/shared/api/client.ts), [연습 서버](../../apps/web/src/shared/api/mock/server.ts)에 대조했다.

[ADR-013](../../docs/decisions/ADR-013-python-api-contracts.md)과 [D08 결정](../../docs/decisions/open-questions.md)에 따라 Python 모델을 계약 정본으로 관리한다. 공통 생성 경로와 CI는 기반 PR 4에서 연결했다. POS-01에서 웹과 연습 서버에 생성 타입을 연결했다.

## Core에서 지원하는 경로

[CAT-03·PRICE-01 가격·품절 변경](../../docs/contracts/catalog-changes.md)은 서버 검증기를 주입해야 등록되는 별도 POST 경로다. 견적의 매장과 개정은 서버 현재값 대조에만 사용한다. 기존 제한 역할에는 수정 권한이 없어 반영이 차단된다.

CAT-02는 메뉴 분류·옵션 그룹·메뉴의 POST와 목록 GET, 옵션 그룹·메뉴의 상세 GET을 제공한다. 수정과 삭제는 후속 범위다. [공개 서비스](../business-core/src/restaurant/catalog/public.py)를 통해 확인된 매장 문맥으로 접근한다. 직원은 조회만 할 수 있다.

- POST에는 Idempotency-Key 하나가 필요하다. 같은 사용자가 같은 매장과 업무에서 같은 키·입력으로 재시도하면 최초 성공 응답과 `Idempotent-Replayed: true`를 반환한다. 다른 입력은 422다. 서버에 입력 해시 설정이 없으면 503 WRITE_UNAVAILABLE로 거부한다.
- 조회는 sort_order, created_at, id 순이다. 목록의 next_cursor는 같은 매장·필터에서 마지막으로 본 항목을 가리킨다. 잘못된 커서는 422다. 다른 매장의 분류나 옵션은 등록 시 없는 참조와 구별하지 않는다.
- 메뉴 등록은 감사 기록과 catalog.menu_item.created 발송 예약을 함께 저장한다. 발송 예약에는 메뉴 ID, 이름, 가격, 판매 상태만 포함한다.

## 요청과 성공 응답

경로 앞에 `/v1/stores/{store_id}`가 붙는다. 목록은 HTTP에서 커서 페이지를 반환한다. POS의 `listAll`이 페이지를 모은 뒤 화면에 배열을 넘긴다.

| 경로                                     | 요청                  | 응답                  | POS 사용처          |
| ---------------------------------------- | --------------------- | --------------------- | ------------------- |
| GET /menu-groups                         | PageQuery             | 200 Page[MenuGroup]   | 분류 목록           |
| POST /menu-groups                        | MenuGroupCreate       | 201 MenuGroup         | 분류 추가           |
| GET /menu-items                          | MenuItemListQuery     | 200 Page[MenuItem]    | 메뉴 목록           |
| GET /menu-items/{id}                     | 경로 ID               | 200 MenuItemDetail    | 주문 옵션 선택      |
| POST /menu-items                         | MenuItemCreate        | 201 MenuItem          | 메뉴 등록           |
| POST /option-groups                      | OptionGroupCreate     | 201 OptionGroup       | 초안만 있음         |
| GET /option-groups                       | PageQuery             | 200 Page[OptionGroup] | 초안만 있음         |
| GET /option-groups/{id}                  | 경로 ID               | 200 OptionGroup       | 초안만 있음         |
| PATCH /menu-groups/{id}                  | MenuGroupPatch        | 200 MenuGroup         | 이름·순서 변경 제안 |
| DELETE /menu-groups/{id}                 | 본문 없음             | 204 본문 없음         | 빈 분류 삭제 제안   |
| PATCH /menu-items/{id}                   | MenuItemPatch         | 200 MenuItem          | 메뉴 수정·품절 제안 |
| PATCH /option-groups/{gid}/options/{oid} | OptionSaleStatusPatch | 200 OptionGroup       | 옵션 품절 제안      |

## GUI와 대조한 결과

- 웹 연습 Mock의 메뉴·분류 생성은 매장·합성 세션·업무별로 1~64자 키와 입력을 묶는다. 같은 키로 본문이 바뀌면 422 `IDEMPOTENCY_KEY_REUSED`다. 합성 세션은 Core의 사용자 인증을 대신하지 않는다.
- [주문 옵션 창](../../apps/web/src/pos/OptionSheet.tsx)은 메뉴 단건에 펼쳐진 `option_groups`가 필요하다. 연결 순서는 `option_group_ids`를 따른다. 그룹 안에서는 `sort_order` 순이다. 옵션이 없는 메뉴도 단건에는 두 배열이 모두 있어야 한다. 옵션 ID로 선택하므로 한 메뉴 안에서 같은 ID가 두 번 나오면 거부한다.
- [메뉴 관리](../../apps/web/src/pos/MenuAdminScreen.tsx)에서 분류를 해제하면 `{"menu_group_id": null}`을 보낸다. 키를 생략하면 기존 분류를 유지한다. PATCH를 전달할 때 `model_dump()`로 생략을 보존한다. `exclude_none=True`를 쓰면 해제 요청까지 사라진다. 가격은 등록·수정 모두 [Money](src/kino_contracts/common.py) 객체다.
- 분류 등록 시 화면은 이름만 보내고 Mock은 설명도 받는다. 순서는 맨 뒤에 배정하고 변경은 분류 PATCH에서 한다. 메뉴 등록의 `sort_order`는 초안대로 받을 수 있지만 Mock은 항상 맨 뒤에 넣는다. 시드 메뉴의 `description`은 HTTP 응답에서 제외하며 분류의 설명은 필수 키다.
- Mock이 허용하는 일부 잘못된 입력(잘못된 통화·판매 상태, 중복 옵션 그룹 연결, 음수 순서)을 모델에서 거부한다. 빈 PATCH 거부도 3-4절 검토안에 포함했다. 수정·삭제·품절은 아직 제안 단계다.
- POS는 메뉴 상세로 옵션을 받고 품절 전환 응답으로 전체 그룹을 갱신한다. 옵션 그룹 등록·목록·단건 API는 아직 클라이언트와 Mock에 없다. 도우·세트 등 화면 전용 분류도 HTTP 필드로 추가하지 않았다.

## 서버 연결 시 지킬 경계

- 요청 본문에 매장·버전·서버 생성 필드를 받지 않는다. [ADR-008의 역할별 권한 표](../../docs/decisions/ADR-008-access-and-store-isolation.md)에 따라 Bearer 사용자와 경로의 매장 소속을 확인하고 미소속은 404로 처리한다. 메뉴 조회는 사장과 직원, 등록·수정은 사장만 허용한다. 미정의 권한은 기본 거부한다. 이 모델은 권한이나 승인 처리를 수행하지 않는다.
- POST의 `Idempotency-Key`, 메뉴·분류 수정과 분류 삭제의 `If-Match`, 트랜잭션·감사 기록은 API와 업무 서비스에서 처리한다. 옵션 품절 요청은 현재 버전 헤더가 없어 충돌 처리 방식을 정해야 한다.
- 일반 입력 오류는 422 `VALIDATION_FAILED`에 대응한다. 매장별 참조와 분류 이름 중복, 빈 분류 여부(409 `MENU_GROUP_NOT_EMPTY`), 버전 충돌(412 `VERSION_CONFLICT`)은 서버 상태가 필요하다.
- 주문에 연결할 `SelectedOptions`는 같은 ID의 중복을 거부하고 수량 기본값을 1로 둔다. 상한 10은 임시값이다. 주문 서비스는 실제 연결·필수 그룹·그룹별 수량 합·옵션별 한도와 품절을 다시 확인하고 `sum` 또는 `max`로 금액을 계산한다. 선택 오류는 422 `OPTION_SELECTION_INVALID`, 품절은 409 `OPTION_SOLD_OUT`에 매핑한다.

## 생성 타입 전환 전 변경 체크리스트

- 필드 변경 시 Python 모델과 초안, POS 공통 타입, 클라이언트와 Mock을 함께 대조한다. 목록·상세의 필수 키와 PATCH의 생략·해제 차이를 확인한다.
- 서버가 내보내는 응답도 선언된 필드로 제한한다. 필드를 추가하면 기존 소비자의 호환성을 먼저 확인하고 응답 모델과 테스트를 함께 바꾼다.
- 옵션 수량 상한을 변경하면 요청과 응답에서 공유하는 `OptionQuantity`를 갱신하고 기존 저장값의 조회 및 주문 가능 여부를 확인한다. 커서 길이 제한은 서버의 인코딩 방식과 함께 정한다.

## 검증

저장소 루트에서 `uv run --locked pytest packages/contracts/tests`로 입력 경계·응답 스키마와 [개발용 메뉴 시드](../../fixtures/seed/README.md)의 전체 메뉴 상세를 검사한다. 실제 라우트와 DB를 쓰는 통합 검증은 서버 연결 단계에서 수행한다.
