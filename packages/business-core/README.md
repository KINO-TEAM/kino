# Business Core 공통 기반 사용법

메뉴·주문 같은 모듈을 만드는 개발자를 위한 안내다. 모듈 경계는 [아키텍처](../../docs/architecture/overview.md), ID·금액·시각 규칙은 [ADR-005](../../docs/decisions/ADR-005-id-money-time.md)가 정본이다.

## 준비

```sh
./kino bootstrap
./kino db migrate   # DB를 띄우고 계정과 migration 적용
./kino db test      # 통합 테스트(전용 DB kino_test)
./kino db seed      # 가짜 매장 2개와 사용자
./kino api          # http://127.0.0.1:8000/health/ready
./kino token owner  # 개발용 로그인 토큰
```

## 제공하는 것

| 이름                               | 위치                       | 쓰임                                          |
| ---------------------------------- | -------------------------- | --------------------------------------------- |
| `Money`                            | `restaurant.shared.money`  | 정수 원 금액                                  |
| `new_id()`                         | `restaurant.shared.ids`    | UUIDv7. 시간순은 밀리초 단위까지만            |
| `utc_now`, `to_kst`, `Clock`       | `restaurant.shared.clock`  | 서버 시각. 시간대 없는 값은 거부              |
| `Base`, `UuidPk`, `kst_of`         | `restaurant.shared.db`     | ORM 모델                                      |
| `UnitOfWork`                       | `restaurant.shared.db`     | 트랜잭션 경계                                 |
| `UnitOfWorkDep`                    | `core_api.dependencies`    | 라우터에서 `UnitOfWork` 받기                  |
| `StoreAccess`, `Permission`        | `restaurant.access.public` | 매장 업무의 트랜잭션과 권한 확인              |
| `CurrentUserDep`, `StoreAccessDep` | `core_api.dependencies`    | 라우터에서 로그인 사용자와 `StoreAccess` 받기 |

`domain/` 안에서는 `restaurant.shared.db`를 import할 수 없다. `./kino check`가 막는다.

## 모델

```python
class MenuItemRow(Base):
    __tablename__ = "menu_items"

    id: Mapped[UuidPk]  # 앱이 UUIDv7 생성
    store_id: Mapped[UUID]
    price_amount: Mapped[Money]  # bigint. Money만 저장 가능
    created_at: Mapped[datetime]  # timestamptz(UTC)
    created_at_kst: Mapped[datetime] = kst_of("created_at")  # DB가 계산. 쓰기 불가
```

- `created_at`은 Service가 주입받은 `Clock`으로 넣는다. DB 기본값이나 기기 시각을 쓰지 않는다.
- `*_kst`는 시간대가 없는 값이라 사람이 DB를 볼 때와 한국 날짜 집계에만 쓴다. API 응답과 계산에는 `created_at`을 쓴다.

- 모델이 `version_id_col` 같은 자기 설정을 더할 때는 `Base` 설정과 합친다. 합치지 않으면 수정한 행의 `*_kst`를 커밋 뒤 읽을 때 `DetachedInstanceError`가 난다.

  ```python
  version: Mapped[int] = mapped_column()
  __mapper_args__ = {**Base.__mapper_args__, "version_id_col": version}
  ```

- 금액 계산(수량 곱, 할인 등)은 Domain의 `Money`로 한다. SQL에서는 합계(`func.sum`)와 `Money`끼리의 비교만 쓴다. `price_amount * 2`처럼 숫자를 섞으면 일부러 `TypeError`를 낸다.

## 트랜잭션

Application Service가 트랜잭션을 연다. 라우터와 MCP Tool은 같은 Service를 부른다.

```python
def read_probe(uow: UnitOfWork):
    with uow() as session:  # 매장 외부의 기반 동작을 설명하는 예시
        ...
```

