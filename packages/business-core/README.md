# Business Core 공통 기반 사용법

메뉴·주문 같은 모듈을 만드는 개발자를 위한 안내다. 모듈 경계는 [아키텍처](../../docs/architecture/overview.md), ID·금액·시각 규칙은 [ADR-005](../../docs/decisions/ADR-005-id-money-time.md)가 정본이다.

## 준비

```sh
./kino bootstrap
./kino db migrate   # DB를 띄우고 계정과 migration 적용
./kino db test      # 통합 테스트(전용 DB kino_test)
./kino api          # http://127.0.0.1:8000/health/ready
```

## 제공하는 것

| 이름                         | 위치                      | 쓰임                               |
| ---------------------------- | ------------------------- | ---------------------------------- |
| `Money`                      | `restaurant.shared.money` | 정수 원 금액                       |
| `new_id()`                   | `restaurant.shared.ids`   | UUIDv7. 시간순은 밀리초 단위까지만 |
| `utc_now`, `to_kst`, `Clock` | `restaurant.shared.clock` | 서버 시각. 시간대 없는 값은 거부   |
| `Base`, `UuidPk`, `kst_of`   | `restaurant.shared.db`    | ORM 모델                           |
| `UnitOfWork`                 | `restaurant.shared.db`    | 트랜잭션 경계                      |
| `UnitOfWorkDep`              | `core_api.dependencies`   | 라우터에서 `UnitOfWork` 받기       |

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

## Migration

1. 모델 모듈을 [migrations/env.py](../../migrations/env.py)에서 import한다. 빠뜨리면 자동 생성과 차이 검사가 테이블을 보지 못한다.
2. `./kino db migrate`로 최신 상태를 만든 뒤 저장소 루트에서 `.venv/bin/alembic revision --autogenerate -m "create_menu_items"`을 실행한다.
3. 생성된 파일을 읽고 고친 뒤 `./kino format`으로 정리한다. **테이블마다 앱 계정 권한을 직접 준다.** 빠뜨리면 API에서 `permission denied`가 난다.

   ```python
   op.execute("GRANT SELECT, INSERT, UPDATE ON menu_items TO kino_app")
   ```

   모듈별 스키마를 쓰기로 정하면 `CREATE SCHEMA`와 `GRANT USAGE ON SCHEMA ... TO kino_app`도 같은 migration에 넣는다.

4. `./kino db test`. head가 하나인지, 되돌렸다가 다시 적용되는지, 모델과 차이가 없는지 검사한다. 데이터를 잃는 downgrade를 일부러 만들지 않기로 한 migration이 생기면 되돌리기 테스트를 그 지점에 맞춰 고친다.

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

매장·사용자·인증·매장 격리(RLS)는 기반 PR 2, 멱등 키·감사 기록·Outbox는 PR 3, 공통 오류 형식과 계약 생성은 PR 4 몫이다. 그 전까지 매장 격리는 보장되지 않는다.
