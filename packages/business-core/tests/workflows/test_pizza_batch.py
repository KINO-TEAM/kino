from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money
from restaurant.workflows.pizza_batch import Approval, Price, apply_prices, preview

from fixtures.atomic import Store

A, B, OWNER, X, Y, Z = (UUID(int=n) for n in range(1, 7))


def make_store():
    db = Store({(A, OWNER), (B, OWNER)}, datetime(2026, 1, 1, tzinfo=UTC))
    for s in (A, B):
        for ref, channel, size in [(X, "pos", "L"), (Y, "baemin", "R"), (Z, "pos", "R")]:
            db.save(s, "price", ref, Price(s, ref, "pizza", channel, size, 1, Money.won(9000)))
    return db, db.session(A, OWNER), db.session(B, OWNER)


def approve(db, plan):
    db.save(plan.store, "price-approval", OWNER, Approval(plan, db.now + timedelta(minutes=1)))


def test_expired_approval_cannot_change_prices():
    db, a, _ = make_store()
    plan = preview(a, (X,), Money.won(1000))
    approve(db, plan)
    db.now += timedelta(minutes=1)
    with pytest.raises(PermissionError):
        apply_prices(a, plan, "late")
    assert db.load(A, "price", X) == plan.before[0]


def test_scope_approval_subset_and_retry():
    db, a, b = make_store()
    for session in (a, b):
        plan = preview(session, (X, Y), Money.won(1000))
        assert [(r.channel, r.size, r.price.amount) for r in plan.after] == [
            ("pos", "L", 10000),
            ("baemin", "R", 10000),
        ]
        with pytest.raises(PermissionError):
            apply_prices(b if session == a else a, plan, "price")
        with pytest.raises(PermissionError):
            apply_prices(session, plan, "price")
        approve(db, plan)
        assert apply_prices(session, plan, "price") == apply_prices(session, plan, "price") == plan
        assert db.load(session.store, "price", Z).version == 1
        assert plan.before[0].price.amount == 9000
        with pytest.raises(KeyReused):
            apply_prices(session, preview(session, (Z,), Money.won(1)), "price")
    assert len(db.audit) == 2


@pytest.mark.parametrize("kind", ["side", "topping", "set", "option"])
def test_never_include_other_categories(kind):
    db, a, _ = make_store()
    db.save(A, "price", Y, replace(db.load(A, "price", Y), kind=kind))
    for ids in ((X, Y), (X, X), (X, UUID(int=99))):
        with pytest.raises(BusinessRejected):
            preview(a, ids, Money.won(1000))


def test_version_change_and_midwrite_rejection():
    db, a, _ = make_store()
    plan = preview(a, (X, Y), Money.won(1000))
    approve(db, plan)
    db.save(A, "price", Y, replace(plan.before[1], version=2))
    with pytest.raises(BusinessRejected, match="STALE"):
        apply_prices(a, plan, "old")
    db.save(A, "price", Y, plan.before[1])
    save = db.save

    def fail(s, kind, ref, row):
        if ref == Y:
            raise BusinessRejected("BLOCKED")
        save(s, kind, ref, row)

    db.save = fail
    with pytest.raises(BusinessRejected, match="BLOCKED"):
        apply_prices(a, plan, "new")
    assert db.load(A, "price", X) == plan.before[0]
    assert db.audit[-1][3] == "BLOCKED"
    db.save = save
    assert apply_prices(a, plan, "new") == plan
    assert tuple(db.load(A, "price", ref) for ref in (X, Y)) == plan.after


def test_approval_cannot_expand_and_snapshot_preserves_price():
    from types import SimpleNamespace

    from restaurant.access.public import Role
    from restaurant.orders.public import calculate, quote

    db, a, _ = make_store()

    def order():
        return calculate(
            SimpleNamespace(role=Role.OWNER, store_id=A),
            [dict(menu_item_id=str(X), quantity=1)],
            {
                X: dict(
                    name="pizza",
                    price=db.load(A, "price", X).price,
                    groups=[],
                    sale_status="on_sale",
                )
            },
        )

    with a.transaction(A, OWNER, "sim.order.save") as tx:
        tx.save(A, "order", Z, order())
    plan = preview(a, (X,), Money.won(1000))
    approve(db, plan)
    with pytest.raises(PermissionError):
        apply_prices(a, preview(a, (X, Y), Money.won(1000)), "extra")
    apply_prices(a, plan, "ok")
    with a.transaction(A, OWNER, "sim.order.read") as tx:
        reloaded = quote(tx.load(A, "order", Z))
    assert reloaded["items"][0]["unit_price"]["amount"] == reloaded["total"]["amount"] == 9000
    assert quote(order())["total"]["amount"] == 10000


def test_restored_rows_do_not_revive_a_consumed_approval():
    db, a, _ = make_store()
    plan = preview(a, (X,), Money.won(1000))
    approve(db, plan)
    apply_prices(a, plan, "first")
    db.save(A, "price", X, plan.before[0])
    with pytest.raises(PermissionError):
        apply_prices(a, plan, "second")
    assert db.load(A, "price", X) == plan.before[0]


def test_no_invalid_price_or_empty_batch():
    from restaurant.shared.money import MoneyError

    db, a, _ = make_store()
    with pytest.raises(MoneyError):
        Money.won(-1)
    for ids, delta in [((), Money.won(1)), ((X,), Money.won(0)), ((X,), 1000)]:
        with pytest.raises(BusinessRejected, match="INVALID_TARGET"):
            preview(a, ids, delta)
    with pytest.raises(BusinessRejected, match="OVERFLOW"):
        preview(a, (X,), Money.won(2**63 - 9000))
    assert not db.keys and not db.audit
