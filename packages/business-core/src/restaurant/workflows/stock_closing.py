"""Store-locked owner counts. Resolve outstanding reservations before counting."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy import text

from restaurant.access.public import Permission, Role
from restaurant.inventory.public import opening_balance, stock
from restaurant.shared.idempotency import BusinessRejected, KeyReused, validate_key
from restaurant.workflows.operating import Operations
from restaurant.workflows.operation_codec import dumps, loads


def capacity(recipe, balances):
    limits = []
    missing = []
    combined = {}
    for item in recipe.ingredients:
        key = item.name, item.unit
        combined[key] = (
            item
            if key not in combined
            else replace(item, quantity=item.quantity + combined[key].quantity)
        )
    for key, ingredient in combined.items():
        balance = balances.get(key)
        if balance is None:
            return None
        limits.append(max(0, balance.available) // ingredient.quantity)
        if balance.available < ingredient.quantity:
            missing.append(replace(ingredient, quantity=ingredient.quantity - balance.available))
    return min(limits), tuple(missing)


def _pending(ops, tx):
    refs = tx.db.scalars(
        text("""SELECT ref FROM kino_ops.entries
    WHERE store_id=:s AND kind='stock-head' ORDER BY ref"""),
        dict(s=tx.store),
    )
    for ref in refs:
        order = loads(ref, tx.store)
        if type(order) is not UUID:
            raise PermissionError
        head = tx.load(tx.store, "stock-head", order)
        if head.state != "waste_review":
            continue
        cmd = head.command
        current = ops._current(tx, order)
        if (
            (head.store, cmd.store, cmd.order) != (tx.store, tx.store, order)
            or current is None
            or not current.sale.order.cancelled
            or current.ticket.state != "cancelled"
            or current.ticket.revision != cmd.revision
            or stock.previous(tx, cmd) != head
        ):
            raise PermissionError
        if (
            current.ticket.actual is None
            and tx.load(tx.store, "stock-resolution", cmd.event) is None
        ):
            yield head


@dataclass(frozen=True)
class StockClosing:
    ops: Operations
    allow: Callable | None = None
    writes_enabled: bool = False

    def _read(self, ctx, tx, identity):
        if ctx.role != Role.OWNER or identity not in self.ops.rules.opening:
            raise PermissionError
        return opening_balance(tx, identity, self.ops.rules.opening[identity])

    def sheet(self, identity):
        with self.ops._open(Permission.MENU_WRITE, read_only=True) as (ctx, tx):
            return tx.store, identity, self._read(ctx, tx, identity)

    def shortages(self):
        with self.ops._open(Permission.MENU_WRITE, read_only=True) as (ctx, tx):
            if ctx.role != Role.OWNER:
                raise PermissionError
            balances = {i: self._read(ctx, tx, i) for i in self.ops.rules.opening}
            result = []
            for variant, version in sorted(set(self.ops.rules.variants.values())):
                recipe = tx.load(tx.store, "recipe", (variant, version))
                if recipe is None:
                    result.append((variant, None, ()))
                    continue
                if (recipe.store, recipe.variant, recipe.version) != (tx.store, variant, version):
                    raise PermissionError
                limit = capacity(recipe, balances)
                if limit is None or limit[0] == 0:
                    result.append((variant, *(limit or (None, ()))))
            return tuple(result)

    def pending(self):
        with self.ops._open(Permission.MENU_WRITE, read_only=True) as (ctx, tx):
            if ctx.role != Role.OWNER:
                raise PermissionError
            return tuple(_pending(self.ops, tx))

    def _write(self, store, command, key, apply):
        validate_key(key)
        if store != self.ops.store:
            raise PermissionError
        with self.ops._open(Permission.MENU_WRITE) as (ctx, tx):
            if (
                self.writes_enabled is not True
                or ctx.role != Role.OWNER
                or self.allow is None
                or self.allow(ctx, command) is not True
            ):
                raise PermissionError
            scope = (store, ctx.user.id, "stock.closing", key)
            prior = tx.prior(scope)
            if prior is not None:
                if command != prior[0]:
                    raise KeyReused
                if prior[1] is not None:
                    return prior[1]
            try:
                with tx.savepoint():
                    result, before, after = apply(ctx, tx)
            except BusinessRejected:
                tx.record(scope, command, None, "rejected")
                raise
            tx.audit(
                "stock.adjustment",
                dumps(("approved", command, before, after)),
                tx._identity(scope)["key"],
            )
            tx.record(scope, command, result, "accepted")
            return result

    def count(self, sheet, physical, *, key):
        store, identity, expected = sheet
        if type(physical) is not int or physical < 0:
            raise BusinessRejected("INVALID_COUNT")

        def adjust(ctx, tx):
            current = self._read(ctx, tx, identity)
            if current != expected:
                raise BusinessRejected("STALE_COUNT")
            for event in _pending(self.ops, tx):
                plan = stock.current_plan(tx, store, event.command.order, event.command.revision)
                if any((i.name, i.unit) == identity for i in plan.ingredients):
                    raise BusinessRejected("UNRESOLVED_HOLD")
            updated = stock.counted(current, physical)
            tx.save(store, "balance", identity, updated)
            return updated, current, updated

        return self._write(store, ("count", sheet, physical), key, adjust)

    def resolve(self, event, answer, *, key):
        if type(event) is not stock.Movement or answer not in (
            "used",
            "discarded",
            "reusable",
            "unknown",
        ):
            raise BusinessRejected("INVALID_HOLD")

        def apply(ctx, tx):
            if event not in _pending(self.ops, tx):
                raise BusinessRejected("STALE_HOLD")
            cmd = event.command
            plan = stock.current_plan(tx, tx.store, cmd.order, cmd.revision)
            affected = sorted({(item.name, item.unit) for item in plan.ingredients})

            def balances():
                return tuple((key, self._read(ctx, tx, key)) for key in affected)

            before = balances()
            stock.resolve_hold(tx, event, answer)
            return answer, before, balances()

        return self._write(event.store, ("resolve", event, answer), key, apply)