- 블록 안에서 `commit()`·`rollback()`을 부르지 않는다. `uow()`를 다시 부르면 별개의 트랜잭션이 되므로 `session`을 넘긴다.
- 외부 API·LLM 호출과 화면 전송은 블록 밖에서 한다.
- 라우터는 일반 `def`로 쓴다. `async def`에서 DB를 부르면 서버 전체가 멈춘다.
- 트랜잭션을 연 채 SQL 사이에서 30초 넘게 쉬면 DB가 연결을 끝내고 모두 취소한다. SQL이 도는 시간은 세지 않는다. `KINO_DB_IDLE_IN_TRANSACTION_SECONDS`로 5~300초 사이에서 바꾼다([ADR-010](../../docs/decisions/ADR-010-shared-writes.md)).

## 매장 업무

조회와 미리 계산은 `with access.open(user, store_id, Permission.MENU_READ) as store:`처럼 해당 업무 권한으로 연다. 주문 미리 계산은 POST여도 쓰기 기록을 만들지 않는다. 변경은 Application Service에서 [공통 쓰기 함수](src/restaurant/access/service/writes.py) 하나를 한 번 호출한다. 함수가 직접 StoreAccess를 열므로 호출자가 미리 열지 않는다.

| 업무                    | 함수                            | 중복을 막는 방법                      |
| ----------------------- | ------------------------------- | ------------------------------------- |
| 등록·기록(POST)         | `run_write` + `WriteContract`   | 멱등 키. 성공 응답을 저장하고 재생    |
| 수정·삭제(PATCH·DELETE) | `run_change` + `ChangeContract` | `If-Match` 버전. 응답을 저장하지 않음 |

업무명 끝말이 종류를 정한다. `.update`·`.delete`로 끝나면 `ChangeContract`만, 나머지는 `WriteContract`만 만들 수 있다. 계약에 멱등 키가 필요한 업무의 이름을 `.update`로 바꿔 키를 피하지 않는다. 이 이름은 감사 기록에도 남는다.

### 메뉴 등록 예시

아래는 연동 예시다. `insert_menu`는 catalog가 제공할 함수다. 검증된 `command`는 JSON 객체로 전달하고, 응답과 이벤트에는 UUID·시각을 계약에 맞는 문자열로 변환한다. 실제 메뉴 응답을 연결할 때 계약에 있는 나머지 필드도 명시한다.

```python
from restaurant.access.public import Permission, run_write
from restaurant.shared.idempotency import (
    OutboxEvent,
    WriteContract,
    WriteRequest,
    WriteSuccess,
)

MENU = WriteContract(
    "catalog.menu_item.create",
    {
        1: frozenset(  # 응답 버전 1. 바뀌면 2를 더하고 1은 남긴다.
            {
                "id",
                "name",
                "price.amount",
                "price.currency",
                "sale_status",
                "sort_order",
                "menu_group_id",
                "option_group_ids",
                "version",
                "created_at",
                "updated_at",
            }
        )
    },
    {
        ("catalog.menu_item.created", 1): frozenset(
            {"menu_item_id", "name", "price.amount", "price.currency", "sale_status"}
        )
    },
)


def create_menu_item(access, user, store_id, command, key, correlation_id, hasher):
    def save(store):
        menu = insert_menu(store.session, store.store_id, command)
        result = menu.created_response()
        event = OutboxEvent(
            "catalog.menu_item.created",
            1,
            menu.id,
            menu.version,
            {
                "menu_item_id": str(menu.id),
                "name": result["name"],
                "price": result["price"],
                "sale_status": result["sale_status"],
            },
        )
        return WriteSuccess(201, result, "menu_item", menu.id, events=(event,))

    return run_write(
        access,
        user,
        store_id,
        Permission.MENU_WRITE,
        WriteRequest(MENU, key, command, correlation_id),
        save,
        hasher=hasher,
    )
```

### 주문과 재시도

