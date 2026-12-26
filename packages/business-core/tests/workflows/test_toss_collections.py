from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import Role
from restaurant.integrations.public import toss
from restaurant.orders.public import Bill, Confirmation
from restaurant.shared.money import Money
from restaurant.workflows.toss_collections import Binding, reconcile

A, B, ORDER, REF, ITEM = (UUID(int=n) for n in range(1, 6))
day = date(2026, 1, 1)
ctx = SimpleNamespace(store_id=A, role=Role.OWNER)
line = toss.Item(menu_item_id=ITEM, quantity=1, options=())
basket = dict(store_id=A, items=(line,), total_krw=9000)
order = toss.LedgerOrder(
    **basket, id=ORDER, channel="pos", source="counter", platform_prepaid=False
)
pos = toss.PosSlip(**basket, order_id=ORDER, pos_ref="pos42")
pay = toss.PaymentRef(store_id=A, pos_ref="pos42", transaction_ref="pay42", total_krw=9000)
notice = toss.Notice(pos=pos, pay=pay)
entry = Confirmation(A, ORDER, REF, 1, day, "external_card", Money.won(9000), True)
bill = Bill(A, ORDER, day, Money.won(9000), 2, (entry,))
link = Binding(A, ORDER, REF, "pay42")


def test_reconciles_current_bill_and_counts_missing_duplicate_and_platform_separately():
    app = order.model_copy(update={"id": UUID(int=99), "channel": "baemin"})
    platform = toss.Notice(
        pos=pos.model_copy(update={"order_id": app.id, "pos_ref": "app"}),
        pay=pay.model_copy(update={"pos_ref": "app", "transaction_ref": "app42"}),
    )
    missing = toss.Notice(
        pos=pos.model_copy(update={"order_id": None, "pos_ref": None}),
        pay=pay.model_copy(update={"pos_ref": None, "transaction_ref": None}),
    )
    before = (bill, notice.model_dump())
    report = reconcile(ctx, (order, app), (bill,), (notice, notice, missing, platform), (link,))
    assert report.counts == {"matched": 1, "duplicate": 1, "missing_key": 1, "platform": 1}
    assert report.matched_krw == 9000
    assert before == (bill, notice.model_dump())


@pytest.mark.parametrize(
    "bad",
    [
        (),
        (replace(link, store=B),),
        (replace(link, transaction="other"),),
        (link, replace(link, reference=ITEM)),
        (link, replace(link, order=ITEM)),
    ],
)
def test_equal_amount_without_unique_binding_never_matches(bad):
    result = reconcile(ctx, (order,), (bill,), (notice,), bad)
    assert result.matched_krw == 0 and result.results[0].status == "unknown"


def test_scope_corrected_amount_cash_and_items():
    for other in [
        replace(bill, store=B),
        replace(bill, entries=(replace(entry, store=B),)),
        replace(bill, entries=(replace(entry, method="cash"),)),
        replace(bill, entries=(replace(entry, amount=Money.won(8000), correct=True),)),
        replace(bill, entries=(entry, entry)),
    ]:
        assert reconcile(ctx, (order,), (other,), (notice,), (link,)).matched_krw == 0
    different = pos.model_copy(update={"items": (line.model_copy(update={"menu_item_id": REF}),)})
    assert reconcile(
        ctx, (order,), (bill,), (toss.Notice(pos=different, pay=pay),), (link,)
    ).counts == {"items": 1}
    assert (
        reconcile(ctx, (order,), (bill,), (notice,), (link, replace(link, store=B))).matched_krw
        == 9000
    )
