"""Receipt snapshot and print request share the business transaction."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from restaurant.access.public import Permission
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows import slips
from restaurant.workflows.order_changes import read_collection
from restaurant.workflows.slips import SlipSource


class SlipRepository:
    def __init__(self, tx, permission, confirm=None):
        self.confirm = confirm
        self.tx = tx
        self.permission = permission

    @contextmanager
    def transaction(self):
        yield self

    def allowed(self, ctx):
        self.tx.check(ctx.store_id, ctx.user.id)
        self.ctx = ctx
        return self.permission is not None and self.permission(ctx) is True

    def prior(self, scope):
        return self.tx.prior(scope)

    def list_for(self, store, order):
        return self.tx.load(store, "slips", order) or ()

    def source(self, store, order):
        sale = self.tx.load(store, "sale", order)
        if sale is None:
            return None
        sale.check_scope(store, order)
        if sale.order.cancelled:
            raise BusinessRejected("CANCELLED")
        revision = sale.order
        return SlipSource(
            store,
            order,
            revision.number,
            revision.version,
            sum(line.quantity for line in revision.snapshot.items),
            revision.total,
        )

    def evidence(self, scope, request):
        # A committed print intent is not evidence of physical output.
        return None

    def record(self, scope, request, result):
        if result is not None:
            old = self.list_for(request.store, request.order)
            if request.original is not None and request.correction_version is None:
                current = [
                    s
                    for s in old
                    if s.id == request.original
                    or (s.original == request.original and s.correction_version is None)
                ]
                try:
                    self.check_reprint(current[-1])
                except BusinessRejected:
                    self.tx.record(scope, request, None, "rejected")
                    raise
                original = next(s for s in old if s.id == request.original)
                page = _read_page(self.tx, original)
                page = replace(page, label="재출력")
            else:
                page = self._page(result)
            self.tx.save(
                request.store,
                "slip-page",
                result.id,
                (
                    request.store,
                    request.order,
                    result.id,
                    result.content,
                    page.label,
                    page.items,
                    page.adjustments,
                    page.collection,
                    page.reservation,
                ),
            )
            self.tx.save(request.store, "slips", request.order, (*old, result))
            self.tx.save(request.store, "slip", result.id, result)
            self.tx.signal("receipt.print", result.id, result.content.version)
        self.tx.record(scope, request, result, "rejected" if result is None else "requested")

    def audit(self, event):
        self.tx.check(event.store, event.actor)
        if event.slip is not None:
            self.tx.save(event.store, "slip-audit", event.slip, event)

    def check_reprint(self, latest):
        store = self.tx.store
        device = self.tx.load(store, "bridge-copy", latest.id)
        result = self.tx.load(store, "bridge-result", latest.id)
        status = latest.status
        if result is not None and type(device) is not UUID:
            raise BusinessRejected("PRINT_PENDING")
        if device is not None:
            if result is None:
                raise BusinessRejected("PRINT_PENDING")
            if type(result) is not tuple or len(result) != 2:
                raise BusinessRejected("PRINT_PENDING")
            attempt, status = result
            if type(attempt) is not UUID or status not in ("unknown", "printed", "failed"):
                raise BusinessRejected("PRINT_PENDING")
            if status == "unknown" and self.tx.load(store, "bridge-attempt", attempt) == (
                latest.id,
                "reserved",
            ):
                raise BusinessRejected("PRINT_PENDING")
        if self.confirm is None or self.confirm(latest, status) is not True:
            raise BusinessRejected("CHECK_PRINT")

    def _page(self, slip):
        store, order = slip.store, slip.order
        sale = self.tx.load(store, "sale", order)
        snapshot = sale.order.snapshot
        kind = slip.content.kind
        customer = kind == "customer"
        collection = None if kind == "kitchen" else read_collection(self.ctx, self.tx, order).status
        rows = tuple(
            (
                line.name,
                line.quantity,
                tuple((o.name, o.quantity) for o in line.options),
                line.line_total.amount if customer else None,
            )
            for line in snapshot.items
        )
        adjustments = (
            tuple((a.kind, a.name, a.amount.amount) for a in snapshot.adjustments)
            if customer
            else ()
        )
        booking = self.tx.load(store, "booking", order)
        if booking is not None and (booking.store, booking.ref) != (store, order):
            raise PermissionError
        reservation = booking.at if booking is not None and booking.due is not None else None
        return Page(
            "원본" if slip.original is None else "정정",
            slip.content,
            rows,
            adjustments,
            collection,
            reservation,
        )


@dataclass(frozen=True)
class Page:
    label: str
    content: slips.Content
    items: tuple
    adjustments: tuple
    collection: str | None
    reservation: datetime | None
    cooking_note: str | None = None
    delivery_note: str | None = None
    address: str | None = None
    phone: str | None = None
    collect_amount: int | None = None

    @property
    def amount(self):
        return self.content.amount


def _read_page(tx, slip):
    row = tx.load(tx.store, "slip-page", slip.id)
    if (
        type(row) is not tuple
        or len(row) != 9
        or row[:4] != (tx.store, slip.order, slip.id, slip.content)
    ):
        raise BusinessRejected("PAGE_UNAVAILABLE")
    _, _, _, content, label, items, adjustments, collection, reservation = row
    if (
        content.kind != "customer" and (adjustments or any(line[-1] is not None for line in items))
    ) or (content.kind == "kitchen" and collection is not None):
        raise BusinessRejected("PAGE_UNAVAILABLE")
    return Page(label, content, items, adjustments, collection, reservation)


@dataclass(frozen=True)
class CopyDesk:
    ops: object
    confirm: Callable | None = None
    approved_fields: Callable | None = None

    def issue(self, request, key):
        with self.ops._open() as (ctx, tx):

            def check(latest, status):
                return self.confirm is not None and self.confirm(ctx, latest, status, key) is True

            return slips.issue(ctx, SlipRepository(tx, self.ops.can_issue, check), request, key=key)

    def page(self, order, copy):
        with self.ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            repo = SlipRepository(tx, self.ops.can_issue)
            if not repo.allowed(ctx):
                raise PermissionError
            slip = tx.load(tx.store, "slip", copy)
            if type(slip) is not slips.Slip or (slip.store, slip.order, slip.id) != (
                tx.store,
                order,
                copy,
            ):
                raise PermissionError
            page = _read_page(tx, slip)
            if self.approved_fields is None:
                return page
            # A trusted host supplies only approved fields for this exact copy in memory.
            fields = self.approved_fields(ctx, slip)
            if type(fields) is not dict or fields.get("scope") != (
                tx.store,
                order,
                copy,
                slip.content.version,
            ):
                raise PermissionError

            def safe(name):
                value = fields.get(name)
                if value is not None and (type(value) is not str or not value.isprintable()):
                    raise PermissionError
                return value

            if slip.content.kind != "delivery":
                return replace(page, cooking_note=safe("cooking_note"))
            own = fields.get("store_delivery") is True
            amount = fields.get("collect_amount")
            if amount is not None and (not own or type(amount) is not int or amount < 0):
                raise PermissionError
            return replace(
                page,
                delivery_note=safe("delivery_note"),
                address=safe("address") if own else None,
                phone=safe("phone") if own and fields.get("contact_required") is True else None,
                collect_amount=amount,
            )
