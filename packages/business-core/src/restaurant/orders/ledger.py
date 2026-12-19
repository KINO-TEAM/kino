"""매장 범위에서 저장된 주문 스냅샷만 읽는 장부."""

import json
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from uuid import UUID

from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess
from restaurant.orders.domain.business_date import business_date_of
from restaurant.orders.repository.orders import OrderRepository, StoredOrder
from restaurant.shared.clock import utc_now
from restaurant.shared.money import Money


class InvalidOrderCursor(ValueError):
    pass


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