- 주문 생성은 `Permission.ORDER_CREATE`와 고정된 업무명으로 호출한다. 같은 handler 안에서 현재 상태 확인과 저장을 마친다. 품절이면 `raise BusinessRejected("MENU_ITEM_SOLD_OUT", item_ids=(item_id,))`로 거부한다. 업무 변경은 되돌리고 키·해시만 커밋한다. 입력이 같으면 재입고 후 주문을 생성할 수 있다.
- handler는 `WriteSuccess`만 반환한다. `Rejection`을 직접 반환하면 `TypeError`로 전체를 취소한다.
- 거부하면 handler가 Session과 Connection으로 쓴 변경을 모두 되돌린다. handler를 감싼 SAVEPOINT는 끝내지 않는다. 일부만 되돌리려면 `with ctx.session.begin_nested():`로 자기 SAVEPOINT를 만들고 닫는다. `flush()`의 제약 위반을 잡았다면 `BusinessRejected`로 거부한다. 잡고 성공을 반환하면 전체를 취소한다.
- 성공하면 `WriteSuccess(201, order_created, "order", order_id, events=(placed,))`를 반환한다. `order_created`는 [계약 3절](../../docs/contracts/menu-orders-v1-draft.md)의 `OrderCreated`, `placed`는 4절 허용 필드만 가진 이벤트다. 중첩 필드는 `total.amount`, 배열 원소는 `items.menu_item_id`처럼 등록한다. 감사 기록은 공통 코드가 대상과 행위자·입력 해시를 연결해 쓴다.
- 응답은 블록 종료 후의 `Receipt` 또는 `Rejection`으로 만든다. `Receipt.replayed`면 저장된 status와 body를 그대로 쓰고 HTTP에서 `Idempotent-Replayed: true`를 붙인다. 오류 변환은 [계약 5절](../../docs/contracts/menu-orders-v1-draft.md)을 따르며 예외의 `code`가 그 이름이다. `Rejection`은 업무별 오류로 변환한다.
- 타임아웃만으로 재실행하지 않는다. 커밋 확인이 끊기면 새 권한 확인과 잠금 뒤 원본 DB를 다시 읽는다. 성공이면 재생한다. 확인되지 않으면 진행 중으로 둔다. 원래 DB 오류는 `__cause__`에 있고 로그에는 업무명·추적 ID·오류 종류만 남는다. `WriteRolledBack`은 이전 처리 종료와 미성공을 확인한 경우로, 호출자는 같은 키·입력으로 재시도할 수 있다. `ExpiredKey`면 업무 결과를 대사한다.
- 매장·사용자는 검증된 문맥에서만 가져온다. 대상 ID와 업무 의미가 있는 옵션은 정규화 입력에 포함한다. 요청별 추적 ID나 서버가 계산한 현재 가격은 제외한다. 나중에 더한 선택 필드는 보내지 않았으면 기본값으로 채우지 말고 빼 둔다. 채우면 배포 전 요청의 재시도가 다른 입력으로 거부된다. 배열 순서와 중복 줄을 유지한다. 모듈 내부의 검증된 입력과 handler가 참조하는 값을 일치시킨다.
- 조립 계층에서 `InputHasher(active=2, keys={1: old_key, 2: active_key})`처럼 독립된 32바이트 이상 키를 주입한다. 모든 인스턴스가 같은 버전표를 사용하며 기존 키는 해당 기록이 만료될 때까지 유지한다. 원문과 키는 로그에 남기지 않는다. [보안 지침](../../docs/architecture/security-reliability.md)을 따른다.

### 수정·삭제 예시

```python
RENAME = ChangeContract("orders.customer.update", frozenset({"id", "version", "updated_at"}))


def rename_customer(access, user, store_id, customer_id, version, name, correlation_id, hasher):
    def save(store, expected_version):
        row = update_customer(store, customer_id, expected_version, name)  # WHERE version = 기대값
        if row is None:
            raise BusinessRejected("VERSION_CONFLICT")
        return WriteSuccess(200, row.updated_response(), "customer", customer_id)

    command = {"customer_id": str(customer_id), "name": name}
    request = ChangeRequest(RENAME, version, command, correlation_id)
    return run_change(access, user, store_id, Permission.ORDER_CREATE, request, save, hasher=hasher)
```

권한은 예시다. 손님 수정 권한은 업무 PR에서 정한다.

