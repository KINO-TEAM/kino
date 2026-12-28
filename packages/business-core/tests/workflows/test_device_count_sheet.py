from contextlib import nullcontext
from datetime import UTC, datetime, time
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from restaurant.access.public import Permission, Role
from restaurant.inventory.public import stock
from restaurant.workflows.device_sessions import Directory


@pytest.fixture
def count():
    store = uuid4()
    identity = SimpleNamespace(session=uuid4(), use="pos")
    directory = Mock()
    ctx = SimpleNamespace(role=Role.OWNER, business_day_cutoff=time(4))
    tx = SimpleNamespace(
        store=store,
        now=datetime(2026, 12, 20, 18, 1, tzinfo=UTC),
        load=Mock(return_value=stock.CountedBalance(32, 6, 2, -1, 2, 3)),
    )
    ops = SimpleNamespace(
        _open=Mock(return_value=nullcontext((ctx, tx))),
        rules=SimpleNamespace(opening={("도우", "개"): 32}),
    )
    return SimpleNamespace(
        tx=tx,
        ctx=ctx,
        ops=ops,
        lease=identity,
        directory=directory,
        get=lambda: Directory.stock(directory, ops, identity),
    )


def test_expected_includes_reservations_and_uses_corrected_balance(count):
    (row,) = count.get()
    assert row["count"] == dict(
        store=str(count.tx.store),
        session=str(count.lease.session),
        day="2026-12-20",
        expected=27,
        wasted=2,
        generation=3,
    )
    assert row["available"] == 21
    count.ops._open.assert_called_once_with(Permission.MENU_WRITE, read_only=True)
    assert count.directory.require_live.call_count == 2


def test_unadjusted_balance_has_no_confirmed_discard_and_allows_shortage(count):
    count.tx.load.return_value = stock.Balance(32, 4, 31)
    (row,) = count.get()
    assert row["available"] == -3 and row["count"]["expected"] == 1
    assert row["count"]["wasted"] == 0


def test_count_sheet_closed_on_wrong_device_staff_or_revocation_before_response(count):
    count.lease.use = "display"
    with pytest.raises(PermissionError):
        count.get()
    count.lease.use = "pos"
    count.ctx.role = Role.STAFF
    with pytest.raises(PermissionError):
        count.get()
    count.ctx.role = Role.OWNER
    count.directory.require_live.side_effect = [None, PermissionError()]
    with pytest.raises(PermissionError):
        count.get()
