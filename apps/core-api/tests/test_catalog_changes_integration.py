"""Restricted PostgreSQL role only. Never grant privileges in a test."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from core_api.rest.catalog_changes import create_catalog_changes_router
from restaurant.catalog.public import CatalogPolicy, CatalogVariant, PriceApproval
from sqlalchemy import text

pytestmark = pytest.mark.integration
KRW = {"currency": "KRW", "amount": 18000}
INCREASE = dict(KRW, amount=1000)


def post(c, path, data, key=None):
    return c.post(path, json=data, headers={"Idempotency-Key": key or str(uuid4())})


@pytest.fixture
def changes(catalog, members):
    c, root = catalog
    variants, approvals = {}, {}
    policy = CatalogPolicy(
        lambda store, actor: actor in members.values(),
        lambda store, item: variants.get((store, item)),
        lambda store, actor, proof: approvals.get((store, actor, proof)),
    )
    c.app.include_router(create_catalog_changes_router(policy))

    def add(size, kind="pizza"):
        response = post(c, root + "/menu-items", dict(name="합성 메뉴", price=KRW))
        assert response.status_code == 201
        item = UUID(response.json()["id"])
        store = members["store"]
        variants[store, item] = CatalogVariant(store, item, kind, "counter", size)
        return str(item)

    def approve(plan):
        store, actor, proof = members["store"], members["owner"], uuid4()
        approvals[store, actor, proof] = PriceApproval(
            proof,
            store,
            actor,
            PriceApproval.digest(plan, c.app.state.input_hasher),
            datetime(2099, 1, 1, tzinfo=UTC),
        )
        return dict(plan=plan, approval_id=str(proof))

    return c, root, add, approve


def preview(c, root, *ids):
    return c.post(
        root + "/catalog/pizza-prices/quote", json=dict(menu_item_ids=list(ids), increase=INCREASE)
    )


def writable(c):
    with c.app.state.unit_of_work() as db:
        return db.scalar(
            text("""
            SELECT bool_and(has_column_privilege('catalog.menu_items', col, 'UPDATE'))
            FROM unnest(ARRAY['price_amount','sale_status','version','updated_at']) AS cols(col)
        """)
        )


@pytest.fixture
def enabled(changes):
    if not writable(changes[0]):
        pytest.skip("Existing role lacks approved menu UPDATE privileges")
    return changes


def test_quote_access_isolation_and_mixed_targets(changes, members):
    c, root, add, _ = changes
    item = add("L")
    result = preview(c, root, item)
    assert result.status_code == 200
    assert result.json()["items"][0]["new_price"]["amount"] == 19000
    for kind in ("set", "side", "topping"):
        assert preview(c, root, item, add("S", kind)).status_code == 422
    assert preview(c, f"/v1/stores/{members['other']}", item).status_code == 404
    staff = c.app.state.token_verifier.issue(members["staff"])
    c.headers["Authorization"] = "Bearer " + staff
    assert preview(c, root, item).status_code == 403
    assert post(c, root + "/catalog/changes", dict(plan=result.json())).status_code == 403


def test_rejected_price_change_binds_key_but_has_no_business_writes(
    changes, members, migrator_engine
):
    c, root, add, approve = changes
    item = add("L")
    path = root + "/catalog/changes"
    plan = preview(c, root, item).json()
    denial = post(c, path, dict(plan=plan), "bound")
    assert (denial.status_code, denial.json()["code"]) == (403, "APPROVAL_REQUIRED")
    body = approve(plan)
    assert post(c, path, body, "bound").json()["code"] == "IDEMPOTENCY_KEY_REUSED"
    if not writable(c):
        assert post(c, path, body).status_code == 503
    assert c.get(root + "/menu-items/" + item).json()["version"] == 1
    with migrator_engine.connect() as db:
        assert (
            db.scalar(
                text(
                    "SELECT count(*) FROM shared.audit_entries WHERE store_id=:s "
                    "AND operation='catalog.change.apply'"
                ),
                {"s": members["store"]},
            )
            == 0
        )


def test_batch_replay_audit_new_quote_and_existing_order(enabled, members, migrator_engine):
    c, root, add, approve = enabled
    first, second = add("M"), add("L")
    orders = root + "/orders"
    order = dict(items=[dict(menu_item_id=first, quantity=1)])
    saved = post(c, orders, order).json()
    plan = preview(c, root, first, second).json()
    body = approve(plan)
    path = root + "/catalog/changes"
    applied = post(c, path, body, "confirmed")
    assert applied.status_code == 200
    assert [line["new_version"] for line in applied.json()["items"]] == [2, 2]
    replay = post(c, path, body, "confirmed")
    assert replay.headers["Idempotent-Replayed"] == "true" and replay.json() == applied.json()
    assert post(c, path, body).status_code == 412
    assert c.post(orders + "/quote", json=order).json()["total"]["amount"] == 19000
    assert c.get(orders + "/" + saved["id"]).json()["items"][0]["unit_price"] == KRW
    with migrator_engine.connect() as db:
        row = db.execute(
            text(
                "SELECT actor_id, approval_id FROM shared.audit_entries "
                "WHERE store_id=:s AND operation='catalog.change.apply'"
            ),
            {"s": members["store"]},
        ).one()
        assert tuple(row) == (members["owner"], UUID(body["approval_id"]))


def test_concurrent_sellout_invalidates_whole_price_batch(enabled):
    c, root, add, approve = enabled
    first, second = add("M"), add("L")
    plan = preview(c, root, first, second).json()
    body = approve(plan)
    line = dict(
        plan["items"][1], new_price=KRW, new_sale_status="sold_out", channel=None, size=None
    )
    sale = dict(plan=dict(plan, items=[line], increase=None))
    path = root + "/catalog/changes"
    barrier = Barrier(2)

    def submit(key):
        barrier.wait(timeout=10)
        return post(c, path, sale, key).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, ["left", "right"])) == [200, 412]
    assert post(c, path, body).status_code == 412
    assert c.get(root + "/menu-items/" + first).json()["price"] == KRW
    order = dict(items=[dict(menu_item_id=second, quantity=1)])
    assert post(c, root + "/orders", order).json()["code"] == "MENU_ITEM_SOLD_OUT"


def test_foreign_target_is_indistinguishable_from_missing_and_unchanged(
    changes, members, migrator_engine
):
    c, root, add, _ = changes
    foreign = uuid4()
    params = {"store": members["other"], "id": foreign}
    with migrator_engine.begin() as db:
        db.execute(
            text("""
            INSERT INTO catalog.menu_items
                (id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at)
            VALUES (:id,:store,'B',18000,'on_sale',0,now(),now())
        """),
            params,
        )
    own = add("M")
    plan = c.post(
        root + f"/catalog/menu-items/{own}/quote", json={"new_sale_status": "sold_out"}
    ).json()
    for item in (foreign, uuid4()):
        plan["items"][0]["menu_item_id"] = str(item)
        assert preview(c, root, str(item)).status_code == 404
        failure = post(c, root + "/catalog/changes", dict(plan=plan))
        assert (failure.status_code, failure.json()["code"]) == (404, "MENU_ITEM_NOT_FOUND")
    with migrator_engine.connect() as db:
        row = db.execute(
            text(
                "SELECT version, sale_status FROM catalog.menu_items "
                "WHERE store_id=:store AND id=:id"
            ),
            params,
        ).one()
        assert tuple(row) == (1, "on_sale")


def test_same_key_race_for_one_price_increase(enabled):
    c, root, add, approve = enabled
    item = add("M")
    plan = c.post(
        root + f"/catalog/menu-items/{item}/quote", json={"new_price": dict(KRW, amount=21000)}
    ).json()
    assert plan["items"][0]["channel"] == "counter"
    body = approve(plan)
    path = root + "/catalog/changes"
    barrier = Barrier(2)

    def submit(_):
        barrier.wait(timeout=10)
        return post(c, path, body, "one-price")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, range(2)))
    replay = post(c, path, body, "one-price")
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert (
        sum(r.status_code == 200 and "Idempotent-Replayed" not in r.headers for r in results) == 1
    )
    for result in results:
        if result.status_code == 409:
            assert result.json()["code"] == "IDEMPOTENCY_IN_PROGRESS"
        else:
            assert result.status_code == 200 and result.json() == replay.json()
    saved = c.get(root + "/menu-items/" + item).json()
    assert saved["version"] == 2 and saved["price"]["amount"] == 21000


def test_audit_insert_failure_rolls_back_batch_and_receipt(enabled, migrator_engine, members):
    from sqlalchemy import Engine, event

    c, root, add, approve = enabled
    ids = [add("M"), add("L")]
    body = approve(preview(c, root, *ids).json())
    path = root + "/catalog/changes"

    def fail_audit(conn, cursor, statement, parameters, context, many):
        if statement.startswith("INSERT INTO shared.audit_entries "):
            conn.exec_driver_sql("SELECT 1/0")

    event.listen(Engine, "before_cursor_execute", fail_audit)
    try:
        assert post(c, path, body, "audit-failure").status_code == 500
    finally:
        event.remove(Engine, "before_cursor_execute", fail_audit)
    for item in ids:
        saved = c.get(root + "/menu-items/" + item).json()
        assert saved["version"] == 1 and saved["price"] == KRW
    with migrator_engine.connect() as db:
        assert (
            db.scalar(
                text(
                    "SELECT count(*) FROM shared.idempotency_records WHERE store_id=:s "
                    "AND operation='catalog.change.apply'"
                ),
                {"s": members["store"]},
            )
            == 0
        )
    retry = post(c, path, body, "audit-failure")
    assert retry.status_code == 200 and "Idempotent-Replayed" not in retry.headers


def test_server_catalog_switch_is_explicit(migrated_database):
    from core_api.main import create_app

    path = "/v1/stores/{store_id}/catalog/changes"
    assert path not in create_app(migrated_database).openapi()["paths"]
    policy = CatalogPolicy(lambda *_: False, lambda *_: None, lambda *_: None)
    app = create_app(migrated_database, catalog_policy=policy)
    assert "post" in app.openapi()["paths"][path]


def test_sale_window_and_channel_results_use_the_authenticated_store(
    catalog, members, migrator_engine, unit_of_work
):
    from dataclasses import replace

    from restaurant.access.public import AuthenticatedUser, StoreAccess
    from restaurant.catalog.public import CatalogChanges, CatalogService, ChannelResult
    from restaurant.shared.idempotency import BusinessRejected

    c, root = catalog
    store, other = members["store"], members["other"]
    own = UUID(
        post(c, root + "/menu-items", dict(name="A", price=KRW, sale_status="sold_out")).json()[
            "id"
        ]
    )
    foreign = uuid4()
    with migrator_engine.begin() as db:
        db.execute(
            text("""
            INSERT INTO catalog.menu_items
                (id,store_id,name,price_amount,sale_status,sort_order,created_at,updated_at)
            VALUES (:id,:store,'B',18000,'sold_out',0,now(),now())
        """),
            dict(id=foreign, store=other),
        )
        db.execute(
            text("UPDATE access.stores SET business_day_cutoff='04:30' WHERE id=:store"),
            dict(store=store),
        )

    owner = members["owner"]
    variant = CatalogVariant(store, own, "pizza", "counter", "L")
    policy = CatalogPolicy(
        lambda s, actor: (s, actor) == (store, owner),
        lambda s, i: variant,
        lambda *_: None,
    )
    svc = CatalogService(StoreAccess(unit_of_work), AuthenticatedUser(owner), store)
    now = datetime(2026, 12, 28, 17, tzinfo=UTC)
    desk = CatalogChanges(svc, policy, clock=lambda: now)
    window = desk.plan_reopening(own, 1, mode="today")
    assert window.due == datetime(2026, 12, 28, 19, 30, tzinfo=UTC)
    assert desk.reopening_quote(window) is None
    assert (
        replace(desk, clock=lambda: window.due).reopening_quote(window)["items"][0][
            "new_sale_status"
        ]
        == "on_sale"
    )
    assert desk.channel_actions({own: None}) == {own: "recheck"}

    for missing in (foreign, uuid4()):
        with pytest.raises(BusinessRejected, match="MENU_ITEM_NOT_FOUND"):
            desk.plan_reopening(missing, 1)
        with pytest.raises(BusinessRejected, match="MENU_ITEM_NOT_FOUND"):
            desk.channel_actions({own: None, missing: None})
    from restaurant.access.public import PermissionDeniedError

    assert desk.opening_stock() == (window.offer,)
    (plan,) = desk.opening_quotes((window.offer,))
    assert plan["items"][0]["new_sale_status"] == "on_sale"
    assert desk.opening_stock() == (window.offer,)
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        desk.opening_quotes((replace(window.offer, version=2),))
    for invalid in ((), (window.offer, window.offer)):
        with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
            desk.opening_quotes(invalid)
    denied = replace(desk, policy=replace(policy, is_manager=lambda *_: False))
    with pytest.raises(PermissionDeniedError):
        denied.opening_stock()
    with pytest.raises(PermissionDeniedError):
        denied.opening_quotes((window.offer,))
    # Repository.targets acquires locks by ID, then returns [found[i] for i in ids].
    second = post(c, root + "/menu-items", dict(name="A2", price=KRW, sale_status="sold_out"))
    assert second.status_code == 201
    reverse_ids = tuple(sorted(desk.opening_stock(), key=lambda row: row.item, reverse=True))
    assert len(reverse_ids) == 2 and reverse_ids[0].item > reverse_ids[1].item
    plans = desk.opening_quotes(reverse_ids)
    assert [p["items"][0]["menu_item_id"] for p in plans] == [str(o.item) for o in reverse_ids]
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        desk.opening_quotes((reverse_ids[0], replace(reverse_ids[1], version=2)))

    foreign_offer = replace(window.offer, store=other, item=foreign)
    with pytest.raises(PermissionError):
        desk.opening_quotes((window.offer, foreign_offer))
    with pytest.raises(PermissionError):
        desk.reopening_quote(replace(window, offer=foreign_offer))
    with pytest.raises(PermissionError):
        desk.channel_actions({own: ChannelResult(foreign_offer, "counter", "L", "applied")})
    bad = replace(policy, variant=lambda *_: replace(variant, store_id=other))
    with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
        replace(desk, policy=bad).channel_actions({own: None})
