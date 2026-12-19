"""CAT-01: 실제 매장 권한을 거쳐 독립된 세션에서 등록·재조회한다."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from restaurant.access.public import (
    AuthenticatedUser,
    Permission,
    PermissionDeniedError,
    StoreAccess,
)
from restaurant.catalog.domain.menu_group import MenuGroupError
from restaurant.catalog.domain.menu_item import NewMenuItem, SaleStatus
from restaurant.catalog.domain.options import NewOption, OptionError
from restaurant.catalog.repository import CatalogRepository
from restaurant.shared.money import Money
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 18, 16, 30, tzinfo=UTC)
TABLES = ("menu_item_option_groups", "options", "option_groups", "menu_items", "menu_groups")


@pytest.fixture
def stores(migrator_engine):
    a, b, user = uuid4(), uuid4(), uuid4()
    with migrator_engine.begin() as conn:
        conn.execute(
            text("INSERT INTO access.users(id,display_name,created_at) VALUES (:u,'CAT',now())"),
            {"u": user},
        )
        for key in (a, b):
            conn.execute(
                text("INSERT INTO access.stores(id,name,created_at) VALUES (:id,'CAT',now())"),
                {"id": key},
            )
            conn.execute(
                text(
                    "INSERT INTO access.memberships(store_id,user_id,role,created_at) "
                    "VALUES (:id,:u,'owner',now())"
                ),
                {"id": key, "u": user},
            )
    try:
        yield a, b, AuthenticatedUser(user)
    finally:
        with migrator_engine.begin() as conn:
            for table in TABLES:
                if conn.scalar(text("SELECT to_regclass(:table)"), {"table": f"catalog.{table}"}):
                    conn.execute(
                        text(f"DELETE FROM catalog.{table} WHERE store_id IN (:a,:b)"),
                        {"a": a, "b": b},
                    )
            conn.execute(text("DELETE FROM access.memberships WHERE user_id=:u"), {"u": user})
            conn.execute(text("DELETE FROM access.users WHERE id=:u"), {"u": user})
            conn.execute(text("DELETE FROM access.stores WHERE id IN (:a,:b)"), {"a": a, "b": b})


def test_database_rejects_negative_price(stores, unit_of_work):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        with pytest.raises(IntegrityError) as err, ctx.session.begin_nested():
            ctx.session.execute(
                text("""INSERT INTO catalog.menu_items
                (id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at)
                VALUES (:item,:store,'pizza',-1,'on_sale',0,now(),now())"""),
                {"item": uuid4(), "store": a},
            )
        assert err.value.orig.sqlstate == "23514"


def pizza():
    return NewMenuItem.create(name="콤비", price=Money.won(18000))


@pytest.fixture
def saved(stores, unit_of_work):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        repo = CatalogRepository(ctx, clock=lambda: NOW)
        group = repo.add_menu_group("피자", description="매장 전용")
        dough = repo.add_option_group(
            "도우",
            min_select=1,
            max_select=1,
            options=[
                NewOption("기본", Money.won(0)),
                NewOption("치즈", Money.won(2000), sale_status=SaleStatus.SOLD_OUT),
            ],
        )
        extra = repo.add_option_group(
            "추가",
            min_select=0,
            max_select=2,
            options=[NewOption("피클", Money.won(500), max_quantity=2)],
        )
        item = repo.add_item(pizza(), menu_group_id=group.id, option_group_ids=[extra.id, dough.id])
        return group.id, item.id, dough.id, extra.id


def test_read_committed_item_in_link_order(stores, saved, unit_of_work):
    a, _, user = stores
    group, item, dough, extra = saved
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_READ) as ctx:
        detail = CatalogRepository(ctx).get_item(item)
        assert detail.group.id == group and detail.group.description == "매장 전용"
        assert (detail.item.name, detail.item.price_amount, detail.item.version) == (
            "콤비",
            Money.won(18000),
            1,
        )
        assert detail.item.created_at == NOW
        assert detail.item.created_at_kst == datetime(2026, 12, 19, 1, 30)
        assert [g.group.id for g in detail.option_groups] == [extra, dough]
        assert [o.name for o in detail.option_groups[1].options] == ["기본", "치즈"]
        assert detail.option_groups[1].options[1].price_delta_amount == Money.won(2000)
        assert detail.option_groups[1].options[1].sale_status == "sold_out"
        assert detail.option_groups[0].options[0].max_quantity == 2


def test_second_store_sees_only_its_own_menu_and_no_unscoped_rows(stores, saved, unit_of_work):
    _, b, user = stores
    with StoreAccess(unit_of_work).open(user, b, Permission.MENU_WRITE) as ctx:
        repo = CatalogRepository(ctx)
        assert repo.get_item(saved[1]) is None
        for table in TABLES:
            assert ctx.session.scalar(text(f"SELECT count(*) FROM catalog.{table}")) == 0
        own = repo.add_item(pizza())
        assert own.sort_order == 0
        assert repo.get_item(own.id).group is None
        assert not repo.get_item(own.id).option_groups
    with unit_of_work() as session:
        for table in TABLES:
            assert session.scalar(text(f"SELECT count(*) FROM catalog.{table}")) == 0


@pytest.mark.parametrize("target", ["menu_group", "option_group"])
def test_cross_store_relationship_rolls_back_menu(stores, saved, unit_of_work, target):
    _, b, user = stores
    access = StoreAccess(unit_of_work)
    other_group, _, other_options, _ = saved
    with pytest.raises(IntegrityError) as err, access.open(user, b, Permission.MENU_WRITE) as ctx:
        if target == "menu_group":
            CatalogRepository(ctx).add_item(pizza(), menu_group_id=other_group)
        else:
            CatalogRepository(ctx).add_item(pizza(), option_group_ids=[other_options])
    assert err.value.orig.sqlstate == "23503"
    with access.open(user, b, Permission.MENU_READ) as ctx:
        assert ctx.session.scalar(text("SELECT count(*) FROM catalog.menu_items")) == 0


def test_duplicate_link_is_rejected(stores, saved, unit_of_work):
    a, _, user = stores
    with (
        pytest.raises(IntegrityError) as err,
        StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx,
    ):
        CatalogRepository(ctx).add_item(pizza(), option_group_ids=[saved[2], saved[2]])
    assert err.value.orig.sqlstate == "23505"


def test_app_cannot_insert_for_another_store(stores, unit_of_work):
    a, b, user = stores
    with (
        pytest.raises(ProgrammingError) as err,
        StoreAccess(unit_of_work).open(user, b, Permission.MENU_WRITE) as ctx,
    ):
        ctx.session.execute(
            text("""INSERT INTO catalog.menu_groups
            (id,store_id,name,sort_order,created_at,updated_at)
            VALUES (:id,:store,'X',0,now(),now())"""),
            {"id": uuid4(), "store": a},
        )
    assert err.value.orig.sqlstate == "42501"


def test_negative_option_delta_is_rejected(stores, saved, unit_of_work):
    a, _, user = stores
    with (
        pytest.raises(IntegrityError) as err,
        StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx,
    ):
        ctx.session.execute(
            text("""INSERT INTO catalog.options
            (id,store_id,option_group_id,name,price_delta_amount,sale_status,sort_order,created_at,updated_at)
            VALUES (:id,:store,:group,'X',-1,'on_sale',5,now(),now())"""),
            {"id": uuid4(), "store": a, "group": saved[2]},
        )
    assert err.value.orig.sqlstate == "23514"


def test_downgrade_preserves_nonempty_catalog(stores, saved, alembic_config, unit_of_work):
    a, _, user = stores
    with pytest.raises(RuntimeError, match="catalog records exist"):
        command.downgrade(alembic_config, "fcc0ab9b9982")
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_READ) as ctx:
        assert CatalogRepository(ctx).get_item(saved[1]) is not None


def test_empty_catalog_can_be_removed_and_recreated(alembic_config, migrator_engine):
    try:
        command.downgrade(alembic_config, "fcc0ab9b9982")
        with migrator_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regnamespace('catalog')")) is None
            assert (
                conn.scalar(text("SELECT version_num FROM public.alembic_version"))
                == "fcc0ab9b9982"
            )
    finally:
        command.upgrade(alembic_config, "head")
    with migrator_engine.connect() as conn:
        assert conn.scalar(text("SELECT to_regclass('catalog.menu_items')")) is not None


@pytest.mark.parametrize("options", [[], [NewOption("피클", Money.won(0))]])
def test_insufficient_option_capacity_leaves_no_group(stores, unit_of_work, options):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        with pytest.raises(OptionError):
            CatalogRepository(ctx).add_option_group(
                "추가", min_select=0, max_select=2, options=options
            )
        assert ctx.session.scalar(text("SELECT count(*) FROM catalog.option_groups")) == 0


def test_existing_rows_are_read_only_for_app(stores, saved, unit_of_work):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        for table in TABLES:
            assert not ctx.session.scalar(
                text("SELECT has_table_privilege(current_user,:table,'UPDATE, DELETE, TRUNCATE')"),
                {"table": f"catalog.{table}"},
            )


def test_staff_may_read_but_not_add(stores, saved, migrator_engine, unit_of_work):
    a, _, user = stores
    with migrator_engine.begin() as conn:
        conn.execute(
            text("UPDATE access.memberships SET role='staff' WHERE store_id=:a AND user_id=:u"),
            {"a": a, "u": user.id},
        )
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_READ) as ctx:
        repo = CatalogRepository(ctx)
        assert repo.get_item(saved[1]) is not None
        with pytest.raises(PermissionDeniedError):
            repo.add_item(pizza())


def test_option_cannot_target_group_in_another_store(stores, saved, unit_of_work):
    _, b, user = stores
    with (
        pytest.raises(IntegrityError) as err,
        StoreAccess(unit_of_work).open(user, b, Permission.MENU_WRITE) as ctx,
    ):
        ctx.session.execute(
            text("""INSERT INTO catalog.options
            (id,store_id,option_group_id,name,price_delta_amount,sale_status,sort_order,created_at,updated_at)
            VALUES (:id,:store,:group,'X',0,'on_sale',5,now(),now())"""),
            {"id": uuid4(), "store": b, "group": saved[2]},
        )
    assert err.value.orig.sqlstate == "23503"


def test_bad_price_rule_is_a_field_error_before_sql(stores, unit_of_work):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        with pytest.raises(OptionError) as err:
            CatalogRepository(ctx).add_option_group(
                "도우",
                min_select=1,
                max_select=1,
                price_rule="avg",
                options=[NewOption("기본", Money.won(0))],
            )
        assert err.value.field == "price_rule"
        assert ctx.session.scalar(text("SELECT count(*) FROM catalog.option_groups")) == 0


@pytest.mark.parametrize("table", TABLES)
def test_unscoped_app_cannot_insert(table, stores, saved, unit_of_work):
    a, _, user = stores
    # 정상 입력을 같은 계정의 매장 문맥 없는 트랜잭션에서 재사용한다.
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_READ) as ctx:
        row = ctx.session.execute(text(f"SELECT * FROM catalog.{table} LIMIT 1")).mappings().one()
    data = {k: v for k, v in row.items() if not k.endswith("_kst")}
    cols = ", ".join(data)
    values = ", ".join(f":{key}" for key in data)
    with unit_of_work() as session:
        assert session.scalar(text("SELECT public.current_store_id()")) is None
        assert session.scalar(
            text("SELECT has_table_privilege(current_user,:name,'INSERT')"),
            {"name": f"catalog.{table}"},
        )
        with pytest.raises(ProgrammingError) as err, session.begin_nested():
            session.execute(text(f"INSERT INTO catalog.{table} ({cols}) VALUES ({values})"), data)
        assert err.value.orig.sqlstate == "42501"


@pytest.mark.parametrize(
    ("name", "description", "field"),
    [("  ", None, "name"), ("그" * 41, None, "name"), ("그룹", "설" * 201, "description")],
)
def test_invalid_menu_group_reports_field_without_insert(
    stores, unit_of_work, name, description, field
):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        with pytest.raises(MenuGroupError) as err:
            CatalogRepository(ctx).add_menu_group(name, description=description)
        assert err.value.field == field
        assert ctx.session.scalar(text("SELECT count(*) FROM catalog.menu_groups")) == 0


def test_menu_group_trims_name_and_preserves_full_description(stores, unit_of_work):
    a, _, user = stores
    with StoreAccess(unit_of_work).open(user, a, Permission.MENU_WRITE) as ctx:
        group = CatalogRepository(ctx).add_menu_group(
            "  " + "그" * 40 + " ", description="설" * 200
        )
        ctx.session.refresh(group)
        assert group.name == "그" * 40 and group.description == "설" * 200
