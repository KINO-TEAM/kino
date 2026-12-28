"""Serialized synthetic order edits, cancellations and manual collections."""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

from restaurant.access.public import Permission, Role, StoreContext, require_permission
from restaurant.inventory.public import Selection, current_selection, revise_reservation, stock
from restaurant.kitchen.public import Ticket, current_ticket, save_ticket
from restaurant.orders.public import (
    Bill,
    Cancel,
    Cancellation,
    CancelPolicy,
    CancelState,
    Confirmation,
    Edit,
    EditPreview,
    KitchenEvidence,
    Revision,
    cancel_order,
    cancellation_price,
    collection_ledger,
    confirm_collection,
    edit_order,
    locked_collection_ledger,
    prepare_edit,
)
from restaurant.shared.idempotency import (
    BusinessRejected,
    KeyReused,
    ResultUnavailable,
    validate_key,
)
from restaurant.workflows.pizza_batch import Plan
from restaurant.workflows.public import OrderService
from restaurant.workflows.rehearsal import execute
from restaurant.workflows.ticket import Action, advance


@dataclass(frozen=True)
class Sale:
    order: Revision
    bill: Bill
    selection: Selection

    def check_scope(self, store, order):
        if (self.order.snapshot.store_id, self.order.order) != (store, order) or (
            self.bill.store,
            self.bill.order,
        ) != (store, order):
            raise PermissionError


@dataclass(frozen=True)
class OwnerPinTarget:
    """The trusted adapter matches a verified decision to this exact change."""

    actor: UUID
    command: Edit | Cancel
    before: Revision
    ticket: Ticket
    preview: EditPreview | None


@dataclass(frozen=True)
class ChangeAudit:
    target: OwnerPinTarget
    at: datetime
    after: Revision
    cancellation: Cancellation | None


def _variant(tx, store, line):
    options = tuple(sorted((o.option_id, o.quantity) for o in line.options))
    ref = (store, line.menu_item_id, options)
    variant = tx.settings.get("variants", {}).get(ref)
    if variant is None:
        raise BusinessRejected("MISSING_RECIPE")
    return variant


def _pinned(tx, sale):
    order = sale.order
    store = order.snapshot.store_id
    plan = current_selection(tx, store, order.order, order.version)
    if plan != sale.selection or len(plan.lines) != len(order.snapshot.items):
        raise BusinessRejected("REVISION")
    for item, (_, _, original) in zip(order.snapshot.items, plan.lines, strict=True):
        if item.quantity != original:
            raise BusinessRejected("REVISION")
    return plan.lines


def _reserve(tx, sale, after, keep, ticket):
    before = sale.order
    store, order = before.snapshot.store_id, before.order
    # Keep the original recipe version even if the catalog now selects a new one.
    lines = [(name, v, n) for (name, v, _), n in zip(_pinned(tx, sale), keep, strict=True) if n]
    for item in after.snapshot.items[len(lines) :]:
        lines.append((*_variant(tx, store, item), item.quantity))
    return revise_reservation(
        tx,
        Selection(store, order, tuple(lines), after.version),
        kitchen_ticket=ticket if ticket.state in ("cooking", "baking") else None,
    ).selection


def _revise_ticket(tx, after):
    store = after.snapshot.store_id
    current = current_ticket(tx, store, after.order)
    pizza = tx.settings.get("pizza", {})
    flags = [pizza.get((store, line.menu_item_id)) for line in after.snapshot.items]
    if not all(type(v) is bool for v in flags):
        raise BusinessRejected("UNKNOWN_MENU_TYPE")
    revised = replace(
        current,
        version=current.version + 1,
        revision=after.version,
        requires_oven=any(flags),
        state="waiting" if current.state == "waiting" else "cooking",
        due=None,
    )
    save_ticket(tx, revised)


def _partial(order, event):
    lines = tuple(
        replace(item, quantity=n)
        for item, n in zip(order.snapshot.items, event.after.remaining, strict=True)
        if n
    )
    if not lines:
        raise BusinessRejected("FULL_CANCEL_HOLD")
    snapshot = replace(order.snapshot, items=lines)
    if order.snapshot.total.amount + event.delta != snapshot.total.amount:
        raise BusinessRejected("AMOUNT_MISMATCH")
    return replace(order, version=event.after.version, snapshot=snapshot)


