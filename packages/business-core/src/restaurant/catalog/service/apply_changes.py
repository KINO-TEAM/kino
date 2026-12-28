"""Transactional catalog entry point shared by authenticated callers."""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from restaurant.access.public import Permission, PermissionDeniedError, StoreContext, run_write
from restaurant.catalog.repository.changes import CatalogChangeRepository
from restaurant.catalog.service.catalog import CatalogService
from restaurant.catalog.service.changes import (
    CHANGE_OPERATION,
    CatalogPolicy,
    check_plan,
    item_quote,
    pizza_quote,
    require_approval,
)
from restaurant.catalog.service.offers import Offer
from restaurant.catalog.service.sale_windows import (
    ChannelResult,
    SoldOutWindow,
    delivery_action,
    sold_out_window,
)
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.idempotency import (
    BusinessRejected,
    InputHasher,
    WriteContract,
    WriteOutcome,
    WriteRequest,
    WriteSuccess,
)
from restaurant.shared.money import Money

CHANGE = WriteContract(
    CHANGE_OPERATION,
    {
        1: frozenset(
            {
                "store_id",
                "items.menu_item_id",
                "items.version",
                "items.new_version",
                "items.price.amount",
                "items.price.currency",
                "items.new_price.amount",
                "items.new_price.currency",
                "items.sale_status",
                "items.new_sale_status",
                "items.channel",
                "items.size",
                "items.kino_status",
                "items.external_status",
            }
        )
    },
)


class CatalogWriteUnavailable(Exception):
    """The current role is not configured for RLS-protected catalog updates."""


def _offers(rows) -> list[Offer]:
    return [Offer(r.store_id, r.id, r.version, r.price_amount, r.sale_status) for r in rows]


