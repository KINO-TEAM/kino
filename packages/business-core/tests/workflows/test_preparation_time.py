from contextlib import nullcontext
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from restaurant.access.public import Permission, Role
from restaurant.inventory.public import Selection
from restaurant.kitchen.public import Ticket
from restaurant.shared.idempotency import ResultUnavailable
from restaurant.workflows import operation_pressure
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.order_changes import Sale
from restaurant.workflows.reservations import Schedule

NOW = datetime(2026, 12, 28, 3, tzinfo=UTC)


def test_store_samples_cover_five_seconds_and_expire_at_ten():
    gap = operation_pressure.KitchenMonitor(None).max_gap
    assert gap == timedelta(seconds=10)
    sample = operation_pressure.pressure(NOW, gap, None, 6, 0, 0, None)
    assert sample.valid_until == NOW + gap
    interval = operation_pressure.PRESSURE_REFRESH
    assert interval == timedelta(seconds=5)
    again = operation_pressure.pressure(NOW + interval, gap, sample.continuity, 6, 0, 0, None)
    assert again.busy_for == interval
    assert sample.suggest(NOW + gap, enabled=True, rejected=False) is None
    expired = operation_pressure.pressure(NOW + gap, gap, sample.continuity, 6, 0, 0, None)
    assert expired.busy_for == timedelta()


@pytest.fixture
def booking(monkeypatch):
    store, order, pizza, side = [uuid4() for _ in range(4)]
    rules = ProductionMap(
        store, {}, {pizza: True, side: False}, {}, preparation_minutes={pizza: 12, side: 8}
    )
    ops = Operations(None, None, store, rules)
    schedule = Schedule(store, order, 3, NOW + timedelta(minutes=23), date(2026, 12, 28), NOW)
    snapshot = SimpleNamespace(
        store_id=store, items=[SimpleNamespace(menu_item_id=i, quantity=2) for i in (side, pizza)]
    )
    sale = Sale(
        SimpleNamespace(order=order, version=2, cancelled=False, snapshot=snapshot, number=42),
        SimpleNamespace(order=order, store=store),
        Selection(store, order, (("L", 1, 2),), revision=2),
    )
    ticket = Ticket(store, order, 2, "waiting", updated=10, revision=2)
    rows = [(order, schedule, sale, ticket)]
    ctx = SimpleNamespace(role=Role.OWNER, store_id=store)
    tx = SimpleNamespace(store=store, now=NOW, reminder_bookings=lambda: rows)
    opened = Mock(return_value=nullcontext((ctx, tx)))
    monkeypatch.setattr(Operations, "_open", opened)
    counts = Mock(return_value=(5, 1, 3, None))
    monkeypatch.setattr(operation_pressure, "current_counts", counts)
    return ops, ctx, rows, counts, opened


@pytest.mark.parametrize(
    ("pies", "extension"), [(0, 0), (5, 0), (6, 5), (8, 5), (9, 10), (11, 10), (12, 15), (18, 15)]
)
def test_longest_menu_time_and_verified_unfinished_pies(booking, pies, extension):
    ops, _, _, counts, opened = booking
    counts.return_value = (pies // 2, pies - pies // 2, 0, None)
    row = ops.reservation_reminders()["items"][0]
    opened.assert_called_once_with(Permission.ORDER_READ, read_only=True)
    assert row["order_version"] == 2
    assert row["preparation"] == dict(
        base_minutes=12, extra_minutes=extension, unfinished_pies=pies
    )
    assert row["reservation"].version == 3
    counts.assert_called_once()


def test_legacy_omits_estimate_and_explicit_unknown_never_guesses(booking):
    ops, _, rows, counts, _ = booking
    legacy = replace(ops, rules=replace(ops.rules, preparation_minutes=None))
    assert "preparation" not in legacy.reservation_reminders()["items"][0]
    counts.assert_not_called()
    counts.return_value = None
    assert ops.reservation_reminders()["items"][0]["preparation"] is None
    counts.return_value = (4, 1, 0, None)
    item = rows[0][2].order.snapshot.items[0].menu_item_id
    for bad in (True, -1, 0, None):
        ops.rules.preparation_minutes[item] = bad
        assert ops.reservation_reminders()["items"][0]["preparation"] is None
    del ops.rules.preparation_minutes[item]
    assert ops.reservation_reminders()["items"][0]["preparation"] is None


def test_foreign_data_stale_selection_and_revoked_user_never_get_an_estimate(booking):
    ops, ctx, rows, counts, _ = booking
    ctx.role = Role.STAFF
    with pytest.raises(PermissionError):
        ops.reservation_reminders()
    counts.assert_not_called()
    ctx.role = Role.OWNER
    order, schedule, sale, ticket = rows[0]
    for foreign in [replace(schedule, store=uuid4()), replace(schedule, ref=uuid4())]:
        rows[0] = (order, foreign, sale, ticket)
        with pytest.raises(PermissionError):
            ops.reservation_reminders()
    rows[0] = (
        order,
        schedule,
        replace(sale, selection=replace(sale.selection, store=uuid4())),
        ticket,
    )
    with pytest.raises(PermissionError):
        ops.reservation_reminders()
    rows[0] = (
        order,
        schedule,
        replace(sale, selection=replace(sale.selection, revision=1)),
        ticket,
    )
    with pytest.raises(ResultUnavailable):
        ops.reservation_reminders()
    rows[0] = (order, schedule, sale, replace(ticket, revision=1))
    with pytest.raises(ResultUnavailable):
        ops.reservation_reminders()


@pytest.mark.parametrize("requested,expected", [(120, 10), (6, 6)])
def test_explicit_sample_gap_cannot_extend_the_approved_lifetime(monkeypatch, requested, expected):
    tx = Mock(store=uuid4(), now=NOW)
    tx.load.return_value = None
    ops = Mock()
    ops._open.return_value = nullcontext((object(), tx))
    monkeypatch.setattr(operation_pressure, "current_counts", lambda *_: (6, 0, 0, None))
    monitor = operation_pressure.KitchenMonitor(ops, timedelta(seconds=requested), lambda _: True)
    assert monitor.sample().valid_until == NOW + timedelta(seconds=expected)
