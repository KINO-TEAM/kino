"""매장 범위에서 저장된 주문 스냅샷만 읽는 장부."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from hashlib import sha256
from uuid import UUID

from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess, StoreContext
from restaurant.orders.domain.business_date import business_date_of
from restaurant.orders.domain.snapshots import ItemSnapshot, OptionSnapshot, OrderSnapshot
from restaurant.orders.repository.orders import OrderRepository, StoredLine, StoredOrder
from restaurant.shared.clock import utc_now
from restaurant.shared.idempotency import ResultUnavailable, canonical
from restaurant.shared.money import Money


class InvalidOrderCursor(ValueError):
    pass


def creation_fields(row) -> dict:
    """The JSON fields shared by the original receipt and placement event."""
    return dict(
        order_no=row.order_no,
        status=row.status,
        channel=row.channel,
        ordered_at=row.ordered_at.isoformat(),
        business_date=row.business_date.isoformat(),
        total=row.total_amount.to_contract(),
    )


def _verify_line(line: StoredLine, order, position: int, requested: dict) -> ItemSnapshot:
    item = line.item
    if (
        item.store_id != order.store_id
        or item.order_id != order.id
        or item.line_no != position
        or str(item.menu_item_id) != requested["menu_item_id"]
        or type(requested["quantity"]) is not int
        or item.quantity != requested["quantity"]
    ):
        raise ResultUnavailable
    options = []
    pairs = zip(line.options, requested.get("options", []), strict=True)
    for index, (opt, selection) in enumerate(pairs, 1):
        quantity = selection.get("quantity", 1)
        if (
            opt.store_id != order.store_id
            or opt.order_item_id != item.id
            or opt.position != index
            or str(opt.option_id) != selection["option_id"]
            or type(quantity) is not int
            or opt.quantity != quantity
        ):
            raise ResultUnavailable
        options.append(
            OptionSnapshot(
                opt.option_group_id,
                opt.option_group_name,
                opt.price_rule,
                opt.option_id,
                opt.name,
                opt.price_delta_amount,
                opt.quantity,
            )
        )
    # Check arithmetic against the original base and option prices, never today's catalog.
    snapshot = ItemSnapshot(
        item.menu_item_id, item.name, item.base_price_amount, item.quantity, tuple(options)
    )
    if (
        snapshot.unit_price != item.unit_price_amount
        or snapshot.line_total != item.line_total_amount
    ):
        raise ResultUnavailable

    return snapshot


def placed_snapshot(ctx: StoreContext, order_id: UUID):
    """Project the accepted version only, never current catalog prices."""
    stored = OrderRepository(ctx).get(order_id)
    if not stored or stored.adjustments or not stored.lines:
        raise ResultUnavailable
    row = stored.order
    if (row.store_id, row.id, row.channel, row.status, row.version) != (
        ctx.store_id,
        order_id,
        "pos",
        "accepted",
        1,
    ):
        raise ResultUnavailable
    items = []
    for pos, line in enumerate(stored.lines, 1):
        selected = dict(
            menu_item_id=str(line.item.menu_item_id),
            quantity=line.item.quantity,
            options=[dict(option_id=str(o.option_id), quantity=o.quantity) for o in line.options],
        )
        items.append(_verify_line(line, row, pos, selected))
    snap = OrderSnapshot(ctx.store_id, tuple(items))
    if snap.total != row.total_amount or snap.total != row.items_total_amount:
        raise ResultUnavailable
    return row.order_no, row.business_date, snap


def verified_acceptance(
    ctx: StoreContext, stored: StoredOrder, receipt: dict, items: list[dict]
) -> dict:
    """Only v1 is available in the immutable POS store. Never substitute a later revision."""
    order = stored.order
    if (
        order.store_id != ctx.store_id
        or order.created_by_type != "user"
        or order.created_by_id != ctx.user.id
        or order.version != 1
        or order.status != "accepted"
        or order.channel != "pos"
        or not stored.lines
        or stored.adjustments
        or order.items_total_amount != order.total_amount
        or Money.total(line.item.line_total_amount for line in stored.lines) != order.total_amount
    ):
        raise ResultUnavailable
    expected = dict(creation_fields(order), id=str(order.id), version=1)
    try:
        # JSON equality also distinguishes true from 1 and rejects missing or extra fields.
        instant = datetime.fromisoformat(receipt["ordered_at"])
        if instant.tzinfo is None or order.ordered_at.tzinfo is None:
            raise ResultUnavailable
        if instant.astimezone(UTC) != order.ordered_at.astimezone(UTC):
            raise ResultUnavailable
        if canonical(dict(receipt, ordered_at=expected["ordered_at"])) != canonical(expected):
            raise ResultUnavailable
        pairs = zip(stored.lines, items, strict=True)
        for position, (line, requested) in enumerate(pairs, 1):
            _verify_line(line, order, position, requested)
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise ResultUnavailable from None
    return _detail(stored)


def accepted_detail(ctx: StoreContext, receipt: dict, items: list[dict]) -> dict:
    try:
        order_id = UUID(receipt["id"])
    except (KeyError, ValueError, TypeError, AttributeError):
        raise ResultUnavailable from None
    stored = OrderRepository(ctx).get(order_id)
    if stored is None:
        raise ResultUnavailable
    return verified_acceptance(ctx, stored, receipt, items)


def _header(order):
    # The current write path rejects all non-default fulfillment and payment details.
    return dict(
        id=order.id,
        order_no=order.order_no,
        status=order.status,
        channel=order.channel,
        fulfillment_type="takeout",
        table_label=None,
        customer_id=None,
        payment_method=None,
        payment_status="unpaid",
        ordered_at=order.ordered_at,
        business_date=order.business_date,
        total=order.total_amount.to_contract(),
    )


def _detail(stored: StoredOrder):
    o = stored.order
    return dict(
        _header(o),
        contact=None,
        store_request=None,
        rider_request=None,
        utensils_needed=False,
        paid_at=None,
        memo=None,
        version=o.version,
        created_by=dict(actor_type=o.created_by_type, actor_id=o.created_by_id),
        items_total=o.items_total_amount.to_contract(),
        adjustments=[
            dict(kind=a.kind, name=a.name, amount=a.amount.to_contract())
            for a in stored.adjustments
        ],
        items=[
            dict(
                id=line.item.id,
                menu_item_id=line.item.menu_item_id,
                name=line.item.name,
                unit_price=line.item.unit_price_amount.to_contract(),
                quantity=line.item.quantity,
                line_total=line.item.line_total_amount.to_contract(),
                selected_options=[
                    dict(
                        option_group_id=x.option_group_id,
                        option_group_name=x.option_group_name,
                        option_id=x.option_id,
                        name=x.name,
                        price_rule=x.price_rule,
                        price_delta=x.price_delta_amount.to_contract(),
                        quantity=x.quantity,
                    )
                    for x in line.options
                ],
            )
            for line in stored.lines
        ],
    )


def _summary(stored: StoredOrder):
    return dict(
        _header(stored.order),
        contact_masked=None,
        has_note=False,
        item_count=sum(line.item.quantity for line in stored.lines),
        item_lines=[
            dict(
                name=line.item.name,
                quantity=line.item.quantity,
                option_names=[
                    x.name if x.quantity == 1 else f"{x.name}×{x.quantity}" for x in line.options
                ],
            )
            for line in stored.lines
        ],
    )


def _totals(rows, cutoff):
    def stat(count, total):
        return dict(order_count=count, total=Money.won(int(total)).to_contract())

    whole = stat(sum(row[1] for row in rows), sum(row[2] for row in rows))
    return dict(
        whole,
        unpaid=whole,
        by_channel=[dict(whole, channel="pos")] if rows else [],
        by_fulfillment=[dict(whole, fulfillment_type="takeout")] if rows else [],
        by_hour=[
            dict(stat(n, amount), hour=int(hour))
            for hour, n, amount, _ in sorted(rows, key=lambda row: (int(row[0]) - cutoff.hour) % 24)
        ],
    )


def _cursor(store, day, filters, key):
    # Detect use with a different query. Always authorize and look up the anchor in the store.
    scope = json.dumps([str(store), str(day), filters, str(key)], sort_keys=True, default=str)
    return f"{key}.{sha256(scope.encode()).hexdigest()}"


@dataclass(frozen=True)
class OrderReader:
    access: StoreAccess
    user: AuthenticatedUser
    store_id: UUID

    def detail(self, key: UUID):
        with self.access.open(self.user, self.store_id, Permission.ORDER_READ) as ctx:
            stored = OrderRepository(ctx).get(key)
            return _detail(stored) if stored else None

    def page(
        self,
        *,
        business_date: date | None = None,
        limit: int = 50,
        cursor: str | None = None,
        **filters,
    ):
        with self.access.open(self.user, self.store_id, Permission.ORDER_READ) as ctx:
            repo = OrderRepository(ctx)
            day = business_date or business_date_of(utc_now(), ctx.business_day_cutoff)
            anchor = None
            if cursor is not None:
                try:
                    anchor = UUID(cursor.partition(".")[0])
                except ValueError as error:
                    raise InvalidOrderCursor from error
                if cursor != _cursor(self.store_id, day, filters, anchor):
                    raise InvalidOrderCursor
            stats = repo.day_stats(day)
            last = max((row[3] for row in stats), default=0)
            supported = dict(status="accepted", payment_status="unpaid", fulfillment_type="takeout")
            matches = all(supported.get(k) == v for k, v in filters.items())
            orders = repo.page(day, last, anchor, limit + 1) if matches else []
            if orders is None or (anchor and not matches):
                raise InvalidOrderCursor
            return dict(
                business_date=day,
                summary=_totals(stats, ctx.business_day_cutoff),
                items=[_summary(row) for row in orders[:limit]],
                next_cursor=_cursor(self.store_id, day, filters, orders[limit - 1].order.id)
                if len(orders) > limit
                else None,
            )
