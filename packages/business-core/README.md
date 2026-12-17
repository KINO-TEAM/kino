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
def create_menu_item(uow: UnitOfWork, clock: Clock, command: CreateMenuItem) -> MenuItem:
    with uow() as session:  # 끝나면 커밋, 예외가 나면 모두 취소
        ...
```

- 블록 안에서 `commit()`·`rollback()`을 부르지 않는다. `uow()`를 다시 부르면 별개의 트랜잭션이 되므로 `session`을 넘긴다.
- 외부 API·LLM 호출과 화면 전송은 블록 밖에서 한다.
- 라우터는 일반 `def`로 쓴다. `async def`에서 DB를 부르면 서버 전체가 멈춘다.

## 매장 업무

매장 데이터를 다루는 Service는 `UnitOfWork` 대신 `StoreAccess`를 받는다. 소속과 권한을 확인한 뒤에만 블록이 실행되고, 블록 안에서는 그 매장의 행만 보인다.

```python
def create_menu_item(
    access: StoreAccess,
    clock: Clock,
    user: AuthenticatedUser,
    store_id: UUID,
    command: CreateMenuItem,
) -> MenuItem:
    with access.open(user, store_id, Permission.MENU_WRITE) as store:
        store.session.add(...)  # store.store_id, store.role도 쓸 수 있다
```

```python
@router.post("/v1/stores/{store_id}/menu-items")
def post_menu_item(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep, body: ...):
    return create_menu_item(access, utc_now, user, store_id, ...)
```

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

멱등 키·감사 기록·Outbox는 기반 PR 3, 나머지 오류 형식(`correlation_id` 포함)과 계약 생성은 PR 4 몫이다. 실제 로그인, 매장 등록, 직원 초대 기능도 아직 없다.
