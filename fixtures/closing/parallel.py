"""Read-only SIM-04 replay. Counts fixture actions, never wall-clock time."""

from dataclasses import dataclass
from uuid import UUID

from restaurant.operations.public import compare_closing

from fixtures.closing.ledgers import ITEMS, ORDERS, Book, normalize


@dataclass(frozen=True)
class Step:
    events: tuple[str, ...]
    delta: int | None
    order_differences: int | None = None
    reason: str | None = None
    elapsed_seconds: None = None

    @property
    def inputs(self):
        return self.events.count("enter_total")

    @property
    def returns(self):
        return self.events.count("back_to_ledger")


@dataclass(frozen=True)
class Run:
    manual: Step
    preview: Step
    excluded: tuple[tuple[str, int], ...]


def replay(store: UUID, *, confirmed: bool, expired: bool = False, items: Book = ITEMS) -> Run:
    if confirmed is not True:
        raise PermissionError("confirmation required")
    if store != ORDERS.store or store != items.store:
        raise PermissionError("store mismatch")
    request = normalize(ORDERS, items)
    if request.limit(store) == "unavailable":
        raise ValueError("unavailable comparison")
    excluded = (
        ("order_outside_day", len(ORDERS.rows) - len(request.base.rows)),
        ("item_outside_day", len(items.rows) - len(request.other.rows)),
    )

    # Re-enter each displayed total once. Repeated item rows carry order totals.
    events = ["open_worksheet"]
    amounts = []
    for sheet in (request.base, request.other):
        shown = sum({row.local_id: row.total for row in sheet.rows}.values())
        events.append("enter_total")
        amounts.append(int(str(shown)))
    events.append("back_to_ledger")
    manual = Step(tuple(events), amounts[1] - amounts[0])
    if expired:
        preview = Step(("open_preview", "expired", "back_to_ledger"), None, reason="expired")
    else:
        result = compare_closing(request, store).root
        if result.scope == "unavailable":
            raise ValueError("unavailable comparison")
        preview = Step(
            ("open_preview", "compare", "back_to_ledger"),
            result.delta,
            len(result.differences) if result.scope == "orders" else None,
        )
    return Run(manual, preview, excluded)


if __name__ == "__main__":
    print(replay(ORDERS.store, confirmed=True))
