"""Synthetic recipes. Half portions, sets and toppings have explicit variant recipes."""

from collections import Counter
from collections.abc import Mapping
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


def _convert(conversions, store, item):
    if item.unit in BASE_UNITS:
        return item
    if not isinstance(conversions, Mapping):
        raise BusinessRejected("CONVERSION")
    conversion = conversions.get((store, item.name, item.unit))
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
    conversions = tx.settings.get("conversions")
    normalized = replace(
        recipe, ingredients=tuple(_convert(conversions, store, i) for i in recipe.ingredients)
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
        return stock.current_plan(tx, store, selection.order, selection.revision)
    if selection.revision != 1:
        raise BusinessRejected("REVISION")
    result, recipes = _requirements(tx, selection)
    return _save(tx, result, recipes)


def _ingredients(selection, recipes):
    if len(recipes) != len(selection.lines):
        raise BusinessRejected("REVISION")
    totals = Counter()
    for (variant, version, quantity), row in zip(selection.lines, recipes, strict=True):
        if row.store != selection.store:
            raise PermissionError
        if (row.variant, row.version) != (variant, version):
            raise BusinessRejected("REVISION")
        for item in row.ingredients:
            totals[item.name, item.unit] += item.quantity * quantity
    return tuple(Ingredient(*key, n) for key, n in sorted(totals.items()))


def _requirements(tx, selection, previous=None):
    store = selection.store
    remaining = Counter()
    pinned = {}
    if previous is not None:
        prior = previous.selection
        rows = tx.load(store, "requirements-recipes", (prior.order, prior.revision))
        if not rows or _ingredients(prior, rows) != previous.ingredients:
            raise BusinessRejected("REVISION")
        for (variant, version, count), row in zip(prior.lines, rows, strict=True):
            remaining[variant, version] += count
            pinned[variant, version] = row

    # A retired version covers only the quantity already pinned, even across split lines.
    recipes = []
    for variant, version, quantity in selection.lines:
        identity = (variant, version)
        remaining[identity] -= quantity
        row = pinned.get(identity)
        if remaining[identity] < 0:
            published = tx.load(store, "recipe", identity)
            if published is None:
                raise BusinessRejected("MISSING_RECIPE")
            if row is not None and published != row:
                raise BusinessRejected("REVISION")
            row = published
        recipes.append(row)
    return Requirements(store, selection, _ingredients(selection, recipes)), tuple(recipes)


def _save(tx, result, recipes):
    selection = result.selection
    identity = (selection.order, selection.revision)
    if tx.load(result.store, "requirements-history", identity) is not None:
        raise BusinessRejected("REVISION")
    tx.save(result.store, "requirements-recipes", identity, recipes)
    tx.save(result.store, "requirements-history", identity, result)
    tx.save(result.store, "requirements", selection.order, result)
    return result


def current_selection(tx, store: UUID, order: UUID, revision: int) -> Selection:
    plan = stock.current_plan(tx, store, order, revision)
    recipes = tx.load(store, "requirements-recipes", (order, revision))
    if not recipes or _ingredients(plan.selection, recipes) != plan.ingredients:
        raise BusinessRejected("REVISION")
    return plan.selection


def revise_reservation(tx, updated: Selection, *, kitchen_ticket=None) -> Requirements:
    """Called inside the order transaction, under the same lock as stock events."""
    store, order = updated.store, updated.order
    previous = stock.current_plan(tx, store, order, updated.revision - 1)
    result, recipes = _requirements(tx, updated, previous)
    warnings = stock.rebalance(tx, previous, result, kitchen_ticket=kitchen_ticket)
    return _save(tx, replace(result, shortages=warnings), recipes)


def opening_balance(tx, key: tuple[str, str], opening: int) -> stock.Balance:
    """Reading the configured opening must never replace a recorded balance."""
    balance = tx.load(tx.store, "balance", key)
    if balance is None:
        return stock.Balance(opening, 0, 0)
    if not isinstance(balance, stock.Balance) or balance.opening != opening:
        raise RuntimeError("opening stock changed")
    return balance


def activate_recipe(tx, recipe: Recipe) -> bool:
    """Publish the next revision or verify an exact replay of the current recipe."""
    if recipe.store != tx.store:
        raise PermissionError
    version = tx.load(tx.store, "recipe-version", recipe.variant) or 0
    if version + 1 == recipe.version:
        save_recipe(tx, recipe)
        return True
    if (
        version != recipe.version
        or tx.load(tx.store, "recipe", (recipe.variant, recipe.version)) != recipe
    ):
        raise RuntimeError("recipe mismatch")
    return False