def _cancel_sale(tx, sale, event, ticket):
    cmd = event.request
    if sale.bill.total.amount + event.delta != 0:
        raise BusinessRejected("AMOUNT_MISMATCH")
    action = Action(cmd.store, cmd.order, ticket.version, "cancel", revision=ticket.revision)
    cancelled = _advance(tx, ticket, action)
    stock.cancel_order(tx, ticket, cancelled, waste=cmd.waste)
    return replace(sale.order, version=event.after.version, cancelled=True)


def _manufactured(tx, sale, ticket):
    """Financial edits preserve the recipe and completed ticket of the actual cook."""
    if ticket.state != "done" or ticket.revision >= sale.order.version:
        raise BusinessRejected("KITCHEN")
    store, order = ticket.store, ticket.order
    made = tx.load(store, "sale-history", (order, ticket.revision))
    audit = tx.load(store, "order-change", (order, sale.order.version - 1))
    if not isinstance(made, Sale) or not isinstance(audit, ChangeAudit):
        raise BusinessRejected("KITCHEN")
    made.check_scope(store, order)
    approved = audit.target.ticket
    if (
        made.order.version != ticket.revision
        or made.selection != sale.selection
        or audit.after != sale.order
        or not isinstance(audit.target.command, Edit)
        or approved.state != "done"
        or (approved.store, approved.order, approved.revision, approved.actual)
        != (store, order, ticket.revision, ticket.actual)
        or approved.version > ticket.version
    ):
        raise BusinessRejected("KITCHEN")
    return made


