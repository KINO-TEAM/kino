"""In-memory POS-04/SOURCE-01 rehearsal. No paths, credentials or production policy."""

import csv
import io
import re
from dataclasses import astuple, dataclass, fields
from datetime import date, datetime
from uuid import UUID

from kino_contracts.closing import ClosingRequest, ClosingResult
from restaurant.access.public import Permission, Role, require_permission
from restaurant.operations.public import compare_closing
from restaurant.shared.clock import to_utc

from fixtures.closing.field import STORE
from fixtures.closing.ledgers import ITEMS, ORDERS, Book, normalize

# The SIM-03 books alone define this synthetic export profile.
_PROFILE = normalize(ORDERS, ITEMS)
_DAY = _PROFILE.base.business_date


@dataclass(frozen=True)
class OwnerCheck:
    store: UUID
    actor: UUID
    epoch: int
    day: date
    expires_at: datetime
    verified: bool


@dataclass(frozen=True)
class Source:
    origin: str
    permission: str | None
    independent: bool | None
    route_verified: bool | None
    requires_reentry: bool | None
    key_verified: bool | None


def _authorize(tx, store, actor, epoch):
    role = tx.load(store, "role", actor)
    check = tx.load(store, "closing-approval", actor)
    if (
        store != STORE
        or role is not Role.OWNER
        or not isinstance(check, OwnerCheck)
        or check.verified is not True
        or type(epoch) is not int
        or type(check.epoch) is not int
        or (check.store, check.actor, check.epoch, check.day) != (store, actor, epoch, _DAY)
        or to_utc(tx.now) >= to_utc(check.expires_at)
    ):
        raise PermissionError
    require_permission(role, Permission.ORDER_READ)
    sources = tx.load(store, "closing-sources", _DAY)
    if not isinstance(sources, tuple) or len(sources) != 2:
        raise PermissionError
    for source, book in zip(sources, (ORDERS, ITEMS), strict=True):
        if (
            not isinstance(source, Source)
            or source.origin != book.origin
            or source.permission not in ("orders", "totals")
            or source.independent is not True
            or source.route_verified is not True
            or source.requires_reentry is not False
        ):
            raise PermissionError
    return sources


def _header(book, totals):
    sheet = _PROFILE.base if book == ORDERS else _PROFILE.other
    return [
        [
            book.origin,
            str(STORE),
            str(sheet.business_date),
            sheet.cutoff,
            sheet.channel,
            sheet.currency,
            sheet.basis,
            sheet.discounts,
            sheet.cancellations,
            "total" if totals else sheet.row_unit,
        ],
        ["total"] if totals else [f.name for f in fields(book.rows[0])],
    ]


def _aggregate(sheet):
    # SIM-03 repeats the order total on every line of the same ticket.
    return sum({r.local_id: r.total for r in sheet.rows}.values())


def sample_csv(book: Book, *, totals=False) -> bytes:
    if book not in (ORDERS, ITEMS):
        raise ValueError("unknown synthetic book")
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerows(_header(book, totals))
    if totals:
        writer.writerow([_aggregate(_PROFILE.base if book == ORDERS else _PROFILE.other)])
    else:
        writer.writerows(astuple(row) for row in book.rows)
    return out.getvalue().encode()


def _amount(value):
    if not re.fullmatch(r"0|[1-9][0-9]{0,15}", value) or int(value) > 2**53 - 1:
        raise ValueError
    return int(value)


def _parse(data, book, totals):
    if type(data) is not bytes or len(data) > 65536:
        raise ValueError
    reader = csv.reader(io.StringIO(data.decode("utf-8"), newline=""), strict=True)
    if [next(reader, None), next(reader, None)] != _header(book, totals):
        raise ValueError
    if totals:
        (row,) = reader
        (value,) = row
        return _amount(value)

    rows = []
    for cells, sample in zip(reader, book.rows, strict=True):
        values = {}
        for cell, field in zip(cells, fields(sample), strict=True):
            name = field.name
            if name in ("net", "gross", "discount", "cancelled"):
                values[name] = _amount(cell)
            elif name == "key" and not cell:
                values[name] = None
            elif cell == str(getattr(sample, name)):
                values[name] = getattr(sample, name)
            else:
                raise ValueError
        rows.append(type(sample)(**values))
    return Book(book.origin, book.store, tuple(rows))


def _totals(left, right):
    def sheet(profile, amount):
        return {
            **profile.model_dump(exclude={"rows"}),
            "row_unit": "order",
            "rows": [{"local_id": 1, "total": amount}],
        }

    return ClosingRequest.model_validate(
        {"base": sheet(_PROFILE.base, left), "other": sheet(_PROFILE.other, right)}
    )


def _request(pos, channel, sources):
    totals = any(s.permission == "totals" for s in sources)
    left = _parse(pos, ORDERS, totals)
    right = _parse(channel, ITEMS, totals)
    if totals:
        return _totals(left, right)
    request = normalize(left, right)
    scope = request.limit(STORE)
    if scope == "unavailable":
        raise ValueError
    if scope == "totals" or any(s.key_verified is not True for s in sources):
        return _totals(_aggregate(request.base), _aggregate(request.other))
    return request


def preview_csv(session, epoch: int, pos: bytes, channel: bytes, *, format="csv") -> ClosingResult:
    store, actor = session.store, session.actor
    with session.transaction(store, actor, "sim.closing.read") as tx:
        sources = _authorize(tx, store, actor, epoch)
        if format != "csv":
            raise ValueError("Excel 미지원 · 합성 CSV만 사용할 수 있어요.")
        try:
            request = _request(pos, channel, sources)
        except (ValueError, csv.Error):
            pass
        else:
            result = compare_closing(request, store)
            if (session.store, session.actor) != (store, actor) or (
                _authorize(tx, store, actor, epoch) != sources
            ):
                raise PermissionError
            return result
        # Drop the exception context as well as the rejected input.
        raise ValueError("invalid synthetic CSV")
