from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.orders.public import (
    Bill,
    Cancel,
    CancelPolicy,
    CancelState,
    Confirmation,
    calculate,
    cancel_order,
    cancellation_totals,
)
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money

A, B, ORDER, ITEM, U = (UUID(int=i) for i in range(1, 6))
day = date(2026, 1, 1)
later = date(2026, 1, 2)
policy = CancelPolicy(frozenset({"mistake"}), "cancel_day")
cmd = Cancel(A, ORDER, 1, (1,), "mistake")


def ctx(store):
    return SimpleNamespace(store_id=store, user=AuthenticatedUser(U), role=Role.OWNER)


class Memory:
    def __init__(self):
        self.orders = {}
        self.receipts = {}
        self.events = []
        self.stage = "waiting"
        self.approved = True
        for s in (A, B):
            snap = calculate(
                ctx(s),
                [dict(menu_item_id=str(ITEM), quantity=2)],
                {ITEM: dict(name="pizza", price=Money.won(7000), sale_status="on_sale", groups=[])},
            )
            self.orders[s, ORDER] = CancelState(ORDER, 1, day, snap, (2,))

    @contextmanager
    def transaction(self):
        before = self.orders.copy(), self.receipts.copy(), self.events.copy()
        try:
            yield self
        except Exception:
            self.orders, self.receipts, self.events = before
            raise

    def load(self, store, order):
        return self.orders[store, order]

    def kitchen(self, store, order):
        return self.stage

    def bill(self, store, order):
        row = self.load(store, order)
        total = Money.total(
            line.unit_price * n for line, n in zip(row.snapshot.items, row.remaining, strict=True)
        )
        return Bill(store, order, row.order_day, total, row.version)

    def prior(self, scope):
        return self.receipts.get(scope)

    def authorized(self, ctx, request):
        return self.approved

    def record(self, scope, request, event):
        self.receipts[scope] = (request, event)
        if event:
            self.events.append(event)
            self.orders[request.store, request.order] = event.after


def run(db, c=cmd, s=A, key="cancel", rules=policy):
    return cancel_order(ctx(s), db, c, key=key, policy=rules, today=later)


def test_same_reference_and_replay():
    db = Memory()
    with pytest.raises(PermissionDeniedError):
        run(db, s=B)
    assert run(db) == run(db)
    assert db.orders[B, ORDER].remaining == (2,)
    assert run(db, replace(cmd, store=B), B).after.remaining == (1,)
    with pytest.raises(KeyReused):
        run(db, replace(cmd, counts=(2,)))
    assert len(db.events) == 2


@pytest.mark.parametrize(
    "stage,approved,request_data,rules,reason",
    [
        ("cooking", True, cmd, policy, "KITCHEN"),
        ("waiting", False, cmd, policy, "APPROVAL"),
        ("waiting", True, replace(cmd, reason=""), policy, "REASON"),
        ("waiting", True, cmd, None, "HOLD"),
        ("waiting", True, replace(cmd, counts=(3,)), policy, "QUANTITY"),
    ],
)
def test_reject_before_deduction(stage, approved, request_data, rules, reason):
    db = Memory()
    db.stage, db.approved = stage, approved
    with pytest.raises(BusinessRejected, match=reason):
        run(db, request_data, rules=rules)
    assert not db.events and db.orders[A, ORDER].remaining == (2,)


def test_partial_then_full_and_daily_delta():
    db = Memory()
    assert run(db).delta == -7000
    assert run(
        db, replace(cmd, version=2), key="finish", rules=replace(policy, basis="order_day")
    ).after.remaining == (0,)
    run(db, replace(cmd, store=B), B)
    assert cancellation_totals(ctx(A), db.events) == {day: -7000, later: -7000}
    with pytest.raises(BusinessRejected, match="QUANTITY"):
        run(db, replace(cmd, version=3), key="again")


def test_partial_cancel_includes_two_options_and_replays_after_approval_consumption():
    db = Memory()
    option_id = str(UUID(int=91))
    option = dict(
        id=option_id,
        name="cheese",
        price_delta=Money.won(500).to_contract(),
        max_quantity=2,
        sale_status="on_sale",
    )
    group = dict(
        id=str(UUID(int=92)),
        name="toppings",
        price_rule="sum",
        min_select=0,
        max_select=2,
        options=[option],
    )
    snapshot = calculate(
        ctx(A),
        [dict(menu_item_id=str(ITEM), quantity=2, options=[dict(option_id=option_id, quantity=2)])],
        {ITEM: dict(name="pizza", price=Money.won(7000), sale_status="on_sale", groups=[group])},
    )
    db.orders[A, ORDER] = replace(db.orders[A, ORDER], snapshot=snapshot)
    event = run(db)
    assert snapshot.items[0].line_total.amount == 16000
    assert event.delta == -8000 and event.after.remaining == (1,)
    db.approved = False
    assert run(db) == event
    assert cancellation_totals(ctx(A), db.events) == {later: -8000}
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        run(db, replace(cmd, version=2), key="new")


@pytest.mark.parametrize("received", [7000, 14000])
def test_partial_or_full_collection_blocks_cancellation_even_with_approval(received):
    db = Memory()
    receipt = Confirmation(A, ORDER, UUID(int=17), 1, day, "cash", Money.won(received), True)
    db.bill = lambda *_: Bill(A, ORDER, day, Money.won(14000), 2, (receipt,))
    with pytest.raises(BusinessRejected, match="PAID"):
        run(db)
    assert not db.events and db.orders[A, ORDER].remaining == (2,)


def test_unknown_collection_status_blocks_cancellation():
    db = Memory()
    db.bill = lambda *_: None
    with pytest.raises(BusinessRejected, match="LEDGER"):
        run(db)
    assert not db.events


@pytest.mark.parametrize("patch", [dict(version=3), dict(version=2.0), dict(remaining=(2,))])
def test_inconsistent_cancel_receipt_is_never_returned_as_a_success(patch):
    db = Memory()
    done = run(db)
    corrupt = replace(done, after=replace(done.after, **patch))
    db.receipts[A, U, "sim.cancel", "cancel"] = (cmd, corrupt)
    with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
        run(db)
    assert db.events == [done]


def test_daily_count_uses_committed_order_revisions_not_redeliveries_or_amounts():
    from restaurant.orders.public import cancellation_counts

    db = Memory()
    first = run(db)
    other = run(db, replace(cmd, store=B), B)
    second = run(db, replace(cmd, version=2), key="second")
    events = (first, second, other, first, second)
    assert cancellation_counts(ctx(A), events) == {later: 2}
    assert cancellation_counts(ctx(B), events) == {later: 1}
    with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
        cancellation_counts(ctx(A), (*events, replace(first, day=day)))
    with pytest.raises(BusinessRejected, match="CANCELLATION_CONFLICT"):
        cancellation_counts(ctx(A), [replace(first, delta=1)])
