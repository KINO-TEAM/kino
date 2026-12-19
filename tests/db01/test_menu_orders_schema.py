"""DB-01: exercise the draft on kino_test, independently of product migrations."""

import json
from datetime import date, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.integration
HERE = Path(__file__).parent
SEED = HERE.parents[1] / "fixtures/seed/pizzanews-menu.json"
DAY = date(2026, 12, 19)


@pytest.fixture(scope="module")
def stores(migrator_engine):
    # CREATE without IF NOT EXISTS: never adopt or clean up someone else's schema.
    ids = [uuid4(), uuid4()]
    with migrator_engine.begin() as setup:
        assert setup.scalar(text("SELECT current_database()")) == "kino_test"
        setup.exec_driver_sql((HERE / "schema.sql").read_text(encoding="utf-8"))
        setup.execute(
            text("INSERT INTO access.stores (id, name, created_at) VALUES (:id, :name, now())"),
            [{"id": key, "name": f"DB01-{n}"} for n, key in enumerate(ids)],
        )
    try:
        yield ids
    finally:
        with migrator_engine.begin() as cleanup:
            cleanup.exec_driver_sql("DROP SCHEMA db01_orders, db01_catalog CASCADE")
            cleanup.execute(text("DELETE FROM access.stores WHERE id = ANY(:ids)"), {"ids": ids})


def use_store(db, store):
    db.execute(text("SELECT set_config('kino.store_id', :store, true)"), {"store": str(store)})


@pytest.fixture
def db(stores, app_engine):
    # All business rows are uncommitted. Closing the connection rolls back each example.
    with app_engine.connect() as conn:
        assert conn.scalar(text("SELECT current_user")) == "kino_app"
        use_store(conn, stores[0])
        yield conn


def create_order(db, store, number=1, day=DAY):
    key = uuid4()
    db.execute(
        text("""
        INSERT INTO db01_orders.orders
            (id, store_id, status, channel, order_no, fulfillment_type, items_total_amount,
             total_amount, payment_status, utensils_needed, ordered_at, business_date,
             created_by_type, created_by_id, created_at, updated_at)
        VALUES (:id, :store, 'accepted', 'pos', :number, 'takeout', 24000, 24000, 'unpaid', false,
                '2026-12-19 16:30:00+00', :day, 'user', :actor, now(), now())
    """),
        dict(id=key, store=store, number=number, day=day, actor=uuid4()),
    )
    return key


def add_line(db, store, order, quantity=2, total=24000, price=12000):
    db.execute(
        text("""
        INSERT INTO db01_orders.order_items
            (id, store_id, order_id, line_no, menu_item_id, name,
             base_price_amount, unit_price_amount, quantity, line_total_amount)
        VALUES (:id, :store, :order, 1, :item, '테스트 피자', :price, :price, :qty, :total)
    """),
        dict(
            id=uuid4(),
            store=store,
            order=order,
            item=uuid4(),
            price=price,
            qty=quantity,
            total=total,
        ),
    )


def test_number_is_unique_only_within_store_and_business_day(db, stores):
    a, b = stores
    create_order(db, a)
    with pytest.raises(IntegrityError) as exc, db.begin_nested():
        create_order(db, a)
    assert exc.value.orig.sqlstate == "23505"
    assert exc.value.orig.diag.constraint_name == "order_number_per_day"
    create_order(db, a, day=date(2026, 12, 20))
    use_store(db, b)
    create_order(db, b)


def test_kst_timestamp_and_order_snapshot_are_independent_of_catalog(db, stores):
    order = create_order(db, stores[0])
    add_line(db, stores[0], order)
    row = db.execute(
        text("""
        SELECT o.ordered_at_kst, o.business_date, o.utensils_needed, i.line_total_amount
        FROM db01_orders.orders o JOIN db01_orders.order_items i
          ON (i.store_id, i.order_id) = (o.store_id, o.id)
    """)
    ).one()
    assert tuple(row) == (datetime(2026, 12, 20, 1, 30), DAY, False, 24000)


@pytest.mark.parametrize(
    ("quantity", "price", "total", "constraint"),
    [
        (0, 12000, 0, "line_quantity"),
        (100, 12000, 1200000, "line_quantity"),
        (2, 12000, 23999, "line_total"),
        (1, -1, -1, "line_base_price"),
    ],
)
def test_invalid_line_is_rejected(db, stores, quantity, price, total, constraint):
    order = create_order(db, stores[0])
    with pytest.raises(IntegrityError) as exc:
        add_line(db, stores[0], order, quantity, total, price)
    assert exc.value.orig.sqlstate == "23514"
    assert exc.value.orig.diag.constraint_name == constraint


