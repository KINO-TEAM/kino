"""ADR-016 synthetic inputs. Neither an inventory policy nor production conversion factors."""

from uuid import uuid4

import pytest
from restaurant.shared.idempotency import InputHasher, Receipt
from sqlalchemy import text

from fixtures.recipe_rehearsal import Amount, RecipeExample


@pytest.fixture
def example():
    return RecipeExample(
        factors={"치즈": {"g": 1, "kg": 1000}, "도우": {"개": 1}, "소스": {"mL": 1, "L": 1000}},
        recipes={
            "A": {"치즈": Amount(125, "g"), "도우": Amount(1, "개"), "소스": Amount(30, "mL")},
            "B": {"치즈": Amount(100, "g"), "도우": Amount(1, "개")},
        },
    )


def test_sum_same_ingredient_in_multiple_lines_before_comparison(example):
    stock = {"치즈": Amount(1, "kg"), "도우": Amount(9, "개"), "소스": Amount(1, "L")}
    before = stock.copy()
    result = example.compare([("A", 3), ("B", 3), ("A", 3)], stock)
    assert result.required == {"치즈": 1050, "도우": 9, "소스": 180}
    assert result.short == {"치즈": 50}
    assert stock == before


def test_exact_boundary_and_explicit_zero(example):
    stock = {"치즈": Amount(1, "kg"), "도우": Amount(8, "개"), "소스": Amount(240, "mL")}
    assert example.compare([("A", 8)], stock).short == {}
    stock["소스"] = Amount(0, "L")
    assert example.compare([("A", 8)], stock).short == {"소스": 240}


@pytest.mark.parametrize("value", [-1, True, 1.25, "3"])
def test_only_explicit_nonnegative_integer_fixture_amounts(example, value):
    with pytest.raises(ValueError):
        Amount(value, "g")
    with pytest.raises(ValueError):
        example.compare([("B", value)], {"도우": Amount(1, "개"), "치즈": Amount(1, "kg")})


def test_unknown_inputs_are_not_shortages(example):
    for missing in (
        {},
        {"도우": Amount(1, "개"), "치즈": Amount(1, "mL")},
        {"도우": Amount(1, "개"), "치즈": Amount(1, "봉")},
    ):
        with pytest.raises(ValueError):
            example.compare([("B", 1)], missing)
    with pytest.raises(ValueError):
        example.compare([("absent", 1)], {})
    with pytest.raises(ValueError):
        RecipeExample({"치즈": {"g": 1}}, {"A": {"치즈": Amount(10, "mL")}})
    with pytest.raises(ValueError):
        RecipeExample({"치즈": {"g": -1}}, {"A": {"치즈": Amount(10, "g")}})


@pytest.mark.integration
def test_synthetic_shortage_does_not_gate_existing_local_order(synthetic_order, migrator_engine):
    service, item = synthetic_order
    key = str(item)
    example = RecipeExample({"x": {"u": 1}}, {key: {"x": Amount(2, "u")}})
    stock = {"x": Amount(1, "u")}
    assert example.compare([(key, 1)], stock).short == {"x": 1}
    receipt = service.create(
        {"items": [{"menu_item_id": key, "quantity": 1}]},
        key="recipe-probe",
        correlation_id=uuid4(),
        hasher=InputHasher(active=1, keys={1: b"z" * 32}),
    )
    assert isinstance(receipt, Receipt) and receipt.status == 201
    with migrator_engine.connect() as db:
        assert (
            db.scalar(
                text("SELECT count(*) FROM orders.orders WHERE store_id=:store AND id=:id"),
                {"store": service.store_id, "id": receipt.body["id"]},
            )
            == 1
        )
    assert stock == {"x": Amount(1, "u")}
