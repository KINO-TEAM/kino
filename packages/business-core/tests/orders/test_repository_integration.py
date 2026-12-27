"""두 매장, 별도 트랜잭션과 실제 앱 계정으로 ORD-01을 검증한다."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess
from restaurant.orders.domain.pricing import OrderInputInvalid
from restaurant.orders.domain.snapshots import (
    Adjustment,
    ItemSnapshot,
    OptionSnapshot,
    OrderSnapshot,
)
from restaurant.orders.repository import OrderRepository
from restaurant.shared.db import UnitOfWork, create_db_engine, create_session_factory
from restaurant.shared.money import Money
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration
TABLES = ("order_item_options", "order_adjustments", "order_items", "orders")
NOW = datetime(2026, 12, 18, 16, 30, tzinfo=UTC)  # 한국 시간 19일 01:30


def test_orders_upgrade_provides_store_scoped_order_tables(app_engine):
    with app_engine.connect() as conn:
        assert conn.scalar(text("SHOW transaction_isolation")) == "read committed"
        assert conn.scalar(text("SELECT current_user")) == "kino_app"
        assert set(
            conn.scalars(
                text("SELECT tablename FROM pg_tables WHERE schemaname='orders' AND rowsecurity")
            )
        ).issuperset(TABLES)
        for table in TABLES:
            for privilege in ("SELECT", "INSERT"):
                assert conn.scalar(
                    text("SELECT has_table_privilege(current_user,:t,:privilege)"),
                    {"t": f"orders.{table}", "privilege": privilege},
                )
            assert not conn.scalar(
                text("SELECT has_table_privilege(current_user,:t,'UPDATE,DELETE,TRUNCATE')"),
                {"t": f"orders.{table}"},
            )


@pytest.fixture
def stores(migrator_engine):
    a, b, user, menu = uuid4(), uuid4(), uuid4(), uuid4()
    with migrator_engine.begin() as c:
        c.execute(
            text("INSERT INTO access.users(id,display_name,created_at) VALUES (:u,'ORD',now())"),
            {"u": user},
        )
        for key in (a, b):
            c.execute(
                text("INSERT INTO access.stores(id,name,created_at) VALUES (:s,'ORD',now())"),
                {"s": key},
            )
            c.execute(
                text(
                    "INSERT INTO access.memberships(store_id,user_id,role,created_at) "
                    "VALUES (:s,:u,'owner',now())"
                ),
                {"s": key, "u": user},
            )
        c.execute(
            text("""INSERT INTO catalog.menu_items
            (id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at)
            VALUES (:id,:s,'반반',20900,'on_sale',0,now(),now())"""),
            {"id": menu, "s": a},
        )
    try:
        yield a, b, AuthenticatedUser(user), menu
    finally:
        with migrator_engine.begin() as c:
            for table in TABLES:
                c.execute(
                    text(f"DELETE FROM orders.{table} WHERE store_id IN (:a,:b)"), {"a": a, "b": b}
                )
            c.execute(text("DELETE FROM catalog.menu_items WHERE id=:id"), {"id": menu})
            c.execute(text("DELETE FROM access.memberships WHERE user_id=:u"), {"u": user})
            c.execute(text("DELETE FROM access.users WHERE id=:u"), {"u": user})
            c.execute(text("DELETE FROM access.stores WHERE id IN (:a,:b)"), {"a": a, "b": b})


def snapshot(store, menu, amount=20900):
    group = uuid4()
    options = tuple(
        OptionSnapshot(group, "맛", "max", uuid4(), name, Money.won(delta), 1)
        for name, delta in [("포테이토", 1000), ("불고기", 500)]
    )
    return OrderSnapshot(
        store,
        (
            ItemSnapshot(menu, "반반", Money.won(amount), 2, options),
            ItemSnapshot(menu, "반반", Money.won(amount), 1),
        ),
        (Adjustment("discount", "포장 할인", Money.won(1000)),),
    )


def save(access, user, order, when=NOW):
    with access.open(user, order.store_id, Permission.ORDER_CREATE) as ctx:
        return OrderRepository(ctx, clock=lambda: when).save(order)


def test_new_session_reads_original_prices_after_menu_and_cutoff_change(
    stores, migrator_engine, unit_of_work
):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)

    def menu_price():
        with migrator_engine.connect() as c:
            return c.scalar(
                text("SELECT price_amount FROM catalog.menu_items WHERE id=:id"), {"id": menu}
            )

    first = save(access, user, snapshot(a, menu, menu_price()))
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE catalog.menu_items SET price_amount=25000 WHERE id=:id"), {"id": menu}
        )
        c.execute(
            text("UPDATE access.stores SET business_day_cutoff='01:00' WHERE id=:s"), {"s": a}
        )
    second = save(access, user, snapshot(a, menu, menu_price()))
    assert second.total_amount == Money.won(76000)
    assert second.business_date == date(2026, 12, 19) and second.order_no == 1
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        detail = OrderRepository(ctx).get(first.id)
    assert detail.order.id == first.id != second.id
    assert detail.order.created_by_id == user.id
    assert detail.order.ordered_at == NOW
    assert detail.order.ordered_at_kst == datetime(2026, 12, 19, 1, 30)
    assert (detail.order.business_date, detail.order.order_no) == (date(2026, 12, 18), 1)
    assert detail.order.items_total_amount == Money.won(64700)
    assert detail.order.total_amount == Money.won(63700)
    assert [line.item.line_total_amount.amount for line in detail.lines] == [43800, 20900]
    assert detail.lines[0].item.base_price_amount == Money.won(20900)
    assert detail.lines[0].item.unit_price_amount == Money.won(21900)
    assert [(opt.name, opt.price_delta_amount.amount) for opt in detail.lines[0].options] == [
        ("포테이토", 1000),
        ("불고기", 500),
    ]
    assert not detail.lines[1].options
    assert detail.adjustments[0].amount == Money.won(1000)


@pytest.fixture
def concurrent_uow(migrated_database):
    # 단일 연결을 재사용하는 공통 테스트에 네 연결이 남지 않도록 풀을 분리한다.
    engine = create_db_engine(migrated_database.url)
    try:
        yield UnitOfWork(create_session_factory(engine))
    finally:
        engine.dispose()


def test_concurrent_first_orders_and_daily_reset(stores, concurrent_uow):
    a, b, user, menu = stores
    access = StoreAccess(concurrent_uow)
    barrier = Barrier(4, timeout=10)

    def worker(_):
        with access.open(user, a, Permission.ORDER_CREATE) as ctx:
            barrier.wait()
            return OrderRepository(ctx, clock=lambda: NOW).save(snapshot(a, menu))

    with ThreadPoolExecutor(max_workers=4) as pool:
        orders = list(pool.map(worker, range(4)))
    assert sorted(order.order_no for order in orders) == [1, 2, 3, 4]
    assert len({order.id for order in orders}) == 4
    assert save(access, user, snapshot(a, menu), NOW + timedelta(hours=3, minutes=30)).order_no == 1
    assert save(access, user, snapshot(b, uuid4())).order_no == 1


def test_rollback_after_late_option_failure_leaves_no_partial_order(stores, unit_of_work):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)
    # 두 번째 옵션에서만 PK 충돌. 호출자가 오류를 잡아도 이 주문의 행은 모두 사라져야 한다.
    same = uuid4()
    ids = iter([uuid4(), uuid4(), uuid4(), same, same, uuid4()])
    with access.open(user, a, Permission.ORDER_CREATE) as ctx:
        with pytest.raises(IntegrityError) as exc:
            OrderRepository(ctx, clock=lambda: NOW, make_id=lambda: next(ids)).save(
                snapshot(a, menu)
            )
        assert exc.value.orig.diag.table_name == "order_item_options"
        assert exc.value.orig.sqlstate == "23505"
        for table in TABLES:
            assert ctx.session.scalar(text(f"SELECT count(*) FROM orders.{table}")) == 0
    assert save(access, user, snapshot(a, menu)).order_no == 1


def test_store_boundary_on_read_write_and_connection_reuse(stores, unit_of_work):
    a, b, user, menu = stores
    access = StoreAccess(unit_of_work)
    source = snapshot(a, menu)
    order = save(access, user, source)
    with access.open(user, b, Permission.ORDER_CREATE) as ctx:
        repo = OrderRepository(ctx)
        assert repo.get(order.id) is None
        with pytest.raises(OrderInputInvalid):
            repo.save(source)
        for table in TABLES:
            assert ctx.session.scalar(text(f"SELECT count(*) FROM orders.{table}")) == 0
        with pytest.raises(IntegrityError) as exc, ctx.session.begin_nested():
            ctx.session.execute(
                text("""INSERT INTO orders.order_adjustments
                (id,store_id,order_id,position,kind,name,amount)
                VALUES (:id,:store,:order,2,'discount','x',10)"""),
                {"id": uuid4(), "store": b, "order": order.id},
            )
        assert exc.value.orig.sqlstate == "23503"
    with unit_of_work() as session:
        assert session.scalar(text("SELECT public.current_store_id()")) is None
        for table in TABLES:
            assert session.scalar(text(f"SELECT count(*) FROM orders.{table}")) == 0


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("other_store", [False, True], ids=["no_context", "other_store"])
def test_insert_requires_the_matching_store(table, other_store, stores, unit_of_work):
    a, b, user, menu = stores
    access = StoreAccess(unit_of_work)
    save(access, user, snapshot(a, menu))
    with access.open(user, a, Permission.ORDER_CREATE) as ctx:
        row = ctx.session.execute(text(f"SELECT * FROM orders.{table} LIMIT 1")).mappings().one()
        data = {k: v for k, v in row.items() if not k.endswith("_kst")}
        # 중복 키에 걸리지 않는 행을 만들어 A에서 삽입 가능한지 먼저 확인한다.
        data["id"] = uuid4()
        for key in ("order_no", "line_no", "position"):
            if key in data:
                data[key] = 10
        if "option_id" in data:
            data["option_id"] = uuid4()
        cols = ", ".join(data)
        params = ", ".join(f":{k}" for k in data)
        insert = text(f"INSERT INTO orders.{table} ({cols}) VALUES ({params})")
        point = ctx.session.begin_nested()
        ctx.session.execute(insert, data)
        point.rollback()
    with pytest.raises(ProgrammingError) as err:
        if other_store:
            with access.open(user, b, Permission.ORDER_CREATE) as ctx:
                assert ctx.session.scalar(text("SELECT public.current_store_id()")) == b
                ctx.session.execute(insert, data)
        else:
            with unit_of_work() as session:
                assert session.scalar(text("SELECT public.current_store_id()")) is None
                session.execute(insert, data)
    assert err.value.orig.sqlstate == "42501"


def test_downgrade_refuses_existing_order(stores, alembic_config, unit_of_work, migrator_engine):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)
    order = save(access, user, snapshot(a, menu))
    with pytest.raises(RuntimeError, match="orders records exist"):
        command.downgrade(alembic_config, "d8b6821ac353")
    with migrator_engine.connect() as c:
        assert (
            c.scalar(text("SELECT version_num FROM public.alembic_version"))
            == ScriptDirectory.from_config(alembic_config).get_current_head()
        )
        assert c.scalar(text("SELECT to_regnamespace('orders')")) is not None
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        assert OrderRepository(ctx).get(order.id).order.total_amount == order.total_amount


def test_empty_order_schema_can_be_rolled_back_and_reapplied(alembic_config, migrator_engine):
    try:
        command.downgrade(alembic_config, "d8b6821ac353")
        with migrator_engine.connect() as c:
            assert c.scalar(text("SELECT to_regnamespace('orders')")) is None
            assert (
                c.scalar(text("SELECT version_num FROM public.alembic_version")) == "d8b6821ac353"
            )
    finally:
        command.upgrade(alembic_config, "head")
    with migrator_engine.connect() as c:
        assert c.scalar(text("SELECT to_regclass('orders.orders')")) is not None


def test_outer_transaction_rollback_restores_all_rows_and_number(stores, unit_of_work):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)
    with (
        pytest.raises(RuntimeError, match="abort"),
        access.open(user, a, Permission.ORDER_CREATE) as ctx,
    ):
        saved = OrderRepository(ctx, clock=lambda: NOW).save(snapshot(a, menu))
        raise RuntimeError("abort")
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        assert OrderRepository(ctx).get(saved.id) is None
        for table in TABLES:
            assert ctx.session.scalar(text(f"SELECT count(*) FROM orders.{table}")) == 0
    assert save(access, user, snapshot(a, menu)).order_no == 1


def test_duplicate_daily_number_rejected_even_without_repository(stores, unit_of_work):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)
    save(access, user, snapshot(a, menu))
    with pytest.raises(IntegrityError) as err, access.open(user, a, Permission.ORDER_CREATE) as ctx:
        ctx.session.execute(
            text("""INSERT INTO orders.orders
            (id,store_id,business_date,order_no,status,channel,items_total_amount,total_amount,
             created_by_type,created_by_id,ordered_at,created_at,updated_at)
            SELECT :id,store_id,business_date,order_no,status,channel,
             items_total_amount,total_amount,
             created_by_type,created_by_id,ordered_at,created_at,updated_at FROM orders.orders
            WHERE store_id=:store"""),
            {"id": uuid4(), "store": a},
        )
    assert err.value.orig.diag.constraint_name == "order_number_per_day"


@pytest.mark.parametrize(
    ("field", "invalid"), [("name", "  "), ("option_group_name", "맛" * 41), ("quantity", 11)]
)
def test_db_rejects_out_of_contract_pos_option(stores, unit_of_work, field, invalid):
    a, _, user, menu = stores
    access = StoreAccess(unit_of_work)
    save(access, user, snapshot(a, menu))
    with access.open(user, a, Permission.ORDER_CREATE) as ctx:
        row = (
            ctx.session.execute(text("SELECT * FROM orders.order_item_options LIMIT 1"))
            .mappings()
            .one()
        )
        data = dict(row, id=uuid4(), option_id=uuid4(), position=9)
        data[field] = invalid
        with pytest.raises(IntegrityError) as err, ctx.session.begin_nested():
            ctx.session.execute(
                text("""INSERT INTO orders.order_item_options
             (id,store_id,order_item_id,position,option_group_id,option_group_name,
              price_rule,option_id,name,price_delta_amount,quantity)
             VALUES (:id,:store_id,:order_item_id,:position,:option_group_id,:option_group_name,
              :price_rule,:option_id,:name,:price_delta_amount,:quantity)"""),
                data,
            )
        assert err.value.orig.sqlstate == "23514"


def test_latest_accepted_follows_store_and_kst_cutoff(stores, unit_of_work):
    from restaurant.orders.public import business_date_of, latest_accepted_id

    a, b, user, menu = stores
    access = StoreAccess(unit_of_work)
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        cutoff = ctx.business_day_cutoff
    # Shift KST midnight + cutoff to UTC. The precise boundary starts the next day.
    at = datetime.combine(date(2026, 12, 19), cutoff, tzinfo=UTC) - timedelta(hours=9)
    before = at - timedelta(microseconds=1)
    first = save(access, user, snapshot(a, menu), before)
    other = uuid4()
    save(access, user, snapshot(b, other), before)
    second = save(access, user, snapshot(b, other), before)
    assert second.order_no > first.order_no
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        old = business_date_of(before, ctx.business_day_cutoff)
        new = business_date_of(at, ctx.business_day_cutoff)
        assert new == old + timedelta(days=1)
        assert latest_accepted_id(ctx, old) == first.id
        assert latest_accepted_id(ctx, new) is None
        assert (
            ctx.session.scalar(
                text("SELECT count(*) FROM orders.orders WHERE id=:id"), dict(id=second.id)
            )
            == 0
        )
    after = save(access, user, snapshot(a, menu), at)
    with access.open(user, b, Permission.ORDER_READ) as ctx:
        assert latest_accepted_id(ctx, old) == second.id
        assert latest_accepted_id(ctx, new) is None
    with access.open(user, a, Permission.ORDER_READ) as ctx:
        assert latest_accepted_id(ctx, old) == first.id
        assert latest_accepted_id(ctx, new) == after.id