@dataclass
class _LockedOrder:
    """Adapt the three existing order services to a single rehearsal transaction."""

    session: object
    command: Edit | Cancel | Confirmation | None
    failure: BusinessRejected | None = None
    approval: OwnerPinTarget | None = None

    @contextmanager
    def transaction(self, scope=None):
        session = self.session
        operation = "sim.order.read" if self.command is None else "sim.order.change"
        with session.transaction(session.store, session.actor, operation) as tx:
            self.tx = tx
            yield self
        if self.failure:
            raise self.failure

    def prior(self, scope):
        return self.tx.prior(scope)

    def catalog(self, store):
        return self.tx.settings.get("catalog", {}).get(store, {})

    def completed(self, command, prior):
        if prior is not None and prior[1] is not None:
            # Check the immutable audit, not the phase of a later revision.
            original, result = prior
            if type(original) is not type(command) or original.store != self.session.store:
                raise BusinessRejected("INVALID_RECEIPT")
            ref = (original.order, original.version)
            audit = self.tx.load(original.store, "order-change", ref)
            if (
                not isinstance(audit, ChangeAudit)
                or audit.target.actor != self.session.actor
                or audit.target.command != original
                or result != (audit.cancellation if isinstance(original, Cancel) else audit.after)
            ):
                raise BusinessRejected("INVALID_RECEIPT")
            ticket = audit.target.ticket
        else:
            ticket = current_ticket(self.tx, command.store, command.order)
        return ticket is not None and (ticket.state == "done" or ticket.actual is not None)

    def _approve(self, actor, command, *, preview=None):
        store, order = command.store, command.order
        ticket = current_ticket(self.tx, store, order)
        if ticket is None:
            raise BusinessRejected("KITCHEN")
        before = self._sale(store, order).order
        if before.version != command.version:
            raise BusinessRejected("VERSION_CONFLICT")
        target = OwnerPinTarget(actor, command, before, ticket, preview)
        settings = self.tx.settings
        if "owner_pin_verified" in settings:
            verify = settings["owner_pin_verified"]
            if not callable(verify) or verify(target) is not True:
                return False
        elif ticket.state != "waiting":
            return False
        elif isinstance(command, Cancel):
            # The older simulation grants only cover waiting partial cancellations.
            if (store, actor, command) not in settings.get("cancel_approvals", ()):
                return False
            if command.counts == tuple(item.quantity for item in before.snapshot.items):
                raise BusinessRejected("FULL_CANCEL_HOLD")
        if isinstance(command, Edit):
            if ticket.state in ("cooking", "baking"):
                verify = settings.get("kitchen_edit_verified")
                if not callable(verify) or verify(target) is not True:
                    return False
            bill = self.bill(store, order)
            if bill.history:
                verify = settings.get("paid_exchange_verified")
                if (
                    not callable(settings.get("owner_pin_verified"))
                    or not callable(verify)
                    or verify(target, bill) is not True
                ):
                    return False
        self.approval = target
        return True

    def can_review_kitchen_edit(self, command):
        ticket = current_ticket(self.tx, command.store, command.order)
        return (
            ticket.notice == "idle"
            and ticket.attempts == 0
            and (
                ticket.state == "cooking"
                or (
                    type(ticket.due) is int
                    and (self.tx.now - self.tx.settings["origin"]).total_seconds() < ticket.due
                )
            )
            and callable(self.tx.settings.get("kitchen_edit_verified"))
        )

    def can_review_exchange(self, command):
        return bool(command.add) and callable(self.tx.settings.get("paid_exchange_verified"))

    def exchange_at(self, bill, version, history_count):
        revision = version - history_count
        if revision < 1:
            return False
        key = (bill.order, revision)
        sale = self.tx.load(bill.store, "sale-history", key)
        audit = self.tx.load(bill.store, "order-change", key)
        return (
            isinstance(sale, Sale)
            and isinstance(audit, ChangeAudit)
            and isinstance(audit.target, OwnerPinTarget)
            and isinstance(audit.target.command, Edit)
            and isinstance(audit.target.preview, EditPreview)
            and isinstance(audit.target.ticket, Ticket)
            and isinstance(audit.after, Revision)
            and isinstance(sale.bill, Bill)
            and isinstance(sale.order, Revision)
            and audit.cancellation is None
            and audit.target.before == audit.target.preview.before == sale.order
            and audit.target.preview.after == audit.after.snapshot
            and (
                audit.target.command.store,
                audit.target.command.order,
                audit.target.command.version,
            )
            == (bill.store, bill.order, revision)
            and (audit.target.ticket.store, audit.target.ticket.order, audit.target.ticket.revision)
            == (bill.store, bill.order, revision)
            and audit.target.ticket.state in ("waiting", "cooking", "baking")
            and bool(audit.target.command.add)
            and not sale.bill.prepaid
            and sale.bill.order_day == bill.order_day
            and sum(row.amount.amount for row in sale.bill.entries) == bill.total.amount
            and (sale.order.snapshot.store_id, sale.order.order, sale.order.version)
            == (bill.store, bill.order, revision)
            and (sale.bill.store, sale.bill.order, sale.bill.version)
            == (bill.store, bill.order, version)
            and sale.bill.history == bill.history[:history_count]
            and audit.target.command.confirmed == bill.total.amount
            and audit.after.version == revision + 1
            and audit.after.order == bill.order
            and audit.after.snapshot.store_id == bill.store
            and sale.order.total == sale.bill.total == audit.after.total == bill.total
        )

    def approved_edit(self, actor, command, preview):
        approvals = self.tx.settings.get("edit_approvals", {})
        return approvals.get((command.store, actor, command)) == preview and self._approve(
            actor, command, preview=preview
        )

    def kitchen(self, store, order):
        ticket = current_ticket(self.tx, store, order)
        sale = self._sale(store, order)
        if (
            ticket is None
            or type(ticket.version) is not int
            or type(ticket.revision) is not int
            or ticket.revision != sale.selection.revision
            or ticket.version < ticket.revision
            or (ticket.state == "waiting" and ticket.version != ticket.revision)
        ):
            raise BusinessRejected("KITCHEN")
        if ticket.revision != sale.order.version:
            sale = _manufactured(self.tx, sale, ticket)
        _pinned(self.tx, sale)
        stock.check_ticket(self.tx, ticket)
        return KitchenEvidence(ticket.state, ticket.actual)

    def _sale(self, store, order, *, version=None):
        sale = (
            self.tx.load(store, "sale", order)
            if version is None
            else self.tx.load(store, "sale-history", (order, version))
        )
        if (
            not isinstance(sale, Sale)
            or not isinstance(sale.bill, Bill)
            or not isinstance(sale.order, Revision)
        ):
            raise BusinessRejected("UNKNOWN_LEDGER")
        sale.check_scope(store, order)
        if (
            type(sale.order.version) is not int
            or sale.order.version < 1
            or (version is not None and sale.order.version != version)
            or type(sale.bill.version) is not int
            or type(sale.order.cancelled) is not bool
            or sale.bill.total != sale.order.total
            or sale.order.paid is not False
            or sale.bill.version != sale.order.version + len(sale.bill.history)
        ):
            raise BusinessRejected("STALE_LEDGER")
        return sale

    def bill(self, store, order):
        return self._sale(store, order).bill

    def load_for_update(self, store, order):
        sale = self._sale(store, order)
        if sale.order.cancelled:
            raise BusinessRejected("CANCELLED")
        return sale.bill

    def load(self, store, order):
        sale = self._sale(store, order)
        if self.command is None:
            return sale.bill
        current = sale.order
        if current.cancelled:
            raise BusinessRejected("CANCELLED")
        if isinstance(self.command, Cancel):
            return CancelState(
                order,
                current.version,
                sale.bill.order_day,
                current.snapshot,
                tuple(line.quantity for line in current.snapshot.items),
            )
        return current

    def now(self):
        return self.tx.now

    def confirmation_roles(self, store):
        return {Role.OWNER}

    def authorized(self, ctx, command=None):
        actor = ctx.store_id, ctx.user.id
        if command is None:
            return actor in self.tx.settings.get("collectors", ())
        if ctx.role != Role.OWNER:
            ticket = current_ticket(self.tx, command.store, command.order)
            if ticket is not None and (ticket.state == "done" or ticket.actual is not None):
                return False
        return self._approve(ctx.user.id, command)

    def _revise(self, sale, command, result):
        store, order = command.store, command.order
        ref = (order, sale.order.version)
        target = self.approval
        if (
            target is None
            or target.command != command
            or target.before != sale.order
            or target.ticket != current_ticket(self.tx, store, order)
        ):
            raise BusinessRejected("APPROVAL")
        if (
            self.tx.load(store, "sale-history", ref) is not None
            or self.tx.load(store, "order-change", ref) is not None
        ):
            raise BusinessRejected("VERSION_CONFLICT")
        self.tx.save(store, "sale-history", ref, sale)
        selection = sale.selection
        if isinstance(command, Cancel) and not any(result.after.remaining):
            after = _cancel_sale(self.tx, sale, result, target.ticket)
        elif target.ticket.state == "done":
            after = result
        else:
            if isinstance(command, Cancel):
                after, keep = _partial(sale.order, result), result.after.remaining
            else:
                after, keep = result, command.keep
            selection = _reserve(self.tx, sale, after, keep, target.ticket)
            _revise_ticket(self.tx, after)
        cancellation = result if isinstance(command, Cancel) else None
        audit = ChangeAudit(target, self.tx.now, after, cancellation)
        self.tx.save(store, "order-change", ref, audit)
        return Sale(
            after, replace(sale.bill, total=after.total, version=sale.bill.version + 1), selection
        )

    def _origin(self, sale, command):
        # Store opaque references alongside the immutable collection audit only.
        lookup = self.tx.settings.get("collection_origin")
        if lookup is None:
            return
        refs = lookup(command)
        if (
            type(refs) is not tuple
            or len(refs) != 3
            or type(refs[0]) is not UUID
            or type(refs[1]) is not UUID
            or (
                refs[2] is not None
                and (type(refs[2]) is not UUID or command.method != "external_card")
            )
        ):
            raise BusinessRejected("ORIGIN")
        key = (command.order, command.version)
        if self.tx.load(command.store, "collection-origin", key) is not None:
            raise BusinessRejected("ORIGIN")
        self.tx.save(
            command.store,
            "collection-origin",
            key,
            (command.store, command.order, sale.order.version, *refs),
        )

    def record(self, scope, command, result, *, expected=None):
        if result is None:
            self.tx.record(scope, command, None, "rejected")
            return
        try:
            with self.tx.savepoint():
                sale = self._sale(command.store, command.order)
                if isinstance(command, Confirmation):
                    if sale.bill.version != expected:
                        raise BusinessRejected("VERSION_CONFLICT")
                    self._origin(sale, command)
                    updated = replace(sale, bill=result)
                else:
                    updated = self._revise(sale, command, result)
                self.tx.save(command.store, "sale", command.order, updated)
        except BusinessRejected as exc:
            # Preserve a failed key binding only after rolling back every business write.
            self.failure = exc
            self.tx.record(scope, command, None, exc.code)
        else:
            self.tx.record(scope, command, result, "accepted")


