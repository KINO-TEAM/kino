from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from restaurant.orders.public import Cancel, CancelPolicy
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.reservations import Booking
from restaurant.workflows.slips import Issue

from .test_operations_db import ops as ops
from .test_operations_db import seed

pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "answer,available,used,wasted",
    [("used", 70, 830, 0), ("discarded", 70, 0, 830), ("reusable", 900, 0, 0)],
)
def test_review_and_recount_are_atomic_and_idempotent(ops, answer, available, used, wasted):
    from restaurant.workflows.stock_closing import StockClosing

    session, order = ops
    seed(session)
    session.prepare(order)
    desk = StockClosing(session, allow=lambda ctx, command: True)
    sheet = desk.sheet(("도우", "g"))
    with pytest.raises(PermissionError):
        StockClosing(session).count(sheet, 900, key="count")
    after = desk.count(sheet, 900, key="count")
    assert after.available == 70 and desk.count(sheet, 900, key="count") == after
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
    assert desk.pending() == pending
    assert desk.resolve(pending[0], answer, key="resolve") == answer
    assert desk.resolve(pending[0], answer, key="resolve") == answer
    assert desk.pending() == ()
    with pytest.raises(BusinessRejected):
        desk.resolve(pending[0], answer, key="stale-answer")
    balance = session.balance("도우", "g")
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
