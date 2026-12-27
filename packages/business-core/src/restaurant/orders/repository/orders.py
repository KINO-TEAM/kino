"""주문 저장소. 매장 문맥과 트랜잭션은 호출자가 소유한다."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from uuid import UUID

from sqlalchemy import BigInteger, cast, extract, func, select, text, tuple_

from restaurant.access.public import Permission, StoreContext, require_permission
from restaurant.orders.domain.business_date import business_date_of
from restaurant.orders.domain.pricing import OrderInputInvalid
from restaurant.orders.domain.snapshots import OrderSnapshot
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.ids import new_id

from .models import Order, OrderAdjustment, OrderItem, OrderItemOption


@dataclass(frozen=True, slots=True)
class StoredLine:
    item: OrderItem
    options: tuple[OrderItemOption, ...]


@dataclass(frozen=True, slots=True)
class StoredOrder:
    order: Order
    lines: tuple[StoredLine, ...]
    adjustments: tuple[OrderAdjustment, ...]


class OrderRepository:
    def __init__(
        self, ctx: StoreContext, *, clock: Clock = utc_now, make_id: Callable[[], UUID] = new_id
    ):
        self._ctx = ctx
        self._session = ctx.session
        self._store = ctx.store_id
        self._clock = clock
        self._make_id = make_id

    def _next_no(self, day: date) -> int:
        # 두 정수 키는 공통 멱등성의 bigint 잠금과 분리된다. 해시 충돌은 대기만 늘린다.
        self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:store), :day)"),
            {"store": str(self._store), "day": day.toordinal()},
        )
        # READ COMMITTED에서 잠금을 얻은 후 별도 문장으로 직전 커밋을 읽는다.
        last = self._session.scalar(
            select(func.max(Order.order_no)).where(
                Order.store_id == self._store, Order.business_date == day
            )
        )
        return (last or 0) + 1

    def save(self, snapshot: OrderSnapshot) -> Order:
        """READ COMMITTED 트랜잭션에서 검증을 마친 뒤 호출한다. 저장 실패 시 이 주문을 되돌린다."""
        require_permission(self._ctx.role, Permission.ORDER_CREATE)
        if snapshot.store_id != self._store:
            raise OrderInputInvalid("items", "주문할 수 없는 메뉴가 있어요.")
        now = self._clock()
        day = business_date_of(now, self._ctx.business_day_cutoff)
        with self._session.begin_nested():
            order = Order(
                id=self._make_id(),
                store_id=self._store,
                order_no=self._next_no(day),
                business_date=day,
                ordered_at=now,
                created_at=now,
                updated_at=now,
                created_by_type="user",
                created_by_id=self._ctx.user.id,
                status="accepted",
                channel="pos",
                items_total_amount=snapshot.items_total,
                total_amount=snapshot.total,
            )
            self._session.add(order)
            self._session.flush()
            self._add_lines(order.id, snapshot)
            self._session.add_all(
                OrderAdjustment(
                    id=self._make_id(),
                    store_id=self._store,
                    order_id=order.id,
                    position=i,
                    kind=adj.kind,
                    name=adj.name,
                    amount=adj.amount,
                )
                for i, adj in enumerate(snapshot.adjustments, 1)
            )
            self._session.flush()
        return order

    def _add_lines(self, order_id: UUID, snapshot: OrderSnapshot) -> None:
        items = [
            OrderItem(
                id=self._make_id(),
                store_id=self._store,
                order_id=order_id,
                line_no=i,
                menu_item_id=line.menu_item_id,
                name=line.name,
                quantity=line.quantity,
                base_price_amount=line.base_price,
                unit_price_amount=line.unit_price,
                line_total_amount=line.line_total,
            )
            for i, line in enumerate(snapshot.items, 1)
        ]
        self._session.add_all(items)
        self._session.flush()
        self._session.add_all(
            OrderItemOption(
                id=self._make_id(),
                store_id=self._store,
                order_item_id=item.id,
                position=i,
                option_group_id=opt.option_group_id,
                option_group_name=opt.option_group_name,
                price_rule=opt.price_rule,
                option_id=opt.option_id,
                name=opt.name,
                price_delta_amount=opt.price_delta,
                quantity=opt.quantity,
            )
            for item, line in zip(items, snapshot.items, strict=True)
            for i, opt in enumerate(line.options, 1)
        )

    def get(self, order_id: UUID) -> StoredOrder | None:
        """당시의 DB 기록만 읽는다. 현재 메뉴 가격이나 마감 시각을 적용하지 않는다."""
        require_permission(self._ctx.role, Permission.ORDER_READ)
        order = self._session.scalar(
            select(Order).where(Order.store_id == self._store, Order.id == order_id)
        )
        if order is None:
            return None
        items = self._session.scalars(
            select(OrderItem)
            .where(OrderItem.store_id == self._store, OrderItem.order_id == order_id)
            .order_by(OrderItem.line_no)
        ).all()
        options = defaultdict(list)
        for option in self._session.scalars(
            select(OrderItemOption)
            .join(OrderItem)
            .where(OrderItemOption.store_id == self._store, OrderItem.order_id == order_id)
            .order_by(OrderItemOption.order_item_id, OrderItemOption.position)
        ):
            options[option.order_item_id].append(option)
        adjustments = self._session.scalars(
            select(OrderAdjustment)
            .where(OrderAdjustment.store_id == self._store, OrderAdjustment.order_id == order_id)
            .order_by(OrderAdjustment.position)
        )
        return StoredOrder(
            order,
            tuple(StoredLine(item, tuple(options[item.id])) for item in items),
            tuple(adjustments),
        )

    def latest_accepted_id(self, day: date) -> UUID | None:
        """The immutable per-day number is serialized under _next_no's transaction lock."""
        require_permission(self._ctx.role, Permission.ORDER_READ)
        return self._session.scalar(
            select(Order.id)
            .where(Order.store_id == self._store, Order.business_date == day)
            .order_by(Order.order_no.desc())
            .limit(1)
        )

    def day_stats(self, day: date):
        """Orders are immutable. Bound the page to the last number in this summary."""
        require_permission(self._ctx.role, Permission.ORDER_READ)
        hour = extract("hour", Order.ordered_at_kst)
        return self._session.execute(
            select(
                hour,
                func.count(),
                func.sum(cast(Order.total_amount, BigInteger)),
                func.max(Order.order_no),
            )
            .where(Order.store_id == self._store, Order.business_date == day)
            .group_by(hour)
        ).all()

    def page(
        self, day: date, last_no: int, anchor: UUID | None, limit: int
    ) -> list[StoredOrder] | None:
        require_permission(self._ctx.role, Permission.ORDER_READ)
        conditions = (
            Order.store_id == self._store,
            Order.business_date == day,
            Order.order_no <= last_no,
        )
        stmt = select(Order).where(*conditions)
        if anchor is not None:
            pos = self._session.execute(
                select(Order.ordered_at, Order.id).where(*conditions, Order.id == anchor)
            ).one_or_none()
            if pos is None:
                return None
            stmt = stmt.where(tuple_(Order.ordered_at, Order.id) < tuple_(*pos))
        parents = self._session.scalars(
            stmt.order_by(Order.ordered_at.desc(), Order.id.desc()).limit(limit)
        ).all()
        if not parents:
            return []
        rows = self._session.execute(
            select(OrderItem, OrderItemOption)
            .outerjoin(OrderItemOption)
            .where(
                OrderItem.store_id == self._store, OrderItem.order_id.in_([p.id for p in parents])
            )
            .order_by(OrderItem.order_id, OrderItem.line_no, OrderItemOption.position)
        )
        lines = defaultdict(list)
        for item, children in groupby(rows, key=lambda row: row[0]):
            lines[item.order_id].append(StoredLine(item, tuple(r[1] for r in children if r[1])))
        return [StoredOrder(parent, tuple(lines[parent.id]), ()) for parent in parents]
