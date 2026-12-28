from dataclasses import replace
from datetime import UTC, datetime, time, timedelta
from uuid import UUID

import pytest
from restaurant.catalog.public import Offer
from restaurant.catalog.service.sale_windows import ChannelResult, delivery_action, sold_out_window
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money

NOW = datetime(2026, 12, 28, 16, 10, tzinfo=UTC)
STORE, ITEM, OTHER = (UUID(int=i) for i in range(1, 4))
ROW = Offer(STORE, ITEM, 4, Money.won(18000), "sold_out")


def test_today_ends_at_authorized_kst_cutoff_and_never_reopens_new_revision():
    window = sold_out_window(ROW, NOW, time(5), "today")
    assert window.due == datetime(2026, 12, 28, 20, tzinfo=UTC)
    assert not window.due_for(ROW, NOW)
    assert window.due_for(ROW, window.due)
    assert not window.due_for(replace(ROW, version=5), window.due)
    with pytest.raises(PermissionError):
        window.due_for(replace(ROW, store=OTHER), window.due)
    assert not sold_out_window(ROW, NOW, time(5)).due_for(ROW, window.due)
    assert sold_out_window(ROW, window.due, time(5), "today").due == window.due + timedelta(days=1)
    assert sold_out_window(ROW, NOW, time(5), "until", window.due).due == window.due
    with pytest.raises(BusinessRejected):
        sold_out_window(ROW, NOW, time(5), "until", NOW)
    with pytest.raises(BusinessRejected):
        sold_out_window(replace(ROW, status="on_sale"), NOW, time(5))


def test_channel_retry_must_be_bound_to_the_same_offer_and_variant():
    result = ChannelResult(ROW, "counter", "L", "failed")
    assert delivery_action(ROW, "counter", "L", result) == "retry"
    assert delivery_action(ROW, "counter", "L", replace(result, state="applied")) == "keep"
    assert delivery_action(ROW, "counter", "L", replace(result, state="unsupported")) == "manual"
    for unknown in [
        None,
        replace(result, state="unconfirmed"),
        replace(result, size="R"),
        replace(result, channel="app"),
        replace(result, offer=replace(ROW, version=2)),
    ]:
        assert delivery_action(ROW, "counter", "L", unknown) == "recheck"
    with pytest.raises(PermissionError):
        delivery_action(ROW, "counter", "L", replace(result, offer=replace(ROW, store=OTHER)))


def test_manager_rechecks_item_and_store_before_preparing_reopening(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace

    from restaurant.access.public import PermissionDeniedError
    from restaurant.catalog.public import CatalogChanges, CatalogPolicy, CatalogVariant
    from restaurant.catalog.service.apply_changes import CatalogChangeRepository

    ctx = SimpleNamespace(business_day_cutoff=time(5), role=None, store_id=STORE, session=None)
    catalog = SimpleNamespace(
        store_id=STORE,
        user=SimpleNamespace(id=OTHER),
        access=SimpleNamespace(open=lambda *_: nullcontext(ctx)),
    )
    row = SimpleNamespace(
        store_id=STORE, id=ITEM, version=4, price_amount=ROW.price, sale_status="sold_out"
    )
    monkeypatch.setattr(CatalogChangeRepository, "__init__", lambda self, ctx: None)
    monkeypatch.setattr(CatalogChangeRepository, "targets", lambda self, ids, lock: [row])
    allowed = [True]
    policy = CatalogPolicy(
        lambda *_: allowed[0],
        lambda *_: CatalogVariant(STORE, ITEM, "pizza", "counter", "L"),
        lambda *_: None,
    )
    service = CatalogChanges(catalog, policy, clock=lambda: NOW)
    window = service.plan_reopening(ITEM, 4, mode="today")
    assert service.reopening_quote(window) is None
    with pytest.raises(BusinessRejected, match="VERSION_CONFLICT"):
        service.plan_reopening(ITEM, 3)
    later = replace(service, clock=lambda: window.due)
    assert later.reopening_quote(window)["items"][0]["new_sale_status"] == "on_sale"
    result = ChannelResult(ROW, "counter", "L", "applied")
    assert later.channel_actions({ITEM: result}) == {ITEM: "keep"}
    row.version = 5
    assert later.reopening_quote(window) is None
    assert later.channel_actions({ITEM: result}) == {ITEM: "recheck"}
    allowed[0] = False
    with pytest.raises(PermissionDeniedError):
        later.reopening_quote(window)
    with pytest.raises(PermissionDeniedError):
        later.channel_actions({ITEM: result})
