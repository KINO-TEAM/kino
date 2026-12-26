from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.inventory.public import Ingredient, Recipe, Selection
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money
from restaurant.workflows.recipe_book import freeze, publish

from fixtures.atomic import Store

A, B, USER, ORDER = (UUID(int=n) for n in range(1, 5))
half = Recipe(A, "half-cheese:L", 1, (Ingredient("치즈", "봉", 1),))
other = Recipe(A, "half-potato:L", 1, (Ingredient("치즈", "g", 40), Ingredient("소스", "ml", 10)))
extra = Recipe(A, "topping", 1, (Ingredient("치즈", "g", 15),))
pair = Recipe(A, "set:L", 1, (Ingredient("도우", "개", 1), Ingredient("콜라", "개", 2)))
small = Recipe(A, "cheese:R", 1, (Ingredient("치즈", "g", 80), Ingredient("도우", "개", 1)))
chosen = Selection(
    A,
    ORDER,
    ((half.variant, 1, 1), (other.variant, 1, 1), (extra.variant, 1, 2), (pair.variant, 1, 1)),
)


def store():
    return Store(
        {(A, USER), (B, USER)},
        datetime(2026, 1, 1, tzinfo=UTC),
        conversions={(A, "치즈", "봉"): ("g", 60), (B, "치즈", "봉"): ("g", 50)},
    )


def test_halves_toppings_set_and_package_are_versioned_per_store():
    db = store()
    for sid, expected in ((A, 130), (B, 120)):
        s = db.session(sid, USER)
        for recipe in (half, other, extra, pair, small):
            item = replace(recipe, store=sid)
            assert publish(s, item, item.variant) == publish(s, item, item.variant)
        choice = replace(chosen, store=sid)
        old = freeze(s, choice, "order")
        assert old == freeze(s, choice, "order")
        assert {(i.name, i.unit): i.quantity for i in old.ingredients} == {
            ("치즈", "g"): expected,
            ("소스", "ml"): 10,
            ("도우", "개"): 1,
            ("콜라", "개"): 2,
        }
        db.settings["conversions"][sid, "치즈", "봉"] = ("g", 70)
        publish(s, replace(half, store=sid, version=2), "change")
        assert old == freeze(s, choice, "replay")
        updated = replace(choice, lines=((half.variant, 2, 1),))
        with pytest.raises(BusinessRejected, match="PINNED"):
            freeze(s, updated, "new")
        with pytest.raises(KeyReused):
            freeze(s, updated, "order")
        now = freeze(
            s,
            replace(
                updated, order=UUID(int=99), lines=((small.variant, 1, 1), (half.variant, 2, 1))
            ),
            "another",
        )
        assert Ingredient("치즈", "g", 150) in now.ingredients
    with pytest.raises(PermissionError):
        freeze(db.session(B, USER), chosen, "order")
    with pytest.raises(PermissionError):
        publish(db.session(B, USER), half, half.variant)


@pytest.mark.parametrize("conversion", [None, ("g", 0), ("g", True), ("봉", 2), ("g", 1.5)])
def test_missing_or_invalid_conversion_is_not_zero(conversion):
    db = store()
    db.settings["conversions"][A, "치즈", "봉"] = conversion
    with pytest.raises(BusinessRejected, match="CONVERSION"):
        publish(db.session(A, USER), half, "write")
    assert not db.rows


def test_missing_version_conflicting_units_and_overwrites_fail():
    db = store()
    s = db.session(A, USER)
    publish(s, half, "one")
    with pytest.raises(BusinessRejected):
        publish(s, half, "overwrite")
    with pytest.raises(BusinessRejected):
        freeze(s, chosen, "order")
    with pytest.raises(BusinessRejected):
        publish(s, replace(half, version=2, ingredients=(Ingredient("치즈", "ml", 25),)), "bad")
    assert not db.load(A, "requirements", ORDER)


def test_missing_conversion_table_or_foreign_package_cannot_supply_a_factor():
    db = store()
    session = db.session(A, USER)
    del db.settings["conversions"][A, "치즈", "봉"]
    with pytest.raises(BusinessRejected, match="CONVERSION"):
        publish(session, half, "write")
    db.settings["conversions"] = None
    with pytest.raises(BusinessRejected, match="CONVERSION"):
        publish(session, half, "write")
    assert not db.rows


def test_repin_with_a_new_key_requires_matching_history():
    db = store()
    session = db.session(A, USER)
    publish(session, half, "publish")
    selection = Selection(A, ORDER, ((half.variant, 1, 1),))
    freeze(session, selection, "first")
    db.save(A, "requirements-history", (ORDER, 1), None)
    with pytest.raises(BusinessRejected, match="REVISION"):
        freeze(session, selection, "again")


def test_linked_sale_must_include_free_options_when_first_pinned():
    db = store()
    session = db.session(A, USER)
    publish(session, half, "base")
    combined = Recipe(A, "half-with-extra", 1, (*half.ingredients, Ingredient("치즈", "g", 30)))
    publish(session, combined, "with-option")
    menu, option = UUID(int=51), UUID(int=52)
    free = SimpleNamespace(option_id=option, quantity=2, price_delta=Money.won(0))
    line = SimpleNamespace(menu_item_id=menu, quantity=1, options=(free,))
    snapshot = SimpleNamespace(store_id=A, items=(line,))
    order = SimpleNamespace(order=ORDER, version=1, snapshot=snapshot)
    selection = Selection(A, ORDER, ((half.variant, 1, 1),))
    db.save(A, "sale", ORDER, SimpleNamespace(order=order, selection=selection))
    db.settings["variants"] = {(A, menu, ()): (half.variant, 1)}
    with pytest.raises(BusinessRejected, match="MISSING_RECIPE"):
        freeze(session, selection, "without-option")
    db.settings["variants"][A, menu, ((option, 2),)] = (combined.variant, 1)
    with pytest.raises(BusinessRejected, match="MISSING_RECIPE"):
        freeze(session, selection, "wrong-version")
    assert db.load(A, "requirements", ORDER) is None
    selected = replace(selection, lines=((combined.variant, 1, 1),))
    db.save(A, "sale", ORDER, SimpleNamespace(order=order, selection=selected))
    pinned = freeze(session, selected, "complete")
    assert pinned.ingredients == (Ingredient("치즈", "g", 90),)
    db.settings["variants"].clear()
    assert freeze(session, selected, "replay") == pinned
