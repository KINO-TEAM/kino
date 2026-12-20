"""FIELD-01 desk exercise. Scripted examples only, with no live mode or POS access."""

from dataclasses import dataclass, replace
from typing import Literal


@dataclass(frozen=True)
class Timing:
    seconds: int
    inputs: int
    repeats: int

    def valid(self) -> bool:
        return (
            all(type(n) is int and n >= 0 for n in (self.seconds, self.inputs, self.repeats))
            and self.repeats <= self.inputs
        )


@dataclass(frozen=True)
class Order:
    key: str  # shared synthetic scenario reference, never a vendor ID
    won: int
    store: str = "A"
    day: str = "2026-01-02"
    menu: str = "sample-pizza"
    option: str = "large"
    quantity: int = 1
    confirmed: bool = True


@dataclass(frozen=True)
class Pair:
    reference: tuple[Order, ...]
    shadow: tuple[Order, ...]
    legacy: Timing
    kino: Timing


@dataclass(frozen=True)
class Comparison:
    reference: tuple[Order, ...]
    shadow: tuple[Order, ...]
    reasons: tuple[str, ...]
    delta: Timing | None
    measurements: tuple[Timing, Timing]


def _compare(pair: Pair) -> Comparison:
    reasons = set()
    if not pair.reference:
        reasons.add("empty")
    for side in (pair.reference, pair.shadow):
        if len({o.key for o in side}) != len(side):
            reasons.add("duplicate")
        for order in side:
            if order.confirmed is not True:
                reasons.add("unknown")
            if not all(
                isinstance(x, str) and x.strip() for x in (order.key, order.store, order.day)
            ):
                reasons.add("identity")
            if type(order.won) is not int or order.won < 0:
                reasons.add("amount")
            if (
                type(order.quantity) is not int
                or order.quantity < 1
                or not order.menu
                or not order.option
            ):
                reasons.add("content")

    if len(pair.reference) > len(pair.shadow):
        reasons.add("missing")
    if len(pair.reference) < len(pair.shadow):
        reasons.add("extra")
    # Duplicate rows must not overwrite one another during reconciliation.
    if "duplicate" not in reasons:
        expected = {order.key: order for order in pair.reference}
        actual = {order.key: order for order in pair.shadow}
        if expected.keys() != actual.keys():
            reasons.add("identity")
        for key in expected.keys() & actual.keys():
            left, right = expected[key], actual[key]
            if (left.store, left.day) != (right.store, right.day):
                reasons.add("identity")
            if left.won != right.won:
                reasons.add("amount")
            if (left.menu, left.option, left.quantity) != (
                right.menu,
                right.option,
                right.quantity,
            ):
                reasons.add("content")
    a, b = pair.legacy, pair.kino
    if not a.valid() or not b.valid():
        reasons.add("measurement")
    delta = (
        None
        if reasons
        else Timing(b.seconds - a.seconds, b.inputs - a.inputs, b.repeats - a.repeats)
    )
    return Comparison(pair.reference, pair.shadow, tuple(sorted(reasons)), delta, (a, b))


class Drill:
    """'legacy-only' is a paper acknowledgement. No state can enable a rollout."""

    def __init__(self):
        self._state: Literal["comparison", "hold", "legacy-only"] = "comparison"
        self._log: list[Comparison] = []

    @property
    def state(self) -> str:
        return self._state

    @property
    def log(self) -> tuple[Comparison, ...]:
        return tuple(self._log)

    @property
    def excluded_count(self) -> int:
        return sum(entry.reasons == ("measurement",) for entry in self._log)

    def compare(self, pair: Pair) -> Comparison:
        if self._state != "comparison":
            raise RuntimeError("comparison stopped")
        result = _compare(pair)
        self._log.append(result)
        if result.reasons and result.reasons != ("measurement",):
            self._state = "hold"
        return result

    def return_to_legacy(self, *, checked: bool) -> None:
        if self._state != "hold":
            raise RuntimeError("no pending handoff")
        if checked is not True:
            raise ValueError("manual ledger check required")
        self._state = "legacy-only"


def _examples() -> dict[str, Pair]:
    one = Order("S-01", 24900)
    sample = Pair((one,), (one,), Timing(31, 9, 2), Timing(27, 7, 1))
    return {
        "match": sample,
        "duplicate": replace(sample, shadow=(one, one)),
        "amount": replace(sample, shadow=(replace(one, won=25900),)),
        "lost": replace(sample, shadow=()),
        "extra": replace(sample, shadow=(one, replace(one, key="S-02"))),
        "unconfirmed": replace(sample, shadow=(replace(one, confirmed=False),)),
        "wrong-option": replace(sample, shadow=(replace(one, option="medium"),)),
        "wrong-key": replace(sample, shadow=(replace(one, key="S-02"),)),
    }


CASES = _examples()

if __name__ == "__main__":
    print("SYNTHETIC ONLY / no live operations or measured timings")
    for name, pair in CASES.items():
        drill = Drill()
        result = drill.compare(pair)
        print(name, drill.state, result.reasons or result.delta)
        if drill.state == "hold":
            # Script the acknowledgement for this paper exercise only.
            drill.return_to_legacy(checked=True)
            print("  simulated handoff", drill.state, "records", len(drill.log))