def test_order_cannot_be_attached_to_another_stores_line(db, stores):
    order = create_order(db, stores[0])
    use_store(db, stores[1])
    with pytest.raises(IntegrityError) as exc:
        add_line(db, stores[1], order)
    assert exc.value.orig.sqlstate == "23503"


def test_store_context_blocks_reads_and_writes_on_the_same_connection(db, stores):
    a, b = stores
    create_order(db, a)
    count = text("SELECT count(*) FROM db01_orders.orders")
    assert db.scalar(count) == 1
    use_store(db, "")
    assert db.scalar(count) == 0
    use_store(db, b)
    assert db.scalar(count) == 0
    assert db.execute(text("UPDATE db01_orders.orders SET version=version+1")).rowcount == 0
    with pytest.raises(ProgrammingError) as exc, db.begin_nested():
        create_order(db, a, number=2)
    assert exc.value.orig.sqlstate == "42501"
    use_store(db, a)
    assert db.scalar(text("SELECT version FROM db01_orders.orders")) == 1


def test_ledger_can_use_the_ordered_index_and_has_an_unpaid_filter(db, stores):
    create_order(db, stores[0])
    # Prove index eligibility on a tiny fixture, not the planner's production cost estimate.
    db.exec_driver_sql("SET LOCAL enable_seqscan = off")
    plan = db.scalar(
        text("""
        EXPLAIN (FORMAT JSON, COSTS OFF)
        SELECT id FROM db01_orders.orders WHERE store_id=:store AND business_date=:day
        ORDER BY ordered_at DESC, id DESC LIMIT 1
    """),
        dict(store=stores[0], day=DAY),
    )

    # RLS introduces a separate InitPlan and may wrap the index scan in a Result.
    def walk(node):
        yield node
        for child in node.get("Plans", []):
            yield from walk(child)

    nodes = list(walk(plan[0]["Plan"]))
    assert any(node.get("Index Name") == "ledger_by_day" for node in nodes)
    assert all(node["Node Type"] not in ("Sort", "Incremental Sort") for node in nodes)
    predicate = db.scalar(
        text("""
        SELECT pg_get_expr(indpred, indrelid) FROM pg_index
        WHERE indexrelid='db01_orders.unpaid_by_day'::regclass
    """)
    )
    assert "payment_status = 'unpaid'" in predicate


@pytest.fixture
def catalog(db, stores):
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    store = stores[0]
    db.execute(
        text("""
        INSERT INTO db01_catalog.menu_groups
            (store_id,id,name,description,sort_order,created_at,updated_at)
        VALUES (:store,:id,:name,:description,:sort_order,now(),now())
    """),
        [dict(g, store=store) for g in seed["menu_groups"]],
    )
    db.execute(
        text("""
        INSERT INTO db01_catalog.option_groups
            (store_id,id,name,min_select,max_select,price_rule,sort_order,created_at,updated_at)
        VALUES (:store,:id,:name,:min_select,:max_select,:price_rule,:sort_order,now(),now())
    """),
        [dict(g, store=store) for g in seed["option_groups"]],
    )
    db.execute(
        text("""
        INSERT INTO db01_catalog.options
            (store_id,id,option_group_id,name,price_delta_amount,sale_status,max_quantity,
             sort_order,created_at,updated_at)
        VALUES (:store,:id,:group,:name,:delta,:sale_status,:max_quantity,:sort_order,now(),now())
    """),
        [
            dict(o, store=store, group=g["id"], delta=o["price_delta"]["amount"])
            for g in seed["option_groups"]
            for o in g["options"]
        ],
    )
    db.execute(
        text("""
        INSERT INTO db01_catalog.menu_items
            (store_id,id,menu_group_id,name,description,price_amount,sale_status,
             sort_order,created_at,updated_at)
        VALUES (:store,:id,:menu_group_id,:name,:description,:amount,:sale_status,
                :sort_order,now(),now())
    """),
        [dict(m, store=store, amount=m["price"]["amount"]) for m in seed["menu_items"]],
    )
    db.execute(
        text("""
        INSERT INTO db01_catalog.menu_item_option_groups
            (store_id,menu_item_id,option_group_id,sort_order)
        VALUES (:store,:item,:group,:pos)
    """),
        [
            dict(store=store, item=m["id"], group=g, pos=pos)
            for m in seed["menu_items"]
            for pos, g in enumerate(m["option_group_ids"])
        ],
    )
    return seed


