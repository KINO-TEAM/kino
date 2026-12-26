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
