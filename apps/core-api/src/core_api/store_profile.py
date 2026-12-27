"""Server-only mapping. Never infer a recipe or a principal from product text."""

import json
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from restaurant.access.public import Permission
from restaurant.inventory.public import Ingredient, Recipe, save_recipe
from restaurant.workflows.operating import ProductionMap
from restaurant.workflows.operation_schema import require_store_schema


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Device(Entry):
    device: UUID
    user: UUID
    epoch: int = Field(strict=True, ge=1, le=2**53 - 1)
    use: Literal["pos", "kitchen", "display"]
    code_hash: str = Field(pattern="^[0-9a-f]{64}$", repr=False)
    enroll_until: AwareDatetime


class Stock(Entry):
    name: str = Field(min_length=1, max_length=100)
    unit: Literal["g", "ml", "개"]
    quantity: int = Field(strict=True, ge=0, le=10**9)


class Option(Entry):
    id: UUID
    quantity: int = Field(strict=True, ge=1)


class Formula(Entry):
    item: UUID
    options: tuple[Option, ...] = ()
    pizza: bool = Field(strict=True)
    variant: str
    version: int = Field(strict=True, ge=1)
    ingredients: tuple[Stock, ...] = Field(min_length=1)

    def identity(self):
        return self.item, tuple(sorted((o.id, o.quantity) for o in self.options))

    def recipe(self, store):
        return Recipe(
            store,
            self.variant,
            self.version,
            tuple(Ingredient(i.name, i.unit, i.quantity) for i in self.ingredients),
        )


class StoreProfile(Entry):
    store: UUID
    worker: UUID
    origin: str
    interval: float = Field(default=2, ge=0.1, le=60, strict=True)
    lifetime: int = Field(default=28800, ge=60, le=86400, strict=True)
    pin_salt: str = Field(pattern="^[0-9a-f]{32}$", repr=False)
    pin_hash: str = Field(pattern="^[0-9a-f]{128}$", repr=False)
    devices: tuple[Device, ...] = Field(min_length=1, max_length=128)
    stock: tuple[Stock, ...] = Field(min_length=1)
    recipes: tuple[Formula, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def consistent(self):
        for key in ("device", "code_hash", "epoch"):
            if len({getattr(d, key) for d in self.devices}) != len(self.devices):
                raise ValueError("ambiguous device")
        supplies = {i.name: i.unit for i in self.stock}
        if len(supplies) != len(self.stock):
            raise ValueError("duplicate ingredient")
        variants = {}
        items = {}
        seen = set()
        for f in self.recipes:
            recipe = f.recipe(self.store)
            if (
                f.identity() in seen
                or len(set(o.id for o in f.options)) != len(f.options)
                or items.setdefault(f.item, f.pizza) != f.pizza
                or variants.setdefault(f.variant, recipe) != recipe
                or len({i.name for i in f.ingredients}) != len(f.ingredients)
                or any(supplies.get(i.name) != i.unit for i in f.ingredients)
            ):
                raise ValueError("ambiguous or incomplete mapping")
            seen.add(f.identity())
        return self

    def mapping(self):
        return ProductionMap(
            self.store,
            {f.identity(): (f.variant, f.version) for f in self.recipes},
            {f.item: f.pizza for f in self.recipes},
            {(i.name, i.unit): i.quantity for i in self.stock},
        )

    def prepare(self, ops, uow):
        # A replay can verify a published version but never overwrite counts or old recipes.
        with uow() as db:
            require_store_schema(db.connection())
        with ops._open(Permission.MENU_WRITE) as (_, tx):
            for i in self.stock:
                balance = tx.load(tx.store, "balance", (i.name, i.unit))
                if balance is not None and balance.opening != i.quantity:
                    raise RuntimeError("opening stock changed")
            for f in self.recipes:
                recipe = f.recipe(self.store)
                version = tx.load(tx.store, "recipe-version", f.variant) or 0
                if version + 1 == f.version:
                    save_recipe(tx, recipe)
                    tx.audit("recipe.activate", "accepted")
                elif (
                    version != f.version
                    or tx.load(tx.store, "recipe", (f.variant, f.version)) != recipe
                ):
                    raise RuntimeError("recipe mismatch")


def load_profile(path: str) -> StoreProfile:
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    try:
        return StoreProfile.model_validate(
            json.loads(Path(path).read_bytes(), object_pairs_hook=unique)
        )
    except (ValueError, OSError):
        pass
    raise RuntimeError("Missing or invalid store configuration")
