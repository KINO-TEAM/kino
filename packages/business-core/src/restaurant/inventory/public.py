"""Synthetic recipes. Half portions, sets and toppings have explicit variant recipes."""

from collections import Counter
from dataclasses import dataclass, replace
from uuid import UUID

from restaurant.shared.idempotency import BusinessRejected

from . import stock as stock

BASE_UNITS = ("g", "ml", "개")


def _positive(value):
    return type(value) is int and value > 0


def _label(value):
    return type(value) is str and bool(value) and value.strip() == value and value.isprintable()


@dataclass(frozen=True)
class Ingredient:
    name: str
    unit: str
    quantity: int

    def __post_init__(self):
        if not (_positive(self.quantity) and _label(self.name) and _label(self.unit)):
            raise ValueError("ingredient")


@dataclass(frozen=True)
class Recipe:
    store: UUID
    variant: str
    version: int
    ingredients: tuple[Ingredient, ...]

    def __post_init__(self):
        if (
            not _label(self.variant)
            or not _positive(self.version)
            or type(self.ingredients) is not tuple
            or not self.ingredients
            or any(type(i) is not Ingredient for i in self.ingredients)
        ):
            raise ValueError("recipe")


@dataclass(frozen=True)
class Selection:
    store: UUID
    order: UUID
    lines: tuple[tuple[str, int, int], ...]  # variant, version, quantity
    revision: int = 1

    def __post_init__(self):
        if (
            not _positive(self.revision)
            or type(self.order) is not UUID
            or type(self.lines) is not tuple
            or not self.lines
        ):
            raise ValueError("selection")
        for line in self.lines:
            if (
                type(line) is not tuple
                or len(line) != 3
                or not _label(line[0])
                or not all(map(_positive, line[1:]))
            ):
                raise ValueError("invalid recipe line")


@dataclass(frozen=True)
class Requirements:
    store: UUID
    selection: Selection
    ingredients: tuple[Ingredient, ...]
    shortages: tuple[Ingredient, ...] = ()


def _convert(tx, store, item):
    if item.unit in BASE_UNITS:
        return item
    conversion = tx.settings.get("conversions", {}).get((store, item.name, item.unit))
    if (
        type(conversion) is not tuple
        or len(conversion) != 2
        or conversion[0] not in BASE_UNITS
        or not _positive(conversion[1])
    ):
        raise BusinessRejected("CONVERSION")
    return Ingredient(item.name, conversion[0], item.quantity * conversion[1])


def save_recipe(tx, recipe: Recipe) -> Recipe:
    store = recipe.store
    version = tx.load(store, "recipe-version", recipe.variant) or 0
    identity = (recipe.variant, recipe.version)
    if version + 1 != recipe.version or tx.load(store, "recipe", identity) is not None:
        raise BusinessRejected("STALE")
    normalized = replace(
        recipe, ingredients=tuple(_convert(tx, store, i) for i in recipe.ingredients)
    )
    for item in normalized.ingredients:
        unit = tx.load(store, "base-unit", item.name)
        if unit is not None and unit != item.unit:
            raise BusinessRejected("UNIT")
        tx.save(store, "base-unit", item.name, item.unit)
    tx.save(store, "recipe", identity, normalized)
    tx.save(store, "recipe-version", recipe.variant, recipe.version)
    return normalized


def pin(tx, selection: Selection) -> Requirements:
    store = selection.store
    previous = tx.load(store, "requirements", selection.order)
    if previous:
        if previous.store != store:
            raise PermissionError
        if previous.selection != selection:
            raise BusinessRejected("PINNED")
        return previous
    if selection.revision != 1:
        raise BusinessRejected("REVISION")
    return _save(tx, _requirements(tx, selection))


def _requirements(tx, selection):
    store = selection.store
    totals = Counter()
    for variant, version, quantity in selection.lines:
        row = tx.load(store, "recipe", (variant, version))
        if row is None:
            raise BusinessRejected("MISSING_RECIPE")
        if (row.store, row.variant, row.version) != (store, variant, version):
            raise PermissionError
        for item in row.ingredients:
            totals[item.name, item.unit] += item.quantity * quantity
    return Requirements(
        store, selection, tuple(Ingredient(*key, n) for key, n in sorted(totals.items()))
    )


def _save(tx, result):
    selection = result.selection
    identity = (selection.order, selection.revision)
    if tx.load(result.store, "requirements-history", identity) is not None:
        raise BusinessRejected("REVISION")
    tx.save(result.store, "requirements-history", identity, result)
    tx.save(result.store, "requirements", selection.order, result)
    return result


def current_selection(tx, store: UUID, order: UUID, revision: int) -> Selection:
    plan = tx.load(store, "requirements", order)
    if plan is None or plan.selection.revision != revision:
        raise BusinessRejected("REVISION")
    if (plan.store, plan.selection.store, plan.selection.order) != (store, store, order):
        raise PermissionError
    if tx.load(store, "requirements-history", (order, revision)) != plan:
        raise BusinessRejected("REVISION")
    return plan.selection


def revise_reservation(tx, updated: Selection) -> Requirements:
    """Called inside the order transaction, under the same lock as stock events."""
    store, order = updated.store, updated.order
    current_selection(tx, store, order, updated.revision - 1)
    previous = tx.load(store, "requirements", order)
    result = _requirements(tx, updated)
    warnings = stock.rebalance(tx, store, order, previous.ingredients, result.ingredients)
    return _save(tx, replace(result, shortages=warnings))