def _check_session(ctx, session):
    if (session.store, session.actor) != (ctx.store_id, ctx.user.id):
        raise PermissionError


def _locked(ctx, session, command=None):
    _check_session(ctx, session)
    if command is not None and command.store != session.store:
        raise PermissionError
    return _LockedOrder(session, command)


@dataclass(frozen=True)
class PriceRecovery:
    confirmed: tuple[UUID, ...]
    unconfirmed: tuple[UUID, ...]


def recover_prices(ctx: StoreContext, session, plan: Plan, *, key: str) -> PriceRecovery:
    """Read the original batch receipt only. A later catalog price cannot prove success."""
    require_permission(ctx.role, Permission.MENU_WRITE)
    _check_session(ctx, session)
    if plan.store != ctx.store_id:
        raise PermissionError
    validate_key(key)
    scope = (session.store, session.actor, "sim.price.apply", key)
    with session.transaction(session.store, session.actor, "sim.price.read") as tx:
        receipt = tx.prior(scope)
        if receipt is None:
            raise ResultUnavailable
        original, result = receipt
        if original != plan:
            raise KeyReused
        expected = {row.ref: row for row in plan.after}
        if not expected or len(expected) != len(plan.after):
            raise ResultUnavailable
        if result is None:
            return PriceRecovery((), tuple(expected))
        if (
            result.store != ctx.store_id
            or result.before != plan.before
            or result.increase != plan.increase
            or any(row.store != ctx.store_id or row.ref not in expected for row in result.after)
        ):
            raise ResultUnavailable
        counts = Counter(row.ref for row in result.after)
        matched = {
            row.ref
            for row in result.after
            if counts[row.ref] == 1 and type(row.version) is int and row == expected[row.ref]
        }
        return PriceRecovery(
            tuple(ref for ref in expected if ref in matched),
            tuple(ref for ref in expected if ref not in matched),
        )


