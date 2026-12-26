from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.catalog.public import ChangeOffer, Offer, change_offer
from restaurant.orders.public import calculate, quote
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money

A, B, ITEM, USER = (UUID(int=i) for i in range(1, 5))
change = ChangeOffer(A, ITEM, 1, Money.won(9000), "on_sale")


def ctx(store=A, role=Role.OWNER):
    return SimpleNamespace(store_id=store, role=role, user=AuthenticatedUser(USER))


class Memory:
    def __init__(self):
        self.rows = {(s, ITEM): Offer(s, ITEM, 1, Money.won(7000), "on_sale") for s in (A, B)}
        self.audit = []
        self.receipts = {}

    @contextmanager
    def transaction(self):
        yield self

    def receipt(self, scope):
        return self.receipts.get(scope)

    def remember(self, scope, command):
        self.receipts.setdefault(scope, (command, None))

    def load(self, store, item):
        return self.rows[store, item]

    def approved_price(self, actor, current, command):
        return actor == USER

    def commit(self, scope, command, result):
        self.audit.append((scope, result))
        self.rows[result.store, result.item] = result
        self.receipts[scope] = (command, result)


def test_same_item_key_and_actor_on_two_stores():
    db = Memory()
    with pytest.raises(PermissionDeniedError):
        change_offer(ctx(B), db, change, key="same")
    with pytest.raises(PermissionDeniedError):
        change_offer(ctx(A, Role.STAFF), db, change, key="same")
    first = change_offer(ctx(), db, change, key="same")
    assert db.load(B, ITEM).version == 1
    assert change_offer(ctx(), db, change, key="same") == first
    assert change_offer(ctx(B), db, replace(change, store=B), key="same").store == B
    with pytest.raises(KeyReused):
        change_offer(ctx(), db, replace(change, status="sold_out"), key="same")
    with pytest.raises(BusinessRejected, match="VERSION"):
        change_offer(ctx(), db, change, key="stale")
    assert len(db.audit) == 2


def test_quote_uses_current_offer_and_old_order_keeps_snapshot():
    db = Memory()

    def order():
        row = db.load(A, ITEM)
        return calculate(
            ctx(),
            [dict(menu_item_id=str(ITEM), quantity=2)],
            {ITEM: dict(name="demo", groups=[], price=row.price, sale_status=row.status)},
        )

    old = order()
    first = change_offer(ctx(), db, change, key="raise")
    assert quote(order())["total"]["amount"] == 18000
    change_offer(ctx(), db, replace(change, version=2, status="sold_out"), key="stop")
    assert change_offer(ctx(), db, change, key="raise") == first
    with pytest.raises(BusinessRejected, match="MENU_ITEM_SOLD_OUT"):
        order()
    assert quote(old)["total"]["amount"] == 14000
    assert len(db.audit) == 2


@pytest.mark.parametrize(
    "patch", [{"version": True}, {"version": 0}, {"status": "unknown"}, {"price": Money.won(2**63)}]
)
def test_invalid_offer(patch):
    with pytest.raises(ValueError):
        replace(change, **patch)


def test_refuses_foreign_read_or_receipt():
    db = Memory()
    db.rows[A, ITEM] = db.rows[B, ITEM]
    with pytest.raises(PermissionDeniedError):
        change_offer(ctx(), db, change, key="same")
    assert not db.audit
    db.receipts[A, USER, "sim.offer.change", "same"] = (change, db.rows[B, ITEM])
    with pytest.raises(BusinessRejected, match="INVALID_RECEIPT"):
        change_offer(ctx(), db, change, key="same")
    assert not db.audit


def test_conflict_keeps_request_identity_without_replaying_failure():
    db = Memory()
    future = replace(change, version=2, status="sold_out")
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        change_offer(ctx(), db, future, key="future")
    with pytest.raises(KeyReused):
        change_offer(ctx(), db, change, key="future")
    assert not db.audit
    change_offer(ctx(), db, change, key="first")
    assert change_offer(ctx(), db, future, key="future").version == 3
    assert len(db.audit) == 2


def test_price_approval_binds_the_actual_before_and_after_and_is_not_reused_for_writes():
    db = Memory()
    before = db.load(A, ITEM)
    approvals = set()
    db.approved_price = lambda actor, current, command: (actor, current, command) in approvals
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        change_offer(ctx(), db, change, key="price")
    assert not db.audit
    approvals.add((USER, before, change))
    db.rows[A, ITEM] = replace(before, price=Money.won(8000))
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        change_offer(ctx(), db, change, key="price")
    db.rows[A, ITEM] = before
    first = change_offer(ctx(), db, change, key="price")
    approvals.clear()
    assert change_offer(ctx(), db, change, key="price") == first
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        change_offer(ctx(), db, replace(change, version=2, price=before.price), key="new")
    assert db.load(B, ITEM) == replace(before, store=B) and len(db.audit) == 1


@pytest.mark.parametrize(
    "drift", [dict(size="S"), dict(channel="app"), dict(version=3), dict(price=Money.won(1234))]
)
def test_recover_only_matching_price_results_without_retrying_an_unknown_target(drift):
    from datetime import UTC, datetime, timedelta

    from restaurant.shared.idempotency import ResultUnavailable
    from restaurant.workflows.order_changes import recover_prices
    from restaurant.workflows.pizza_batch import Approval, Price, apply_prices, preview

    from fixtures.atomic import Store

    db = Store({(A, USER), (B, USER)}, datetime(2026, 1, 1, tzinfo=UTC))
    session = db.session(A, USER)
    other = UUID(int=55)
    for ref in (ITEM, other):
        db.save(A, "price", ref, Price(A, ref, "pizza", "pos", "L", 1, Money.won(7000)))
    plan = preview(session, (ITEM, other), Money.won(1000))
    db.save(A, "price-approval", USER, Approval(plan, db.now + timedelta(minutes=5)))
    apply_prices(session, plan, "once")
    scope = (A, USER, "sim.price.apply", "once")
    before = db.rows.copy(), db.audit.copy()
    assert recover_prices(ctx(), session, plan, key="once").unconfirmed == ()
    first, second = plan.after
    for rows in ((first,), (first, replace(second, **drift)), (first, second, second)):
        db.keys[scope] = (plan, replace(plan, after=rows))
        result = recover_prices(ctx(), session, plan, key="once")
        assert result.confirmed == (ITEM,) and result.unconfirmed == (other,)
    with pytest.raises(ResultUnavailable):
        recover_prices(ctx(), session, plan, key="new")
    with pytest.raises(KeyReused):
        recover_prices(ctx(), session, replace(plan, after=(first,)), key="once")
    with pytest.raises(PermissionDeniedError):
        recover_prices(ctx(role=Role.STAFF), session, plan, key="once")
    with pytest.raises(PermissionError):
        recover_prices(ctx(B), session, plan, key="once")
    db.grants.remove((A, USER))
    with pytest.raises(PermissionError):
        recover_prices(ctx(), session, plan, key="once")
    assert (db.rows, db.audit) == before and set(db.keys) == {scope}
