from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money
from restaurant.workflows.pizza_batch import Price, apply_prices, preview

from fixtures.atomic import Store

A, B, OWNER, X, Y, Z = (UUID(int=n) for n in range(1, 7))


def setup():
    db = Store({(A, OWNER), (B, OWNER)}, datetime(2026, 1, 1, tzinfo=UTC), approvals={})
    for s in (A, B):
        for ref, channel, size in [(X, "pos", "L"), (Y, "baemin", "R"), (Z, "pos", "R")]:
            db.save(s, "price", ref, Price(s, ref, "pizza", channel, size, 1, Money.won(9000)))
    return db, db.session(A, OWNER), db.session(B, OWNER)


def test_scope_approval_subset_and_retry():
    db, a, b = setup()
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
        db.settings["approvals"][session.store, OWNER] = plan
        assert apply_prices(session, plan, "price") == apply_prices(session, plan, "price") == plan
        assert db.load(session.store, "price", Z).version == 1
        assert plan.before[0].price.amount == 9000
        with pytest.raises(KeyReused):
            apply_prices(session, preview(session, (Z,), Money.won(1)), "price")
    assert len(db.audit) == 2


@pytest.mark.parametrize("kind", ["side", "topping", "set", "option"])
def test_never_include_other_categories(kind):
    db, a, _ = setup()
    db.save(A, "price", Y, replace(db.load(A, "price", Y), kind=kind))
    for ids in ((X, Y), (X, X), (X, UUID(int=99))):
        with pytest.raises(BusinessRejected):
            preview(a, ids, Money.won(1000))


def test_version_change_and_midwrite_rejection():
    db, a, _ = setup()
    plan = preview(a, (X, Y), Money.won(1000))
    db.settings["approvals"][A, OWNER] = plan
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


def test_approval_cannot_expand_and_snapshot_preserves_price():
    from types import SimpleNamespace

    from restaurant.access.public import Role
    from restaurant.orders.public import calculate, quote

    db, a, _ = setup()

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

    old = order()
    plan = preview(a, (X,), Money.won(1000))
    db.settings["approvals"][A, OWNER] = plan
    with pytest.raises(PermissionError):
        apply_prices(a, preview(a, (X, Y), Money.won(1000)), "extra")
    apply_prices(a, plan, "ok")
    assert quote(old)["total"]["amount"] == 9000
    assert quote(order())["total"]["amount"] == 10000