def _check_accepted_items(data, original: Revision) -> None:
    try:
        for item, line in zip(data["items"], original.snapshot.items, strict=True):
            if (
                UUID(item["menu_item_id"]) != line.menu_item_id
                or type(item["quantity"]) is not int
                or item["quantity"] != line.quantity
            ):
                raise ResultUnavailable
            for selected, option in zip(item.get("options", []), line.options, strict=True):
                count = selected.get("quantity", 1)
                if (
                    UUID(selected["option_id"]) != option.option_id
                    or type(count) is not int
                    or count != option.quantity
                ):
                    raise ResultUnavailable
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ResultUnavailable from exc


def recover_order(
    service: OrderService, session, data: dict, *, key, hasher, reader, now
) -> Revision:
    """Acceptance supplies only the order UUID. Sale v1 owns original prices and options."""
    repository = _locked(service, session)
    order = service.recover_accepted(data, key=key, hasher=hasher, reader=reader, now=now)
    with repository.transaction() as tx:
        try:
            current = tx._sale(service.store_id, order).order
            original = current
            if current.version != 1:
                original = tx._sale(service.store_id, order, version=1).order
            if original.number != current.number:
                raise ResultUnavailable
            _check_accepted_items(data, original)
            return original
        except (BusinessRejected, PermissionError) as exc:
            raise ResultUnavailable from exc


def read_collection(ctx: StoreContext, session, order):
    return collection_ledger(ctx, _locked(ctx, session), order)


def preview_change(ctx: StoreContext, session, command: Edit) -> EditPreview:
    return prepare_edit(ctx, _locked(ctx, session, command), command)