- 버전 비교는 handler가 UPDATE·DELETE 조건으로 한다. 공통 코드는 ChangeRequest 생성 시점과 execute_change 진입 시점에 버전이 없는 요청을 거부한다. WHERE 조건은 각 업무의 실제 DB 동시 요청 테스트에서 검증한다. 먼저 읽고 비교한 뒤 따로 고치면 그 사이 바뀐 값을 덮어쓴다.
- 버전 없는 기존 옵션 품절 예외는 `catalog.option.sale_status.update`에만 허용한다. `versioned=False`일 때 입력은 option_group_id와 option_id(표준 UUID 문자열), sale_status(on_sale 또는 sold_out) 세 필드뿐이다. 다른 수정·삭제의 예외 선언은 거부한다. 이 제한은 옵션 수정 API나 동시 충돌 정책을 확정하지 않는다. 같은 요청이 두 번 오면 감사 기록과 이벤트도 두 번 남는다.
- 커밋 확인이 끊기면 `ChangeUnconfirmed`다. 저장한 응답이 없어 성공인지 알 수 없으므로 다시 조회해 판단한다.

### 응답 버전 바꾸기

1. `results`에 새 버전을 더해 모든 서버에 배포한다. `result_version`은 그대로 둔다.
2. `result_version`을 올려 배포한다. 이전 기록은 저장 당시 버전으로 계속 재생된다.
3. 이전 버전으로 마지막에 저장한 기록이 만료된 뒤 그 버전을 지운다.

개인정보 정책이 바뀌어 어떤 필드를 더는 주면 안 되면 이전 버전의 허용 목록에서 빼거나 공통 금지 목록에 더한다. 그 필드가 든 기록은 일부만 가려서 주지 않고 `ResultUnavailable`로 중단하며, 업무를 다시 실행하지도 않는다. 저장된 값은 그대로 남으므로 지워야 하면 별도 migration으로 처리한다.

### handler가 지킬 것

- 받은 `store.session`만 쓴다. 외부 호출을 하지 않는다.
- 기록이 끝나기 전의 COMMIT은 DB가 거부하고 업무 변경까지 모두 취소한다. `session.commit()`, 드라이버의 `commit()`, SQL `COMMIT`에 똑같이 적용된다. 공통 쓰기가 `shared.write_guards`에 표시를 넣고, 지연 트리거가 COMMIT 때 기록이 끝났는지 확인한다.
- 같은 스레드에서 `uow()`나 `access.open()`을 다시 열면 실행 전에 거부한다. 다른 모듈의 업무를 함께 실행하려면 `session`을 넘기는 공개 함수를 부른다.
- 막지 못하는 것: handler가 새 스레드나 직접 만든 엔진으로 여는 연결, 공통 쓰기를 쓰지 않고 `access.open()`에서 바로 저장하는 코드. 리뷰에서 확인한다.

### 보존과 복구

`shared.idempotency_records`는 실패 최초 기록 또는 성공 시각에서 한국 달력 3개월 뒤 만료된다. [prune_expired](src/restaurant/shared/db/cleanup.py)는 별도 정리 트랜잭션에서 매장별로 최대 1,000건을 정리한다. 처리 중인 행은 건너뛰므로 빈 배치가 영구적인 완료를 뜻하지 않는다. 실제 주기와 제한된 Worker 계정은 배포 전에 연결한다. 그 계정에 필요한 권한은 [보안 지침](../../docs/architecture/security-reliability.md)에 있다.

`fcc0ab9b9982`는 shared 세 테이블 중 하나라도 비어 있지 않으면 downgrade를 거부한다. 장애 시 앱을 먼저 되돌리고 기록을 보존한다. 테이블을 제거해야 한다면 백업·복원과 업무 데이터 대사를 먼저 검증한다. 삭제 후 과거 키의 중복 방지는 보장되지 않는다.

### 매장 접근 규칙

