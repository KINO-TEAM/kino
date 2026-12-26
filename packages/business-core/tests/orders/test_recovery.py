from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, Permission, PermissionDeniedError, Role
from restaurant.shared.idempotency import InputHasher, KeyReused, ResultUnavailable
from restaurant.workflows.public import AcceptedOrder, OrderService

A, B, USER, OTHER, FIRST, SECOND = (UUID(int=n) for n in range(1, 7))
NOW = datetime(2026, 1, 1, tzinfo=UTC)
HASHER = InputHasher(2, {1: bytes(range(32)), 2: bytes(range(1, 33))})
BODY = {"items": [{"menu_item_id": str(UUID(int=10)), "quantity": 1}]}
KEY = "same-reference"


class Access:
    @contextmanager
    def open(self, user, store, permission):
        assert permission is Permission.ORDER_READ
        if store not in (A, B) or user.id not in (USER, OTHER):
            raise PermissionDeniedError()
        yield SimpleNamespace(user=user, store_id=store, role=Role.STAFF)


class Snapshot:
    def __init__(self, *rows):
        self.rows = rows
        self.reads = 0

    def find(self, ctx, operation, key):
        self.reads += 1
        return next(
            (
                r
                for r in self.rows
                if (r.store_id, r.actor, r.operation, r.key)
                == (ctx.store_id, ctx.user.id, operation, key)
            ),
            None,
        )


def accepted(store, order):
    return AcceptedOrder(
        store,
        USER,
        "orders.order.create",
        KEY,
        1,
        HASHER.digest(BODY, version=1),
        order,
        NOW + timedelta(seconds=1),
    )


def recover(snapshot, store=A, actor=USER, body=BODY):
    service = OrderService(Access(), AuthenticatedUser(actor), store)
    return service.recover_accepted(body, key=KEY, hasher=HASHER, reader=snapshot, now=NOW)


def test_restart_after_lost_reply_only_reads_original_acceptance():
    snapshot = Snapshot(accepted(A, FIRST), accepted(B, SECOND))
    assert recover(snapshot) == recover(snapshot) == FIRST
    assert recover(snapshot, B) == SECOND
    assert len(snapshot.rows) == 2 and snapshot.reads == 3
    with pytest.raises(KeyReused):
        recover(snapshot, body={"items": []})


def test_denied_before_lookup_and_unknown_result():
    snapshot = Snapshot(accepted(B, SECOND))
    with pytest.raises(PermissionDeniedError):
        recover(snapshot, actor=UUID(int=100))
    assert snapshot.reads == 0
    with pytest.raises(ResultUnavailable):
        recover(snapshot)
    with pytest.raises(ResultUnavailable):
        recover(snapshot, B, OTHER)


@pytest.mark.parametrize(
    "change",
    [
        dict(store_id=B),
        dict(actor=OTHER),
        dict(operation="other"),
        dict(key="other"),
        dict(expires_at=NOW),
        dict(order_id=None),
    ],
)
def test_cross_check_returned_snapshot_even_if_reader_is_faulty(change):
    reader = SimpleNamespace(find=lambda *_: replace(accepted(A, FIRST), **change))
    with pytest.raises(ResultUnavailable):
        recover(reader)


def test_recovery_uses_the_accepted_revision_after_an_edit_or_a_price_change():
    from restaurant.inventory.public import Selection
    from restaurant.orders.public import Bill, Revision, calculate
    from restaurant.shared.money import Money
    from restaurant.workflows.order_changes import Sale, recover_order

    from fixtures.atomic import Store

    db = Store({(A, USER), (B, USER)}, NOW)
    reader = Snapshot(accepted(A, FIRST))
    menu_id = UUID(int=10)

    def sale(store, version, price):
        menu = dict(name="pizza", price=Money.won(price), sale_status="on_sale", groups=[])
        snapshot = calculate(
            SimpleNamespace(store_id=store, role=Role.STAFF), BODY["items"], {menu_id: menu}
        )
        return Sale(
            Revision(FIRST, 42, version, snapshot),
            Bill(store, FIRST, NOW.date(), snapshot.total, version),
            Selection(store, FIRST, (("L", 1, 1),), version),
        )

    def read(store=A, body=BODY):
        service = OrderService(Access(), AuthenticatedUser(USER), A)
        return recover_order(
            service, db.session(store, USER), body, key=KEY, hasher=HASHER, reader=reader, now=NOW
        )

    original = sale(A, 1, 14000)
    db.save(A, "sale", FIRST, original)
    assert read() == original.order
    db.save(A, "sale", FIRST, sale(A, 2, 16000))
    for missing in (None, sale(B, 1, 14000), sale(A, 2, 16000)):
        db.save(A, "sale-history", (FIRST, 1), missing)
        with pytest.raises(ResultUnavailable):
            read()
    db.save(A, "sale-history", (FIRST, 1), original)
    assert read() == original.order
    with pytest.raises(KeyReused):
        read(body={"items": []})
    with pytest.raises(PermissionError):
        read(B)
    db.grants.remove((A, USER))
    with pytest.raises(PermissionError):
        read()
    assert not db.audit and not db.keys
