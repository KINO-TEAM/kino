import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from restaurant.orders.public import Cancel, CancelPolicy
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.reservations import Booking
from restaurant.workflows.slips import Issue
from sqlalchemy import text

from .test_operations_db import ops as ops
from .test_operations_db import seed

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "answer,available,used,wasted",
    [("used", 70, 830, 0), ("discarded", 70, 0, 830), ("reusable", 900, 0, 0)],
)
def test_review_and_recount_are_atomic_and_idempotent(
    ops, answer, available, used, wasted, migrator_engine
):
    from restaurant.workflows.operation_codec import loads
    from restaurant.workflows.shift_summary import _position
    from restaurant.workflows.stock_closing import StockClosing

    session, order = ops
    seed(session)
    session.prepare(order)
    reader = StockClosing(session, allow=lambda ctx, command: True)
    desk = replace(reader, writes_enabled=True)
    sheet = desk.sheet(("도우", "g"))
    with pytest.raises(PermissionError):
        StockClosing(session).count(sheet, 900, key="count")
    after = desk.count(sheet, 900, key="count")
    assert after.available == 70 and desk.count(sheet, 900, key="count") == after
    assert reader.sheet(sheet[1])[2] == after
    with pytest.raises(PermissionError):
        reader.count(reader.sheet(sheet[1]), 901, key="disabled")
    with pytest.raises(KeyReused):
        desk.count(sheet, 899, key="count")
    with pytest.raises(BusinessRejected):
        desk.count(sheet, 899, key="stale")
    assert desk.shortages()[0][1] == 0
    session.start(order, 1, "begin")
    session = replace(
        session,
        approve=lambda target: True,
        policy=CancelPolicy(frozenset({"mistake"}), "order_day"),
    )
    session.modify(Cancel(session.store, order, 1, (2,), "mistake", True), "cancel")
    pending = desk.pending()
    assert len(pending) == 1
    assert desk.resolve(pending[0], "unknown", key="hold") == "unknown"

    def closing_status():
        with session._open(read_only=True) as (_, tx):
            current = session._current(tx, order)
            return _position(tx, order, current.sale.bill.order_day, current)[0]

    assert closing_status() == "waste_review"
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    next_shift = replace(desk, ops=replace(session, clock=lambda: tomorrow))
    assert next_shift.pending() == pending
    with pytest.raises(BusinessRejected, match="UNRESOLVED_HOLD"):
        next_shift.count(next_shift.sheet(sheet[1]), 100, key="blocked")
    assert desk.sheet(sheet[1])[2] == after
    assert desk.pending() == pending
    assert desk.resolve(pending[0], answer, key="resolve") == answer
    assert desk.resolve(pending[0], answer, key="resolve") == answer
    assert desk.pending() == ()
    assert closing_status() == "released"
    with migrator_engine.connect() as db:
        # Scope visibility to this test transaction. Closing rolls back the policy.
        assert db.scalar(text("SELECT current_database()")) == "kino_test"
        db.exec_driver_sql(
            "CREATE POLICY test_adjustment ON kino_ops.history FOR SELECT TO CURRENT_USER "
            "USING (operation = 'stock.adjustment')"
        )
        records = db.execute(
            text("""SELECT actor_id, outcome FROM kino_ops.history
        WHERE store_id=:s AND operation='stock.adjustment' ORDER BY id"""),
            dict(s=session.store),
        ).all()
    assert [actor for actor, _ in records] == [session.user.id] * 3
    count, hold, resolved = [loads(json.loads(row), session.store) for _, row in records]
    assert count == ("approved", ("count", sheet, 900), sheet[2], after)
    assert hold[1] == ("resolve", pending[0], "unknown") and hold[2] == hold[3]
    assert resolved[:2] == ("approved", ("resolve", pending[0], answer))
    assert dict(resolved[2])[sheet[1]] == after
    assert dict(resolved[3])[sheet[1]] == session.balance(*sheet[1])
    with pytest.raises(BusinessRejected):
        desk.resolve(pending[0], answer, key="stale-answer")
    balance = session.balance("도우", "g")
    assert balance.offset == -300
    recounted = next_shift.count(next_shift.sheet(sheet[1]), available, key="next-shift")
    assert recounted == replace(balance, generation=balance.generation + 1)
    assert (balance.available, balance.reserved, balance.consumed, balance.wasted) == (
        available,
        0,
        used,
        wasted,
    )


def test_operational_copy_output_is_frozen_and_safe_by_kind(ops):
    from restaurant.workflows.operation_slips import CopyDesk

    session, order = ops
    seed(session)
    session.prepare(order)
    session = replace(session, can_issue=lambda ctx: True)
    desk = CopyDesk(
        session, confirm=lambda ctx, last, status, key: status == "unknown" and key == "approved"
    )
    now = datetime.now(UTC)
    session.reserve_order(Booking(session.store, order, 0, now + timedelta(hours=3)), "reservation")
    for kind in ("kitchen", "customer", "delivery"):
        issue = Issue(session.store, order, kind)
        original = session.issue(issue, kind)
        page = desk.page(order, original.id)
        assert page.label == "원본" and page.items and page.reservation is not None
        assert (page.amount is not None) == (kind == "customer")
        assert (page.collection is not None) == (kind != "kitchen")
    reprint = replace(issue, original=original.id)
    with pytest.raises(BusinessRejected):
        session.issue(reprint, "unapproved")
    session.reserve_order(Booking(session.store, order, 1, now + timedelta(hours=4)), "move")
    issued = desk.issue(reprint, "approved")
    assert desk.issue(reprint, "approved") == issued
    assert desk.page(order, issued.id) == replace(page, label="재출력")
    with pytest.raises(PermissionError):
        CopyDesk(replace(session, can_issue=None)).page(order, issued.id)