def change(
    ctx: StoreContext,
    session,
    command: Edit | Cancel | Confirmation,
    *,
    key: str,
    policy: CancelPolicy | None = None,
    today: date | None = None,
):
    repository = _locked(ctx, session, command)
    if isinstance(command, Edit):
        return edit_order(ctx, repository, command, key=key)
    if isinstance(command, Cancel):
        if type(today) is not date:
            raise BusinessRejected("HOLD")
        return cancel_order(ctx, repository, command, key=key, policy=policy, today=today)
    if isinstance(command, Confirmation):
        return confirm_collection(ctx, repository, command, key=key)
    raise BusinessRejected("INVALID_COMMAND")


def _can_cook(tx, store, actor):
    return (store, actor) in tx.settings.get("cooks", ())


def _linked_ticket(tx, cmd, *, accepting=False):
    store, order = cmd.store, cmd.order
    sale = tx.load(store, "sale", order)
    if (
        not isinstance(sale, Sale)
        or sale.order.cancelled is not False
        or type(sale.order.version) is not int
    ):
        raise BusinessRejected("REVISION")
    sale.check_scope(store, order)
    ticket = current_ticket(tx, store, order)
    if sale.order.version != cmd.revision:
        if (
            not isinstance(cmd, Action)
            or cmd.name not in ("retry", "confirmed", "unavailable")
            or ticket is None
            or ticket.revision != cmd.revision
        ):
            raise BusinessRejected("REVISION")
        sale = _manufactured(tx, sale, ticket)
    _pinned(tx, sale)
    if ticket is None or (not accepting and ticket.revision != cmd.revision):
        raise BusinessRejected("KITCHEN")
    if ticket.state == "waiting" and ticket.version != cmd.revision:
        raise BusinessRejected("REVISION")
    return ticket


def link_reservation(tx, event: stock.Event):
    ticket = _linked_ticket(tx, event, accepting=True)
    if ticket.state != "waiting" or ticket.actual is not None or ticket.revision is not None:
        raise BusinessRejected("KITCHEN")
    save_ticket(tx, replace(ticket, revision=event.revision))


def _advance(tx, current, action):
    now = int((tx.now - tx.settings["origin"]).total_seconds())
    result = advance(current, action, now=now, outcome=tx.settings.get("outcome"))
    save_ticket(tx, result)
    return result


def _confirmed_kitchen_event(session, event, key, kind):
    def transition(tx, cmd):
        if cmd.kind != kind:
            raise BusinessRejected("INVALID_ACTION")
        current = _linked_ticket(tx, cmd)
        replay = stock.previous(tx, cmd)
        if replay is not None:
            return replay
        action = Action(cmd.store, cmd.order, current.version, kind, revision=cmd.revision)
        scope = (cmd.store, session.actor, "sim.ticket", f"stock-{cmd.event}")
        if tx.prior(scope) is not None:
            raise KeyReused
        ticket = _advance(tx, current, action)
        movement = stock.progress(tx, current, ticket, event=cmd)
        tx.record(scope, action, ticket, "accepted")
        return movement

    return execute(session, f"sim.order.{kind}", event, key, transition, authorize=_can_cook)


def start_cooking(session, event: stock.Event, key: str) -> stock.Movement:
    """Advance the waiting ticket and retain the reservation."""
    return _confirmed_kitchen_event(session, event, key, "start")


def cancel_reservation(session, event: stock.Event, key: str) -> stock.Movement:
    """Reflect an already confirmed cancellation, without approving it or changing the sale."""
    return _confirmed_kitchen_event(session, event, key, "cancel")


def progress_kitchen(session, action: Action, key: str) -> Ticket:
    """Persist one kitchen action and its stock effect under the same rehearsal lock."""
    action.validate()
    if action.revision is None:
        raise BusinessRejected("REVISION")

    def progress(tx, cmd):
        if cmd.name in ("accept", "start", "cancel"):
            raise BusinessRejected("INVALID_ACTION")
        current = _linked_ticket(tx, cmd)
        result = _advance(tx, current, cmd)
        stock.progress(tx, current, result)
        return result

    return execute(session, "sim.ticket", action, key, progress, authorize=_can_cook)


@dataclass(frozen=True)
class CancellationReview:
    version: int
    collection_version: int
    sales_loss: int
    remaining_total: int
    refund_due: int | None
    review: str
    waste_loss: int | None


