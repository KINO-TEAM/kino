from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from restaurant.inventory.public import Ingredient, stock
from restaurant.shared.idempotency import BusinessRejected


def test_physical_count_offsets_live_stock_preserves_the_original_opening_and_reservations():
    balance = stock.Balance(32, 6, 2)
    updated = stock.counted(balance, 29)
    assert (updated.opening, updated.reserved, updated.consumed, updated.available) == (
        32,
        6,
        2,
        23,
    )
    assert updated.offset == -1
    assert stock.counted(updated, 29).offset == -1
    assert stock.counted(updated, 40).available == 34
    for invalid in (True, -1, 2.7):
        with pytest.raises(BusinessRejected):
            stock.counted(updated, invalid)


def test_counted_shortage_only_suggests_affected_variants_and_respects_limiting_ingredient():
    from restaurant.inventory.public import Recipe
    from restaurant.workflows.stock_closing import capacity

    store = uuid4()
    recipe = Recipe(store, "L", 1, (Ingredient("도우", "g", 415), Ingredient("치즈", "g", 100)))
    balances = {("도우", "g"): stock.Balance(1200, 0, 0), ("치즈", "g"): stock.Balance(200, 110, 0)}
    assert capacity(recipe, balances) == (0, (Ingredient("치즈", "g", 10),))
    balances["치즈", "g"] = stock.Balance(500, 0, 0)
    assert capacity(recipe, balances) == (2, ())
    del balances["치즈", "g"]
    assert capacity(recipe, balances) is None


@pytest.mark.parametrize("status", ["queued", "unknown", "printed", "failed"])
def test_no_reprint_without_fresh_human_decision(status):
    from restaurant.workflows.operation_slips import SlipRepository

    store, copy, attempt, device = uuid4(), uuid4(), uuid4(), uuid4()
    values = {("bridge-copy", copy): device}
    if status != "queued":
        values["bridge-result", copy] = (attempt, status)
    tx = SimpleNamespace(store=store, load=lambda s, k, r: values.get((k, r)))
    candidate = SimpleNamespace(id=copy, status="unknown")
    repo = SlipRepository(tx, None)
    with pytest.raises(BusinessRejected):
        repo.check_reprint(candidate)
    approved = SlipRepository(
        tx, None, lambda latest, outcome: latest.id == copy and outcome == status
    )
    if status == "queued":
        with pytest.raises(BusinessRejected):
            approved.check_reprint(candidate)
    else:
        approved.check_reprint(candidate)


def test_recipe_with_two_rows_of_same_ingredient_constrains_capacity_once():
    from restaurant.inventory.public import Recipe
    from restaurant.workflows.stock_closing import capacity

    cheese = Ingredient("치즈", "g", 50)
    recipe = Recipe(uuid4(), "혼합", 1, (cheese, cheese))
    assert capacity(recipe, {("치즈", "g"): stock.Balance(80, 0, 0)}) == (
        0,
        (Ingredient("치즈", "g", 20),),
    )


@pytest.mark.parametrize("kind", ["delivery", "customer", "kitchen"])
def test_approved_customer_fields_are_scoped_to_the_exact_copy_and_never_leak_to_other_kinds(kind):
    from contextlib import nullcontext

    from restaurant.access.public import Role
    from restaurant.workflows.operation_slips import CopyDesk
    from restaurant.workflows.slips import Content, Slip

    store, order, copy, actor = (uuid4() for _ in range(4))
    content = Content(kind, 42, 1, 1, None)
    row = Slip(copy, store, order, actor, None, content, "unknown")
    values = {
        "slip": row,
        "slip-page": (
            store,
            order,
            copy,
            content,
            "원본",
            (("피자", 1, (), None),),
            (),
            None,
            None,
        ),
    }
    ctx = SimpleNamespace(store_id=store, role=Role.OWNER, user=SimpleNamespace(id=actor))
    tx = SimpleNamespace(store=store, check=lambda s, u: None, load=lambda s, k, r: values[k])
    ops = SimpleNamespace(
        can_issue=lambda ctx: True, _open=lambda *args, **kw: nullcontext((ctx, tx))
    )
    fields = dict(
        scope=(store, order, copy, 1),
        store_delivery=True,
        contact_required=True,
        phone="전화",
        address="주소",
        delivery_note="배달",
        cooking_note="주방",
    )
    desk = CopyDesk(ops, approved_fields=lambda ctx, slip: fields)
    page = desk.page(order, copy)
    if kind == "delivery":
        assert (page.phone, page.address, page.delivery_note, page.cooking_note) == (
            "전화",
            "주소",
            "배달",
            None,
        )
        fields["store_delivery"] = False
        assert desk.page(order, copy).address is None and desk.page(order, copy).phone is None
    else:
        assert (page.phone, page.address, page.delivery_note, page.cooking_note) == (
            None,
            None,
            None,
            "주방",
        )
    fields["scope"] = (store, order, uuid4(), 1)
    with pytest.raises(PermissionError):
        desk.page(order, copy)


@pytest.mark.parametrize("offset", [-25, -1, 1, 25])
@pytest.mark.parametrize("waste", [1, 25])
@pytest.mark.parametrize("quantity", [1, 25, 50])
def test_adjustment_and_waste_survive_new_reservation_and_consumption(offset, waste, quantity):
    store = uuid4()
    identity = ("도우", "g")
    physical = 100 + offset - waste
    initial = stock.counted(stock.CountedBalance(100, 0, 0, 0, waste, 1), physical)
    rows = {(store, "balance", identity): initial}
    tx = SimpleNamespace(
        load=lambda *key: rows[key],
        save=lambda s, k, ref, value: rows.__setitem__((s, k, ref), value),
    )
    reserved = stock._adjust(tx, store, identity, quantity)
    consumed = stock._adjust(tx, store, identity, -quantity, quantity)
    for balance in (reserved, consumed):
        assert balance.available == physical - quantity
        assert (balance.offset, balance.wasted, balance.generation) == (offset, waste, 2)
    assert (consumed.reserved, consumed.consumed) == (0, quantity)
    assert stock.counted(consumed, physical - quantity) == replace(consumed, generation=3)
