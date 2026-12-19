"""The POS boundary must reject every request it cannot persist."""

from datetime import time
from uuid import uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, Role, StoreContext
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money
from restaurant.workflows import public


@pytest.mark.parametrize(
    "extra",
    [
        {"memo": "보관 필요"},
        {"fulfillment_type": "dine_in"},
        {"payment_status": "paid"},
        {"payment_method": "cash"},
        {"customer_id": str(uuid4())},
        {"contact": {"customer_name": "예시"}},
        {"store_request": "포장"},
        {"utensils_needed": True},
        {"adjustments": [{"kind": "discount", "name": "할인", "amount": 100}]},
    ],
)
def test_order_never_silently_drops_requested_fields(extra):
    with pytest.raises(BusinessRejected, match="ORDER_FIELDS_UNSUPPORTED"):
        public._snapshot(None, dict(items=[], **extra), preview=False)


def test_keep_ordered_lines_and_prices(monkeypatch):
    item = uuid4()
    ctx = StoreContext(None, uuid4(), AuthenticatedUser(uuid4()), Role.STAFF, time(4))

    def catalog(current, ids):
        assert current is ctx and ids == [item]
        return {item: dict(name="콤비", price=Money.won(22000), sale_status="on_sale", groups=[])}

    monkeypatch.setattr(public, "get_orderable_items", catalog)
    snapshot, _, _ = public._snapshot(
        ctx, {"items": [dict(menu_item_id=str(item), quantity=q) for q in (2, 1)]}, preview=True
    )
    assert [i.line_total.amount for i in snapshot.items] == [44000, 22000]
    assert snapshot.total.amount == 66000
