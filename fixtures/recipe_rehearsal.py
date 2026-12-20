"""Integer recipe examples for rehearsal only. No implicit units or shortage decision."""

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Amount:
    value: int
    unit: str

    def __post_init__(self):
        if type(self.value) is not int or self.value < 0 or not self.unit:
            raise ValueError("invalid sample amount")


@dataclass(frozen=True)
class Comparison:
    """Counts in the smallest unit supplied per ingredient (factor 1)."""

    required: dict[str, int]
    short: dict[str, int]


class RecipeExample:
    def __init__(
        self, factors: Mapping[str, Mapping[str, int]], recipes: Mapping[str, Mapping[str, Amount]]
    ):
        self._factors = {k: dict(units) for k, units in factors.items()}
        for units in self._factors.values():
            if 1 not in units.values() or any(
                not unit or type(n) is not int or n < 1 for unit, n in units.items()
            ):
                raise ValueError("invalid sample conversion")
        self._recipes = {
            menu: {
                ingredient: self.units(ingredient, amount) for ingredient, amount in amounts.items()
            }
            for menu, amounts in recipes.items()
        }

    def units(self, ingredient: str, amount: Amount) -> int:
        try:
            return amount.value * self._factors[ingredient][amount.unit]
        except KeyError:
            raise ValueError("unsupported sample unit or ingredient") from None

    def compare(self, lines: Iterable[tuple[str, int]], stock: Mapping[str, Amount]) -> Comparison:
        required: Counter[str] = Counter()
        for menu, qty in lines:
            if menu not in self._recipes or type(qty) is not int or qty <= 0:
                raise ValueError("unknown recipe or invalid quantity")
            for ingredient, value in self._recipes[menu].items():
                required[ingredient] += qty * value
        available = {k: self.units(k, amount) for k, amount in stock.items()}
        if not required.keys() <= available.keys():
            raise ValueError("unknown stock level")
        short = {k: n - available[k] for k, n in required.items() if n > available[k]}
        return Comparison(dict(required), short)
