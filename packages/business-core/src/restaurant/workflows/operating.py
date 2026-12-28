"""Opt-in operating services for a verified store. No HTTP or device I/O here."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID, uuid4

from restaurant.access.public import AuthenticatedUser, Permission, Role, StoreAccess
from restaurant.catalog.public import get_orderable_items
from restaurant.inventory.public import Recipe, Selection, stock
from restaurant.kitchen.public import Ticket, save_ticket
from restaurant.orders.public import (
    Bill,
    Cancel,
    CancelPolicy,
    Confirmation,
    Edit,
    Revision,
    business_date_of,
    committed_order_ids,
    placed_snapshot,
)
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.idempotency import BusinessRejected, KeyReused, ResultUnavailable
from restaurant.workflows import order_changes as changes
from restaurant.workflows import recipe_book, reservations, slip_history, slips
from restaurant.workflows.operation_slips import SlipRepository
from restaurant.workflows.operation_store import StoreTransaction
from restaurant.workflows.stock_events import consume_event
from restaurant.workflows.ticket import Action


@dataclass(frozen=True)
class CatchUp:
    prepared: tuple[UUID, ...]
    blocked: tuple[UUID, ...]
    next_anchor: UUID | None


@dataclass(frozen=True)
class ProductionMap:
    """Trusted store configuration. Missing mappings must never become zero cost."""

    store: UUID
    variants: dict
    pizza: dict
    opening: dict
    preparation_minutes: dict[UUID, int] | None = None


@dataclass(frozen=True)
class CurrentOrder:
    sale: changes.Sale
    ticket: Ticket


@dataclass(frozen=True)
class Operations:
    access: StoreAccess
    user: AuthenticatedUser
    store: UUID
    rules: ProductionMap
    clock: Clock = utc_now
    approve: Callable | None = None
    can_collect: Callable | None = None
    can_issue: Callable | None = None
    policy: CancelPolicy | None = None
    kitchen_users: frozenset[UUID] = frozenset()
    kitchen_edit_verified: Callable | None = None
    paid_exchange_verified: Callable | None = None
    collection_origin: Callable | None = None
    cancellation_basis: Callable | None = None

    @contextmanager
    def _open(self, permission=Permission.ORDER_CREATE, *, read_only=False):
        if self.store != self.rules.store:
            raise PermissionError
        failure = None
        with self.access.open(self.user, self.store, permission) as ctx:
            tx = StoreTransaction(
                ctx,
                self.clock,
                read_only=read_only,
                variants={(self.store, *k): v for k, v in self.rules.variants.items()},
                opening={(self.store, *k): v for k, v in self.rules.opening.items()},
                pizza={(self.store, k): v for k, v in self.rules.pizza.items()},
                outcome="queued",
                cooks={(self.store, self.user.id)}
                if ctx.role == Role.OWNER or self.user.id in self.kitchen_users
                else set(),
                committed={},
            )
            try:
                with tx.savepoint():
                    yield ctx, tx
            except BusinessRejected as exc:
                # Keep only the rejected key binding. A late failure must undo all prior writes.
                if tx.rejected is not None:
                    tx.record(*tx.rejected)
                else:
                    tx.audit("operation", "rejected")
                failure = exc
        if failure is not None:
            raise failure

    def publish(self, recipe: Recipe, key: str):
        with self._open(Permission.MENU_WRITE) as (_, tx):
            return recipe_book.publish(tx, recipe, key)

    def _current(self, tx, order):
        sale = tx.load(self.store, "sale", order)
        ticket = tx.load(self.store, "ticket", order)
        if sale is None and ticket is None:
            return None
        if (
            not isinstance(sale, changes.Sale)
            or not isinstance(ticket, Ticket)
            or (ticket.store, ticket.order) != (self.store, order)
        ):
            raise BusinessRejected("REVISION")
        sale.check_scope(self.store, order)
        return CurrentOrder(sale, ticket)

    def read(self, order):
        with self._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            return self._current(tx, order)

    def balance(self, name, unit):
        with self._open(Permission.MENU_WRITE, read_only=True) as (_, tx):
            return tx.load(self.store, "balance", (name, unit))

    def prepare(self, order: UUID):
        """Idempotent catch-up for committed POS orders, even after a worker crash."""
        with self._open() as (ctx, tx), tx.savepoint():
            if current := self._current(tx, order):
                return current
            number, day, snapshot = placed_snapshot(ctx, order)
            flags = [self.rules.pizza.get(item.menu_item_id) for item in snapshot.items]
            if not all(type(f) is bool for f in flags):
                raise BusinessRejected("UNKNOWN_MENU_TYPE")
            lines = tuple(
                (*changes._variant(tx, self.store, i), i.quantity) for i in snapshot.items
            )
            plan = Selection(self.store, order, lines)
            sale = changes.Sale(
                Revision(order, number, 1, snapshot),
                Bill(self.store, order, day, snapshot.total),
                plan,
            )
            tx.save(self.store, "sale", order, sale)
            save_ticket(tx, Ticket(self.store, order, 1, "waiting", requires_oven=any(flags)))
            recipe_book.freeze(tx, plan, f"pin-{order}")
            event = stock.Event(self.store, order, uuid4(), 1, "accept")
            tx.settings["committed"][self.store, event.event] = event
            consume_event(tx, event, f"accept-{order}")
            return self._current(tx, order)

    def start(self, order, revision, key):
        with self._open() as (_, tx):
            # Always replay the original event, including after other ticket changes.
            scope = (self.store, self.user.id, "sim.order.start", key)
            prior = tx.prior(scope)
            if prior:
                if (prior[0].order, prior[0].revision) != (order, revision):
                    raise KeyReused
                event = prior[0]
            else:
                latest = tx.load(self.store, "stock-head", order)
                if latest is None:
                    raise BusinessRejected("MISSING")
                event = stock.Event(
                    self.store, order, uuid4(), latest.command.sequence + 1, "start", revision
                )
            tx.settings["committed"][self.store, event.event] = event
            return changes.start_cooking(tx, event, key)

    def _kitchen(self, tx, action, key):
        ticket = changes.progress_kitchen(tx, action, key)
        if ticket.notice == "queued":
            tx.signal("order.ready", ticket.order, ticket.revision)
        return ticket

    def kitchen(self, action: Action, key: str):
        if action.name not in ("insert", "extend", "timer", "staff"):
            raise BusinessRejected("INVALID_ACTION")
        with self._open() as (_, tx):
            return self._kitchen(tx, action, key)

    def expire_due(self, limit=20):
        def expire(tx, t):
            return self._kitchen(
                tx,
                Action(self.store, t.order, t.version, "timer", revision=t.revision),
                f"timer-{t.order}-{t.version}",
            )

        return self._due("ticket", limit, expire)

    def _due(self, kind, limit, apply):
        results = []
        with self._open() as (_, tx):
            for item in tx.due(kind, limit):
                try:
                    with tx.savepoint():
                        result = apply(tx, item)
                except (
                    BusinessRejected,
                    KeyReused,
                    ResultUnavailable,
                    ValueError,
                    PermissionError,
                ):
                    tx.defer(kind, item.order if kind == "ticket" else item.ref, item.version)
                else:
                    results.append(result)
        return results

    def book(self, command: reservations.Booking, key):
        with self._open() as (_, tx):
            return reservations.book(tx, command, key)

    def read_order(self, order: UUID):
        """Read one registered POS snapshot with its own collection and booking versions."""
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            row = self._current(tx, order)
            if row is None:
                raise ResultUnavailable
            sale = row.sale.order
            bill = changes.read_collection(ctx, tx, order)
            schedule = tx.load(self.store, "booking", order)
            if schedule is not None and (
                not isinstance(schedule, reservations.Schedule)
                or (schedule.store, schedule.ref) != (self.store, order)
            ):
                raise PermissionError
            return dict(
                order=order,
                version=sale.version,
                cancelled=sale.cancelled,
                total=sale.total.amount,
                ticket=row.ticket.state,
                ticket_version=row.ticket.version,
                outstanding=bill.outstanding,
                collection=bill.status,
                collection_version=bill.version,
                reservation=schedule,
                lines=[
                    dict(
                        item=line.menu_item_id,
                        quantity=line.quantity,
                        unit_price=line.unit_price.amount,
                    )
                    for line in sale.snapshot.items
                ]
                if not sale.cancelled
                else [],
            )

    def reservation_reminders(self):
        """A local POS alarm never claims a worker signal or starts a kitchen ticket."""
        from restaurant.workflows.operation_pressure import current_counts, preparation_estimate

        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            if ctx.role is not Role.OWNER:
                raise PermissionError
            items = []
            counts = None
            menu = self.rules.preparation_minutes
            for order, schedule, sale, ticket in tx.reminder_bookings():
                if (
                    not isinstance(order, UUID)
                    or not isinstance(schedule, reservations.Schedule)
                    or not isinstance(sale, changes.Sale)
                    or not isinstance(ticket, Ticket)
                    or (schedule.store, schedule.ref) != (self.store, order)
                    or (ticket.store, ticket.order) != (self.store, order)
                    or not isinstance(sale.selection, Selection)
                    or (sale.selection.store, sale.selection.order) != (self.store, order)
                ):
                    raise PermissionError
                sale.check_scope(self.store, order)
                if (
                    sale.order.cancelled
                    or ticket.state != "waiting"
                    or type(ticket.revision) is not int
                    or type(ticket.version) is not int
                    or type(sale.order.version) is not int
                    or ticket.version != ticket.revision
                    or ticket.revision != sale.order.version
                    or ticket.revision != sale.selection.revision
                    or schedule.due is None
                    or schedule.due > schedule.at
                ):
                    raise ResultUnavailable
                row = dict(number=sale.order.number, cancelled=False, reservation=schedule)
                if menu is not None:
                    if not items:
                        counts = current_counts(self, ctx, tx)
                    row.update(
                        order_version=sale.order.version,
                        preparation=preparation_estimate(sale.order.snapshot.items, menu, counts),
                    )
                items.append(row)
            return dict(
                store=self.store, observed_at=tx.now, items=items[:50], more=len(items) > 50
            )

    def pending_reservations(self):
        with self._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            items = []
            for order, schedule, due, sale in tx.pending_bookings():
                if (
                    not isinstance(order, UUID)
                    or not isinstance(schedule, reservations.Schedule)
                    or not isinstance(sale, changes.Sale)
                    or (schedule.store, schedule.ref) != (self.store, order)
                ):
                    raise PermissionError
                sale.check_scope(self.store, order)
                if schedule.released or schedule.due != due:
                    raise ResultUnavailable
                items.append(
                    dict(
                        number=sale.order.number,
                        cancelled=sale.order.cancelled,
                        reservation=schedule,
                    )
                )
            return dict(store=self.store, items=items[:50], more=len(items) > 50)

    def reserve_order(self, command: reservations.Booking, key: str):
        with self._open() as (_, tx):
            if command.store != self.store:
                raise PermissionError
            prior = tx.prior((self.store, self.user.id, "sim.booking", key))
            if prior and prior[1] is not None:
                return reservations.book(tx, command, key)
            current = self._current(tx, command.ref)
            if current is None or (current.sale.order.cancelled and not command.cancel):
                raise BusinessRejected("MISSING")
            return reservations.book(tx, command, key)

    def release_due(self, limit=20):
        return self._due(
            "booking", limit, lambda tx, r: reservations.release(tx, r, f"due-{r.ref}-{r.version}")
        )

    def _catalog(self, ctx, tx, command):
        if isinstance(command, Edit):
            if ctx.role == Role.OWNER:
                tx.settings.update(
                    kitchen_edit_verified=self.kitchen_edit_verified,
                    paid_exchange_verified=self.paid_exchange_verified,
                )
            ids = list(dict.fromkeys(a.item for a in command.add))
            tx.settings["catalog"] = {self.store: get_orderable_items(ctx, ids) if ids else {}}

    def quote(self, command: Edit):
        with self._open() as (ctx, tx):
            self._catalog(ctx, tx, command)
            return changes.preview_change(ctx, tx, command)

    def modify(self, command: Edit | Cancel, key, preview=None):
        if self.approve is None or not isinstance(command, (Edit, Cancel)):
            raise PermissionError
        with self._open() as (ctx, tx):
            if ctx.role != Role.OWNER:
                raise PermissionError
            self._catalog(ctx, tx, command)
            tx.settings["owner_pin_verified"] = self.approve
            if isinstance(command, Edit):
                if preview is None:
                    raise PermissionError
                tx.settings["edit_approvals"] = {(self.store, self.user.id, command): preview}
            result = changes.change(
                ctx,
                tx,
                command,
                key=key,
                policy=self.policy,
                today=business_date_of(tx.now, ctx.business_day_cutoff),
            )
            tx.signal("order.revised", command.order, command.version + 1)
            return result

    def review_cancellation(self, command: Cancel):
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            tx.settings["cancellation_basis"] = self.cancellation_basis
            return changes.review_cancellation(ctx, tx, command)

    def collect(self, command: Confirmation, key):
        with self._open() as (ctx, tx):
            if (
                not isinstance(command, Confirmation)
                or command.store != self.store
                or ctx.role != Role.OWNER
                or self.can_collect is None
                or self.can_collect(ctx, command) is not True
            ):
                raise PermissionError
            tx.settings["collection_origin"] = self.collection_origin
            tx.settings["collectors"] = {(self.store, self.user.id)}
            return changes.change(ctx, tx, command, key=key)

    def ledger(self, order):
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            return changes.read_collection(ctx, tx, order)

    def issue(self, request: slips.Issue, key):
        with self._open() as (ctx, tx):
            return slips.issue(ctx, SlipRepository(tx, self.can_issue), request, key=key)

    def slips(self, order):
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            return slips.history(ctx, SlipRepository(tx, self.can_issue), order)

    def slip_history(self, order: UUID) -> tuple[slip_history.SlipEntry, ...]:
        return slip_history.entries(self.slips(order))

    def catch_up(self, day, *, anchor: UUID | None = None, limit=30):
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, _):
            batch = committed_order_ids(ctx, day, anchor, limit)
        prepared, blocked = [], []
        for order in batch:
            try:
                self.prepare(order)
            except (BusinessRejected, ResultUnavailable, KeyReused, ValueError):
                blocked.append(order)
            else:
                prepared.append(order)
        return CatchUp(tuple(prepared), tuple(blocked), batch[-1] if len(batch) == limit else None)

    def business_day(self):
        with self._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            return business_date_of(tx.now, ctx.business_day_cutoff)

    def board(self):
        from restaurant.workflows.subscription import Ticket as Row

        with self._open(Permission.ORDER_READ, read_only=True) as (_, tx):
            current = []
            for order, ticket, sale in tx.board():
                sale.check_scope(self.store, order)
                if (
                    ticket.order != order
                    or ticket.revision != sale.order.version
                    or sale.order.cancelled
                ):
                    raise BusinessRejected("STALE")
                status = ticket.state
                if status == "cooking" and ticket.requires_oven is False:
                    status = "cooking_side"
                if status == "baking" and ticket.notice == "queued":
                    status = "packing"
                current.append(
                    Row(self.store, order, sale.order.number, "pos", ticket.version, status)
                )
            return sorted(current, key=lambda row: (row.number, row.order))
