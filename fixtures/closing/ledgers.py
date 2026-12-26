"""SIM-03 private synthetic formats. No file ingestion or production defaults."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from kino_contracts.closing import ClosingRequest

from fixtures.closing.discovery import SEOUL
from fixtures.closing.field import STORE


@dataclass(frozen=True)
class Receipt:
    number: int
    at: str
    key: str | None
    net: int


@dataclass(frozen=True)
class Item:
    ticket: int
    line: int
    at: str
    key: str | None
    gross: int
    discount: int
    cancelled: int


@dataclass(frozen=True)
class Book:
    origin: str
    store: UUID
    rows: tuple[Receipt, ...] | tuple[Item, ...]


ORDERS = Book(
    "synthetic-pos",
    STORE,
    (
        Receipt(11, "2026-01-02T04:00:00+09:00", "synthetic-S01", 8000),
        Receipt(12, "2026-01-03T03:59:59+09:00", "synthetic-S02", 5000),
        Receipt(13, "2026-01-03T04:00:00+09:00", "synthetic-S03", 7000),
    ),
)
ITEMS = Book(
    "synthetic-channel",
    STORE,
    (
        Item(90, 1, "2026-01-01T19:00:00Z", "synthetic-S01", 6000, 900, 0),
        Item(90, 2, "2026-01-01T19:00:00Z", "synthetic-S01", 4000, 0, 1000),
        Item(82, 1, "2026-01-02T18:59:59Z", "synthetic-S02", 5000, 100, 0),
        Item(74, 1, "2026-01-01T18:59:59Z", "synthetic-S03", 2700, 0, 0),
    ),
)


def selected(at):
    instant = datetime.fromisoformat(at)
    if instant.tzinfo is None:
        raise ValueError("missing timezone")
    return (instant.astimezone(SEOUL) - timedelta(hours=4)).date() == date(2026, 1, 2)


def item_rows(items):
    seen = set()
    headers = {}
    totals = {}
    for r in items:
        if not isinstance(r, Item) or any(
            type(v) is not int or v < 0
            for v in (r.ticket, r.line, r.gross, r.discount, r.cancelled)
        ):
            raise ValueError("invalid item")
        identity = r.ticket, r.line
        header = r.at, r.key
        net = r.gross - r.discount - r.cancelled
        if identity in seen or headers.setdefault(r.ticket, header) != header or net < 0:
            raise ValueError("ambiguous item or invalid deductions")
        seen.add(identity)
        totals[r.ticket] = totals.get(r.ticket, 0) + net
    # CLOSE-02 expects the same order total on every item in the group.
    return [
        dict(local_id=r.ticket, common_key=r.key, total=totals[r.ticket])
        for r in items
        if selected(r.at)
    ]


def normalize(orders: Book, items: Book) -> ClosingRequest:
    if (orders.origin, items.origin) != ("synthetic-pos", "synthetic-channel") or not all(
        isinstance(r, Receipt) for r in orders.rows
    ):
        raise ValueError("expected independent synthetic formats")

    def sheet(book, unit, rows):
        return dict(
            source=book.origin,
            store_id=book.store,
            business_date="2026-01-02",
            cutoff="04:00",
            channel="baemin",
            currency="KRW",
            basis="order_total",
            discounts="after_store_discount",
            cancellations="partial_on_order_day",
            row_unit=unit,
            rows=rows,
        )

    receipts = [
        dict(local_id=r.number, common_key=r.key, total=r.net)
        for r in orders.rows
        if selected(r.at)
    ]
    return ClosingRequest.model_validate(
        dict(
            base=sheet(orders, "order", receipts), other=sheet(items, "item", item_rows(items.rows))
        )
    )
