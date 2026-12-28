from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from restaurant.access.public import Permission, Role
from restaurant.inventory.public import Ingredient, Recipe, Requirements, Selection, stock
from restaurant.kitchen.public import Ticket
from restaurant.workflows import shift_summary


@pytest.fixture
def shift(monkeypatch):
    store = uuid4()
    entries, orders = {}, {}

    def read(scope, kind, key):
        assert scope == store
        return entries.get((kind, key))

    ctx = SimpleNamespace(role=Role.OWNER, business_day_cutoff=time(4))
    tx = SimpleNamespace(store=store, load=read, now=datetime(2026, 12, 1, 18, 59, tzinfo=UTC))
    ops = SimpleNamespace(
        _open=Mock(return_value=nullcontext((ctx, tx))),
        _current=lambda transaction, order: orders.get(order),
    )
    lease = SimpleNamespace(session=uuid4(), use="pos")
    directory = Mock()
    days = Mock(return_value=orders)
    monkeypatch.setattr(shift_summary, "day_orders", days)
    counts = Mock(return_value=(3, 1, 2, timedelta(seconds=31.7)))
    monkeypatch.setattr(shift_summary, "current_counts", counts)

    def add(state, unit="g"):
        order = uuid4()
        item = Ingredient("소스", unit, 10)
        recipe = Recipe(store, "L", 1, (item,))
        selection = Selection(store, order, (("L", 1, 2),))
        plan = Requirements(store, selection, (replace(item, quantity=20),))
        stage, kind = {
            "reserved": ("waiting", "accept"),
            "consumed": ("done", "staff"),
            "waste_review": ("cancelled", "cancel"),
            "released": ("cancelled", "cancel"),
        }[state]
        actual = 10 if state == "consumed" else None
        ticket = Ticket(store, order, 1, stage, actual=actual, updated=10, revision=1)
        cmd = stock.Event(store, order, uuid4(), 1, kind)
        movement = stock.Movement(store, cmd, state, (), actual)
        entries["stock-head", order] = entries["stock-event", cmd.event] = movement
        entries["stock-plan", order] = selection, plan.ingredients
        entries["requirements", order] = entries["requirements-history", (order, 1)] = plan
        entries["requirements-recipes", (order, 1)] = (recipe,)
        entries["ticket", order] = ticket
        snapshot = SimpleNamespace(store_id=store, items=(SimpleNamespace(quantity=2),))
        cancelled = stage == "cancelled"
        sale = SimpleNamespace(
            order=SimpleNamespace(
                order=order, version=2 if cancelled else 1, cancelled=cancelled, snapshot=snapshot
            ),
            selection=selection,
            bill=SimpleNamespace(order_day=date(2026, 12, 1)),
        )
        orders[order] = SimpleNamespace(sale=sale, ticket=ticket)
        return order

    def report():
        return shift_summary.shift_summary(ops, directory, lease)

    return SimpleNamespace(
        store=store,
        entries=entries,
        orders=orders,
        ctx=ctx,
        tx=tx,
        ops=ops,
        lease=lease,
        directory=directory,
        days=days,
        counts=counts,
        add=add,
        report=report,
    )


def test_kst_cutoff_pinned_totals_and_current_pressure(shift):
    for state in ("reserved", "reserved", "consumed", "waste_review", "released"):
        shift.add(state)
    shift.add("consumed", "ml")
    result = shift.report()
    shift.days.assert_called_once_with(shift.ctx, date(2026, 12, 1))
    shift.ops._open.assert_called_once_with(Permission.MENU_WRITE, read_only=True)
    assert result == dict(
        store=str(shift.store),
        session=str(shift.lease.session),
        day="2026-12-01",
        observed_at=shift.tx.now.isoformat(),
        missing=0,
        review=1,
        usage=[
            dict(name="소스", unit="g", reserved=40, consumed=20),
            dict(name="소스", unit="ml", reserved=0, consumed=20),
        ],
        load=dict(waiting=3, oven=1, packing=2, longest_seconds=31, level="busy"),
    )
    shift.orders.clear()
    shift.tx.now += timedelta(minutes=1)
    shift.counts.return_value = (0, 0, 0, None)
    result = shift.report()
    assert result["day"] == "2026-12-02" and result["usage"] == []
    assert result["load"]["longest_seconds"] is None


def test_partial_evidence_stays_unknown(shift):
    shift.orders[uuid4()] = None
    shift.add("reserved")
    del shift.entries["requirements-recipes", (shift.add("consumed"), 1)]
    del shift.entries["stock-plan", shift.add("reserved")]
    del shift.entries["stock-head", shift.add("reserved")]
    shift.counts.return_value = None
    result = shift.report()
    assert result["missing"] == 4 and result["load"] is None
    assert result["usage"] == [dict(name="소스", unit="g", reserved=20, consumed=0)]


def test_foreign_store_evidence_denied(shift):
    key = "stock-head", shift.add("reserved")
    shift.entries[key] = replace(shift.entries[key], store=uuid4())
    with pytest.raises(PermissionError):
        shift.report()


def test_only_live_owner_pos_can_read(shift):
    shift.lease.use = "display"
    with pytest.raises(PermissionError):
        shift.report()
    shift.lease.use = "pos"
    shift.ctx.role = Role.STAFF
    with pytest.raises(PermissionError):
        shift.report()
    shift.ctx.role = Role.OWNER
    shift.directory.require_live.side_effect = [None, PermissionError]
    with pytest.raises(PermissionError):
        shift.report()


def test_waiting_edit_uses_latest_reservation_with_original_accept_event(shift):
    order = shift.add("reserved")
    current = shift.orders[order]
    plan = shift.entries["requirements", order]
    selection = Selection(shift.store, order, (("L", 1, 3),), revision=2)
    updated = Requirements(shift.store, selection, (Ingredient("소스", "g", 30),))
    current.sale.order.version = 2
    current.sale.order.snapshot.items[0].quantity = 3
    current.sale.selection = selection
    current.ticket = replace(current.ticket, version=2, revision=2)
    shift.entries["ticket", order] = current.ticket
    shift.entries["requirements", order] = updated
    shift.entries["requirements-history", (order, 2)] = updated
    shift.entries["requirements-recipes", (order, 2)] = shift.entries[
        "requirements-recipes", (order, 1)
    ]
    shift.entries["stock-plan", order] = selection, updated.ingredients
    assert shift.report()["usage"] == [dict(name="소스", unit="g", reserved=30, consumed=0)]
    shift.entries["stock-plan", order] = plan.selection, plan.ingredients
    result = shift.report()
    assert result["missing"] == 1 and not result["usage"]