@dataclass(frozen=True)
class CatalogChanges:
    catalog: CatalogService
    policy: CatalogPolicy
    clock: Clock = utc_now

    def _require_manager(self) -> None:
        if self.policy.is_manager(self.catalog.store_id, self.catalog.user.id) is not True:
            raise PermissionDeniedError

    def _read(self, ids: Sequence[UUID]) -> list[Offer]:
        self._require_manager()
        svc = self.catalog
        with svc.access.open(svc.user, svc.store_id, Permission.MENU_WRITE) as ctx:
            rows = CatalogChangeRepository(ctx).targets(ids, lock=False)
            return _offers(rows)

    def quote(self, ids: Sequence[UUID], increase: Money) -> dict:
        return pizza_quote(self.catalog.store_id, self._read(ids), increase, self.policy.variant)

    def quote_item(self, item_id: UUID, price: Money | None, status: str | None) -> dict:
        (row,) = self._read([item_id])
        return item_quote(self.catalog.store_id, row, price, status, self.policy.variant)

    def opening_stock(self) -> tuple[Offer, ...]:
        """Only the current manager can review the store's outstanding sold-out revisions."""
        self._require_manager()
        svc = self.catalog
        with svc.access.open(svc.user, svc.store_id, Permission.MENU_WRITE) as ctx:
            rows = _offers(CatalogChangeRepository(ctx).sold_out())
            if any(row.store != svc.store_id or row.status != "sold_out" for row in rows):
                raise PermissionError
            return tuple(rows)

    def opening_quotes(self, selected: tuple[Offer, ...]) -> tuple[dict, ...]:
        """Re-read the entire selection before returning single-item plans for approval."""
        self._require_manager()
        if (
            type(selected) is not tuple
            or not selected
            or any(type(r) is not Offer for r in selected)
        ):
            raise BusinessRejected("INVALID_TARGET")
        if any(r.store != self.catalog.store_id for r in selected):
            raise PermissionError
        current = self._read([r.item for r in selected])
        if tuple(current) != selected or any(r.status != "sold_out" for r in current):
            raise BusinessRejected("VERSION_CONFLICT")
        return tuple(
            item_quote(self.catalog.store_id, row, None, "on_sale", self.policy.variant)
            for row in current
        )

    def plan_reopening(
        self, item_id: UUID, version: int, *, mode: str = "manual", until: datetime | None = None
    ) -> SoldOutWindow:
        """Bind the reminder to a confirmed sold-out revision and this store's business day."""
        self._require_manager()
        svc = self.catalog
        with svc.access.open(svc.user, svc.store_id, Permission.MENU_WRITE) as ctx:
            (row,) = _offers(CatalogChangeRepository(ctx).targets([item_id], lock=False))
            if row.store != svc.store_id or row.item != item_id:
                raise PermissionError
            if type(version) is not int or row.version != version:
                raise BusinessRejected("VERSION_CONFLICT")
            return sold_out_window(row, self.clock(), ctx.business_day_cutoff, mode, until)

    def reopening_quote(self, window: SoldOutWindow) -> dict | None:
        """Only prepare the manager's normal status change. Apply rechecks the version."""
        if window.offer.store != self.catalog.store_id:
            raise PermissionError
        (current,) = self._read([window.offer.item])
        if not window.due_for(current, self.clock()):
            return None
        return item_quote(self.catalog.store_id, current, None, "on_sale", self.policy.variant)

    def channel_actions(self, results: dict[UUID, ChannelResult | None]) -> dict[UUID, str]:
        """Reconcile independently. No assumption that a local price reached a channel."""
        actions = {}
        for row in self._read(list(results)):
            if row.store != self.catalog.store_id:
                raise PermissionError
            variant = self.policy.variant(row.store, row.item)
            if (
                not variant
                or variant.kind != "pizza"
                or (variant.store_id, variant.item_id) != (row.store, row.item)
            ):
                raise BusinessRejected("INVALID_TARGET")
            actions[row.item] = delivery_action(
                row, variant.channel, variant.size, results[row.item]
            )
        return actions

    def apply(
        self,
        plan: dict,
        *,
        approval_id: UUID | None,
        key: str,
        correlation_id: UUID,
        hasher: InputHasher,
    ) -> WriteOutcome:
        # A successful replay skips the handler. Check the current manager mapping here too.
        self._require_manager()
        svc = self.catalog
        plan = deepcopy(plan)
        command = dict(plan=plan, approval_id=str(approval_id) if approval_id is not None else None)
        request = WriteRequest(CHANGE, key, command, correlation_id, approval_id)

        def save(ctx: StoreContext) -> WriteSuccess:
            repo = CatalogChangeRepository(ctx, clock=self.clock)
            try:
                ids = [UUID(item["menu_item_id"]) for item in plan["items"]]
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                raise BusinessRejected("VALIDATION_FAILED") from exc
            # FOR UPDATE itself requires UPDATE. With a read-only role we can still
            # report stale or unauthorized plans, but must never attempt the write.
            writable = repo.can_update()
            rows = repo.targets(ids, lock=writable)
            self._require_manager()
            try:
                needs_pin = check_plan(ctx.store_id, _offers(rows), plan, self.policy.variant)
            except (ValueError, TypeError, KeyError) as exc:
                raise BusinessRejected("VALIDATION_FAILED") from exc
            if needs_pin:
                if not isinstance(approval_id, UUID):
                    raise BusinessRejected("APPROVAL_REQUIRED")
                proof = self.policy.owner_approval(ctx.store_id, ctx.user.id, approval_id)
                require_approval(
                    proof, approval_id, ctx.store_id, ctx.user.id, plan, hasher, self.clock()
                )
            elif approval_id is not None:
                raise BusinessRejected("VALIDATION_FAILED")
            if not writable:
                raise CatalogWriteUnavailable

            items = []
            for row, item in zip(rows, plan["items"], strict=True):
                version = repo.apply(
                    row, Money.from_contract(item["new_price"]), item["new_sale_status"]
                )
                items.append(
                    dict(
                        item,
                        new_version=version,
                        kino_status="applied",
                        external_status="unconfirmed",
                    )
                )
            body = dict(store_id=str(ctx.store_id), items=items)
            if len(items) == 1:
                return WriteSuccess(200, body, "menu_item", ids[0])
            return WriteSuccess(200, body, "catalog_price_approval", approval_id)

        return run_write(
            svc.access,
            svc.user,
            svc.store_id,
            Permission.MENU_WRITE,
            request,
            save,
            hasher=hasher,
            clock=self.clock,
        )
