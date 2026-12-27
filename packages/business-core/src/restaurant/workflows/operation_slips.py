"""Receipt snapshot and print request share the business transaction."""

from contextlib import contextmanager

from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.slips import SlipSource


class SlipRepository:
    def __init__(self, tx, permission):
        self.tx = tx
        self.permission = permission

    @contextmanager
    def transaction(self):
        yield self

    def allowed(self, ctx):
        self.tx.check(ctx.store_id, ctx.user.id)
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
            self.tx.save(request.store, "slips", request.order, (*old, result))
            self.tx.save(request.store, "slip", result.id, result)
            self.tx.signal("receipt.print", result.id, result.content.version)
        self.tx.record(scope, request, result, "rejected" if result is None else "requested")

    def audit(self, event):
        self.tx.check(event.store, event.actor)
        if event.slip is not None:
            self.tx.save(event.store, "slip-audit", event.slip, event)