def _review_lines(tx, sale, counts):
    """Undo compacted line positions until the last approved non-cancellation edit."""
    order = sale.order
    if type(counts) is not tuple or len(counts) != len(order.snapshot.items):
        raise BusinessRejected("QUANTITY")
    available = tuple(item.quantity for item in order.snapshot.items)
    while order.version > 1:
        store = order.snapshot.store_id
        previous = order.version - 1
        audit = tx.tx.load(store, "order-change", (order.order, previous))
        if (
            not isinstance(audit, ChangeAudit)
            or audit.after != order
            or not isinstance(audit.target, OwnerPinTarget)
        ):
            raise BusinessRejected("DISCOUNT_REVIEW")
        event = audit.cancellation
        if event is None and isinstance(audit.target.command, Edit):
            break
        prior = tx._sale(store, order.order, version=previous)
        before = prior.order
        if (
            not isinstance(event, Cancellation)
            or not isinstance(event.request, Cancel)
            or event.request != audit.target.command
            or (event.request.store, event.request.order, event.request.version)
            != (store, order.order, previous)
            or audit.target.before != before
            or not isinstance(event.after, CancelState)
            or event.after.snapshot != before.snapshot
            or len(event.after.remaining) != len(before.snapshot.items)
            or len(event.request.counts) != len(before.snapshot.items)
            or any(
                type(n) is not int or n < 0 or type(c) is not int or c < 0 or n + c != item.quantity
                for n, c, item in zip(
                    event.after.remaining, event.request.counts, before.snapshot.items, strict=True
                )
            )
            or sum(n > 0 for n in event.after.remaining) != len(counts)
            or _partial(before, event) != order
        ):
            raise BusinessRejected("DISCOUNT_REVIEW")
        # The current write path does not allow splitting adjusted orders.
        # Do not infer an allocation from imported or unverified discount history.
        if before.snapshot.adjustments:
            raise BusinessRejected("DISCOUNT_REVIEW")

        def expand(values, remaining=event.after.remaining):
            it = iter(values)
            return tuple(next(it) if n else 0 for n in remaining)

        available, counts = expand(available), expand(counts)
        sale, order = prior, before
    return sale, available, counts


def review_cancellation(ctx, session, cmd: Cancel) -> CancellationReview:
    """Read-only, non-binding evidence. Never refund, correct a receipt or release stock."""
    if ctx.role != Role.OWNER or type(cmd) is not Cancel or cmd.store != ctx.store_id:
        raise PermissionError
    repository = _locked(ctx, session)
    with repository.transaction() as tx:
        sale = tx._sale(cmd.store, cmd.order)
        if (
            sale.order.cancelled
            or type(cmd.version) is not int
            or sale.order.version != cmd.version
        ):
            raise BusinessRejected("VERSION_CONFLICT")
        evidence = tx.kitchen(cmd.store, cmd.order)
        ledger = locked_collection_ledger(ctx, tx, cmd.order)
        basis = tx.tx.settings.get("cancellation_basis")
        original, quantities, counts = _review_lines(tx, sale, cmd.counts)
        source = basis(original) if callable(basis) else None
        if source is None:
            targets, costs = None, None
        elif type(source) is tuple and len(source) == 2:
            targets, costs = source
        else:
            raise BusinessRejected("DISCOUNT_REVIEW")
        snapshot = original.order.snapshot
        loss = cancellation_price(snapshot, quantities, counts, targets)
        waste_loss = None
        if (
            cmd.waste is True
            and evidence.state != "waiting"
            and type(costs) is tuple
            and len(costs) == len(quantities)
        ):
            affected = [(cost, n) for cost, n in zip(costs, counts, strict=True) if n]
            if all(type(cost) is int and cost >= 0 for cost, _ in affected):
                waste_loss = sum(cost * n for cost, n in affected)
        due = None if ledger.prepaid else max(0, loss - ledger.outstanding)
        methods = {entry.method for entry in sale.bill.entries}
        if ledger.prepaid:
            review = "app_status"
        elif not due:
            review = "reduce_balance"
        elif methods == {"cash"}:
            review = "cash_return"
        elif methods == {"external_card"}:
            review = "card_void"
        else:
            review = "check_methods"
        return CancellationReview(
            cmd.version,
            ledger.version,
            loss,
            sale.order.total.amount - loss,
            due,
            review,
            waste_loss,
        )