def test_menu_seed_round_trips_with_prices_and_group_order(db, catalog):
    for table in ("menu_groups", "menu_items", "option_groups"):
        assert db.scalar(text(f"SELECT count(*) FROM db01_catalog.{table}")) == len(catalog[table])
    prices = db.execute(text("SELECT id, price_delta_amount FROM db01_catalog.options")).all()
    assert dict(prices) == {
        UUID(o["id"]): o["price_delta"]["amount"]
        for g in catalog["option_groups"]
        for o in g["options"]
    }
    menus = db.execute(
        text("""
        SELECT m.id,m.price_amount,
               array_remove(array_agg(l.option_group_id ORDER BY l.sort_order),NULL)
        FROM db01_catalog.menu_items m LEFT JOIN db01_catalog.menu_item_option_groups l
          ON (m.store_id,m.id)=(l.store_id,l.menu_item_id)
        GROUP BY m.id
    """)
    )
    assert {key: (amount, groups) for key, amount, groups in menus} == {
        UUID(m["id"]): (m["price"]["amount"], [UUID(g) for g in m["option_group_ids"]])
        for m in catalog["menu_items"]
    }


@pytest.mark.parametrize("other_group", ["menu_groups", "option_groups"])
def test_other_store_group_cannot_be_linked(db, stores, catalog, other_group):
    use_store(db, stores[1])
    item = uuid4()
    db.execute(
        text("""
        INSERT INTO db01_catalog.menu_items
            (store_id,id,name,price_amount,sale_status,sort_order,created_at,updated_at)
        VALUES (:store,:id,'테스트',1000,'on_sale',0,now(),now())
    """),
        dict(store=stores[1], id=item),
    )
    assert db.scalar(text(f"SELECT count(*) FROM db01_catalog.{other_group}")) == 0
    statement = (
        "UPDATE db01_catalog.menu_items SET menu_group_id=:group WHERE id=:id AND store_id=:store"
        if other_group == "menu_groups"
        else "INSERT INTO db01_catalog.menu_item_option_groups "
        "(store_id,menu_item_id,option_group_id,sort_order) VALUES (:store,:id,:group,0)"
    )
    with pytest.raises(IntegrityError) as exc:
        db.execute(
            text(statement), dict(store=stores[1], id=item, group=catalog[other_group][0]["id"])
        )
    assert exc.value.orig.sqlstate == "23503"


def test_missing_platform_utensil_request_remains_unknown(db, stores):
    value = db.execute(
        text("""
        INSERT INTO db01_orders.orders
            (id, store_id, status, channel, order_no, fulfillment_type, items_total_amount,
             total_amount, payment_status, ordered_at, business_date, created_by_type,
             created_by_id, created_at, updated_at)
        VALUES (:id, :store, 'accepted', 'baemin', 1, 'delivery', 24000, 24000, 'paid',
                '2026-12-19 16:30:00+00', :day, 'system', :actor, now(), now())
        RETURNING utensils_needed
    """),
        dict(id=uuid4(), store=stores[0], day=DAY, actor=uuid4()),
    ).scalar_one()
    assert value is None


def test_draft_does_not_grant_access_to_contacts(db):
    assert not db.scalar(
        text("""
        SELECT has_table_privilege(current_user,'db01_orders.order_contacts','SELECT, INSERT')
    """)
    )


def test_draft_enables_a_store_policy_on_every_table(db):
    policies = db.execute(
        text("""
        SELECT c.relname, c.relrowsecurity, p.polname, p.polcmd,
               p.polqual IS NOT NULL, p.polwithcheck IS NOT NULL
          FROM pg_class c
          JOIN pg_namespace n ON n.oid=c.relnamespace
          LEFT JOIN pg_policy p ON p.polrelid=c.oid
         WHERE n.nspname IN ('db01_catalog', 'db01_orders') AND c.relkind='r'
    """)
    ).all()
    assert len(policies) == 10
    for table, *policy in policies:
        assert policy == [True, "store_isolation", "*", True, True], table


def test_every_granted_table_hides_and_rejects_other_stores_rows(db, stores, catalog):
    a, b = stores
    add_line(db, a, create_order(db, a))
    for table in (
        "db01_catalog.menu_groups",
        "db01_catalog.menu_items",
        "db01_catalog.option_groups",
        "db01_catalog.options",
        "db01_catalog.menu_item_option_groups",
        "db01_orders.orders",
        "db01_orders.order_items",
    ):
        use_store(db, a)
        assert db.scalar(
            text("SELECT has_table_privilege(current_user, :table, 'INSERT')"), {"table": table}
        ), table
        row = db.execute(text(f"SELECT * FROM {table} LIMIT 1")).mappings().one()
        # Replay the valid A row as B. Only the fixture's own non-generated columns are writable.
        data = {key: value for key, value in row.items() if not key.endswith("_kst")}
        names = ", ".join(data)
        params = ", ".join(f":{key}" for key in data)
        use_store(db, b)
        assert db.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        with pytest.raises(ProgrammingError) as exc, db.begin_nested():
            db.execute(text(f"INSERT INTO {table} ({names}) VALUES ({params})"), data)
        assert exc.value.orig.sqlstate == "42501", table
