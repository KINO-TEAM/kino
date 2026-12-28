from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from restaurant.access.public import Permission, Role
from restaurant.inventory.public import Selection
from restaurant.kitchen.public import Ticket
from restaurant.orders.public import (
    Bill,
    Cancel,
    Cancellation,
    CancelState,
    Edit,
    EditPreview,
    ItemSnapshot,
    OrderSnapshot,
    Revision,
)
from restaurant.shared.idempotency import ResultUnavailable
from restaurant.shared.money import Money
from restaurant.workflows.operating import Operations
from restaurant.workflows.order_changes import ChangeAudit, OwnerPinTarget, Sale
from restaurant.workflows.order_trail import order_trail


@pytest.fixture
def journal():
    store, order, actor = uuid4(), uuid4(), uuid4()
    at = datetime(2026, 12, 1, 12, tzinfo=UTC)
    entries = {}
    line = ItemSnapshot(uuid4(), "비공개 메뉴", Money.won(15000), 3)
    rev = Revision(order, 77, 1, OrderSnapshot(store, (line,)))
    for version in (1, 2, 3):
        n = 4 - version
        selection = Selection(store, order, (("L", 1, n),), version)
        bill = Bill(store, order, at.date(), rev.total, version)
        sale = Sale(rev, bill, selection)
        entries["sale-history", (order, version)] = sale
        done = version == 3
        ticket = Ticket(
            store,
            order,
            version + 3 if done else version,
            "done" if done else "waiting",
            actual=100 if done else None,
            updated=100,
            revision=version,
        )
        snapshot = rev.snapshot if done else OrderSnapshot(store, (replace(line, quantity=n - 1),))
        after = replace(rev, version=version + 1, snapshot=snapshot, cancelled=done)
        if version == 1:
            cmd = Edit(store, order, version, (2,), (), 30000)
            preview = EditPreview(rev, snapshot, ())
            event = None
        else:
            cmd = Cancel(
                store,
                order,
                version,
                (1,),
                None if done else "비공개 사유",
                False if done else None,
            )
            state = CancelState(order, version + 1, at.date(), rev.snapshot, (n - 1,))
            preview = None
            event = Cancellation(actor, cmd, state, at.date(), -15000, ticket.actual)
        target = OwnerPinTarget(actor, cmd, rev, ticket, preview)
        entries["order-change", (order, version)] = ChangeAudit(target, at, after, event)
        rev = after
    entries["sale", order] = Sale(rev, replace(bill, total=rev.total, version=4), selection)
    entries["ticket", order] = replace(ticket, state="cancelled", version=7)

    def load(scope, kind, key):
        assert scope == store
        return entries.get((kind, key))

    ctx = SimpleNamespace(store_id=store, user=SimpleNamespace(id=actor), role=Role.OWNER)
    tx = SimpleNamespace(store=store, actor=actor, now=at, load=load)
    tx.transaction = lambda *args: nullcontext(tx)
    ops = SimpleNamespace(store=store, _open=Mock(return_value=nullcontext((ctx, tx))))
    ops._current = lambda tx, ref: Operations._current(ops, tx, ref)
    return SimpleNamespace(entries=entries, store=store, order=order, ops=ops, ctx=ctx, at=at)


def test_order_trail_is_ordered_complete_and_redacted(journal):
    result = order_trail(journal.ops, journal.order)
    journal.ops._open.assert_called_once_with(Permission.ORDER_READ, read_only=True)
    assert result == dict(
        store=journal.store,
        order=journal.order,
        version=4,
        items=[
            dict(
                version=i + 2,
                at=journal.at,
                action=kind,
                before_total=(3 - i) * 15000,
                after_total=(2 - i) * 15000,
                before_quantity=3 - i,
                after_quantity=2 - i,
                staff_done=i == 2,
                waste=False if i == 2 else None,
            )
            for i, kind in enumerate(("edit", "partial_cancel", "cancel"))
        ],
    )
    assert order_trail(journal.ops, uuid4()) is None
    journal.ctx.role = Role.STAFF
    with pytest.raises(PermissionError):
        order_trail(journal.ops, journal.order)


@pytest.mark.parametrize("kind", ["sale-history", "order-change"])
def test_no_partial_trail_on_missing_link(journal, kind):
    del journal.entries[kind, (journal.order, 2)]
    with pytest.raises(ResultUnavailable):
        order_trail(journal.ops, journal.order)


def test_audit_must_match_approved_revision_and_kitchen(journal):
    key = "order-change", (journal.order, 2)
    audit = journal.entries[key]
    target = audit.target
    for altered in (
        replace(audit, at=journal.at.replace(tzinfo=None)),
        replace(audit, after=target.before),
        replace(audit, target=replace(target, command=replace(target.command, store=uuid4()))),
        replace(audit, target=replace(target, ticket=replace(target.ticket, order=uuid4()))),
        replace(audit, cancellation=replace(audit.cancellation, delta=0)),
        replace(audit, cancellation=replace(audit.cancellation, actor=uuid4())),
    ):
        journal.entries[key] = altered
        with pytest.raises(ResultUnavailable):
            order_trail(journal.ops, journal.order)


def test_missing_or_cross_order_kitchen_revision_invalidates_history(journal):
    key = "sale-history", (journal.order, 2)
    sale = journal.entries[key]
    for selection in (None, replace(sale.selection, order=uuid4())):
        journal.entries[key] = replace(sale, selection=selection)
        with pytest.raises(ResultUnavailable):
            order_trail(journal.ops, journal.order)