- 401·403·404 응답은 공통 처리가 만든다. 라우터에서 잡지 않는다.
- RLS가 있어도 쿼리에는 `store_id` 조건을 쓴다. RLS는 빠뜨렸을 때의 안전장치다.
- 영업일은 `business_date_of(ordered_at, store.business_day_cutoff)`로 구한다. 마감 시각은 Asia/Seoul 기준이다.
- 권한을 더할 때는 `access`의 권한표에 직원 허용 여부도 정한다([ADR-008](../../docs/decisions/ADR-008-access-and-store-isolation.md)).

## Migration

1. 모델 모듈을 [migrations/env.py](../../migrations/env.py)에서 import한다. 빠뜨리면 자동 생성과 차이 검사가 테이블을 보지 못한다.
2. `./kino db migrate`로 최신 상태를 만든 뒤 저장소 루트에서 `.venv/bin/alembic revision --autogenerate -m "create_menu_items"`을 실행한다.
3. 생성된 파일을 읽고 고친 뒤 `./kino format`으로 정리한다. **테이블마다 앱 계정 권한과 매장 격리를 직접 넣는다.** 권한을 빠뜨리면 API에서 `permission denied`가 나고, 격리를 빠뜨리면 `./kino db test`가 실패한다.

   ```python
   # 모듈의 첫 migration에서 한 번. 모델에는 {"schema": "catalog"}를 적는다.
   op.execute("CREATE SCHEMA catalog")
   op.execute("GRANT USAGE ON SCHEMA catalog TO kino_app")

   # 테이블마다. 필요한 권한만 준다.
   op.execute("GRANT SELECT, INSERT, UPDATE ON catalog.menu_items TO kino_app")
   op.execute("ALTER TABLE catalog.menu_items ENABLE ROW LEVEL SECURITY")
   op.execute(
       "CREATE POLICY store_isolation ON catalog.menu_items"
       " USING (store_id = (SELECT public.current_store_id()))"
       " WITH CHECK (store_id = (SELECT public.current_store_id()))"
   )
   ```

   `USING`은 읽고 고치고 지울 수 있는 행을, `WITH CHECK`는 새로 쓰는 값을 제한한다. `TRUNCATE`·`REFERENCES` 권한, `SECURITY DEFINER` 함수, 일반 뷰는 RLS를 피해 가므로 앱 계정에 열지 않는다. 뷰가 필요하면 `security_invoker = true`로 만든다.

4. `./kino db test`. head가 하나인지, 되돌렸다가 다시 적용되는지, 모델과 차이가 없는지 검사한다. 데이터를 잃는 downgrade를 일부러 만들지 않기로 한 migration이 생기면 되돌리기 테스트를 그 지점에 맞춰 고친다.

### 되돌리기의 한계

downgrade는 구조만 되돌린다. `a3c5e1f70b24`를 되돌리면 `access` 스키마와 함께 **매장·사용자·소속이 모두 지워지고**, 다시 upgrade해도 빈 테이블만 생긴다. `./kino db seed`는 개발용 가짜 데이터만 다시 넣는다. 직접 넣은 데이터는 되돌리기 전에 만든 백업이 있어야 복구할 수 있다. 되돌리기 테스트는 매번 새로 만드는 `kino_test`에서만 돈다. 운영 DB의 백업과 되돌리기 절차는 아직 없으며 D06에서 정한다.

## 통합 테스트

```python
pytestmark = pytest.mark.integration


def test_saved_menu_item_can_be_read(unit_of_work):
    with unit_of_work() as session:
        ...
```

- `unit_of_work`와 `app_engine`은 API와 같은 `kino_app` 계정이다. 공통 fixture는 [conftest.py](../../conftest.py)에 있다.
- 테스트가 커밋한 데이터는 그 실행이 끝날 때까지 남는다. 테스트마다 새 `store_id`를 쓰면 섞이지 않는다.

## 아직 없는 것

공통 HTTP 오류 형식과 추적 ID 생성, 계약 생성은 PR 4 몫이다. Outbox 전달 및 멱등 기록 정리 스케줄은 아직 없다. 실제 로그인, 매장 등록, 직원 초대 기능도 아직 없다.
