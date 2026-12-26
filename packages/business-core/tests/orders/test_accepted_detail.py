"""Compare the persisted POS v1 order with its original receipt and input."""

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, Permission, Role
from restaurant.orders import ledger
from restaurant.orders.repository import StoredLine, StoredOrder
from restaurant.orders.repository.models import Order, OrderItem, OrderItemOption
from restaurant.shared.db.writes import Binding, WriteScope
from restaurant.shared.idempotency import InputHasher, Receipt, ResultUnavailable
from restaurant.shared.money import Money
from restaurant.workflows import public

STORE, ACTOR, ORDER, ITEM, MENU, GROUP, OPTION, OTHER = (UUID(int=i) for i in range(1, 9))
NOW = datetime(2026, 11, 30, 15, tzinfo=UTC)


@pytest.fixture
def acceptance():
    ctx = SimpleNamespace(store_id=STORE, user=AuthenticatedUser(ACTOR), role=Role.STAFF)
    order = Order(
        id=ORDER,
        store_id=STORE,
        version=1,
        created_by_type="user",
        created_by_id=ACTOR,
        order_no=4,
        status="accepted",
        channel="pos",
        ordered_at=NOW,
        business_date=NOW.date(),
        items_total_amount=Money.won(25000),
        total_amount=Money.won(25000),
    )
    line = OrderItem(
        id=ITEM,
        store_id=STORE,
        order_id=ORDER,
        line_no=1,
        menu_item_id=MENU,
        name="콤비",
        base_price_amount=Money.won(12000),
        unit_price_amount=Money.won(12500),
        line_total_amount=Money.won(25000),
        quantity=2,
    )
    option = OrderItemOption(
        store_id=STORE,
        order_item_id=ITEM,
        position=1,
        option_group_id=GROUP,
        option_group_name="토핑",
        price_rule="sum",
        option_id=OPTION,
        name="치즈",
        price_delta_amount=Money.won(500),
        quantity=1,
    )
    receipt = dict(
        id=str(ORDER),
        version=1,
        status="accepted",
        channel="pos",
        order_no=4,
        total={"amount": 25000, "currency": "KRW"},
        ordered_at=NOW.isoformat(),
        business_date=NOW.date().isoformat(),
    )
    items = [dict(menu_item_id=str(MENU), quantity=2, options=[dict(option_id=str(OPTION))])]
    return ctx, StoredOrder(order, (StoredLine(line, (option,)),), ()), receipt, items


def test_recovery_reads_original_lines_with_implicit_option_quantity(acceptance):
    detail = ledger.verified_acceptance(*acceptance)
    assert (detail["id"], detail["version"], detail["order_no"]) == (ORDER, 1, 4)
    assert detail["items"][0]["unit_price"]["amount"] == 12500
    assert detail["items"][0]["selected_options"][0]["price_delta"]["amount"] == 500


@pytest.mark.parametrize("outcome", ["confirmed", "missing", "retryable", "fresh", "unknown_hash"])
def test_only_confirmed_receipts_reach_detail_in_the_same_read_scope(
    acceptance, monkeypatch, outcome
):
    ctx, stored, receipt, items = acceptance
    ctx.session = object()
    hasher = InputHasher(1, {1: bytes(range(32))})
    data = {"items": items}
    calls = []

    @contextmanager
    def access(user, store, permission):
        assert (user, store, permission) == (ctx.user, STORE, Permission.ORDER_READ)
        calls.append("open")
        try:
            yield ctx
        finally:
            calls.append("close")

    def inspect(session, scope, request, signer, clock):
        assert session is ctx.session and scope == WriteScope(STORE, ACTOR)
        assert request.contract.operation == "orders.order.create"
        assert (request.key, request.command, signer, clock()) == ("lost", data, hasher, NOW)
        calls.append("inspect")
        if outcome == "unknown_hash":
            raise ValueError
        if outcome in ("missing", "retryable"):
            return Binding(None if outcome == "missing" else OTHER, 1, signer.digest(data))
        return Receipt(201, receipt, 1, outcome == "confirmed")

    def detail(current, body, requested):
        assert current is ctx
        calls.append("detail")
        return ledger.verified_acceptance(current, stored, body, requested)

    monkeypatch.setattr(public, "inspect_key", inspect)
    monkeypatch.setattr(public, "accepted_detail", detail)
    service = public.OrderService(SimpleNamespace(open=access), ctx.user, STORE)
    args = dict(key="lost", hasher=hasher, correlation_id=OTHER, clock=lambda: NOW)
    if outcome == "confirmed":
        assert service.recover(data, **args)["id"] == ORDER
        assert calls == ["open", "inspect", "detail", "close"]
    else:
        with pytest.raises(ResultUnavailable):
            service.recover(data, **args)
        assert calls == ["open", "inspect", "close"]


@pytest.mark.parametrize(
    "change",
    [
        dict(id=str(OTHER)),
        dict(version=True),
        dict(order_no=5),
        dict(ordered_at="2026-11-30T15:00:01+00:00"),
        dict(total={"amount": 24999, "currency": "KRW"}),
        dict(memo="forbidden"),
    ],
)
def test_receipt_must_be_exactly_the_first_creation_response(acceptance, change):
    ctx, stored, receipt, items = acceptance
    with pytest.raises(ResultUnavailable):
        ledger.verified_acceptance(ctx, stored, receipt | change, items)


@pytest.mark.parametrize(
    ("part", "field", "value"),
    [
        ("order", "store_id", OTHER),
        ("order", "created_by_id", OTHER),
        ("order", "created_by_type", "system"),
        ("order", "version", 2),
        ("order", "items_total_amount", Money.won(0)),
        ("item", "store_id", OTHER),
        ("item", "menu_item_id", OTHER),
        ("item", "quantity", 1),
        ("item", "unit_price_amount", Money.won(13000)),
        ("option", "order_item_id", OTHER),
        ("option", "option_id", OTHER),
        ("option", "quantity", 2),
        ("option", "price_delta_amount", Money.won(1000)),
    ],
)
def test_never_substitute_a_different_order_revision_line_or_option(acceptance, part, field, value):
    _, stored, _, _ = acceptance
    line = stored.lines[0]
    setattr(
        {"order": stored.order, "item": line.item, "option": line.options[0]}[part], field, value
    )
    with pytest.raises(ResultUnavailable):
        ledger.verified_acceptance(*acceptance)


@pytest.mark.parametrize("change", [dict(quantity=True), dict(options=[]), dict(options=[{}])])
def test_recovery_rejects_inconsistent_selection_even_with_matching_header(acceptance, change):
    ctx, stored, receipt, items = acceptance
    with pytest.raises(ResultUnavailable):
        ledger.verified_acceptance(ctx, stored, receipt, [items[0] | change])


def test_recovery_compares_aware_instants(acceptance):
    ctx, stored, receipt, items = acceptance
    detail = ledger.verified_acceptance(
        ctx, stored, dict(receipt, ordered_at="2026-12-01T00:00:00+09:00"), items
    )
    assert detail["id"] == ORDER
    with pytest.raises(ResultUnavailable):
        ledger.verified_acceptance(
            ctx, stored, dict(receipt, ordered_at="2026-11-30T15:00:00"), items
        )
