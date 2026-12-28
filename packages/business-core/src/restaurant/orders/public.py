"""Order application functions. The workflow owns the transaction."""

from dataclasses import dataclass, replace
from uuid import UUID

from restaurant.access.public import (
    Permission,
    PermissionDeniedError,
    Role,
    StoreContext,
    require_permission,
)
from restaurant.orders.cancellation import Cancel as Cancel
from restaurant.orders.cancellation import Cancellation as Cancellation
from restaurant.orders.cancellation import CancelPolicy as CancelPolicy
from restaurant.orders.cancellation import CancelState as CancelState
from restaurant.orders.cancellation import ConditionalDiscount as ConditionalDiscount
from restaurant.orders.cancellation import cancel_order as cancel_order
from restaurant.orders.cancellation import cancellation_counts as cancellation_counts
from restaurant.orders.cancellation import cancellation_price as cancellation_price
from restaurant.orders.cancellation import cancellation_totals as cancellation_totals
from restaurant.orders.collections import Bill as Bill
from restaurant.orders.collections import CollectionAudit as CollectionAudit
from restaurant.orders.collections import Confirmation as Confirmation
from restaurant.orders.collections import KitchenEvidence as KitchenEvidence
from restaurant.orders.collections import canonical_change, require_editable
from restaurant.orders.collections import collection_ledger as collection_ledger
from restaurant.orders.collections import confirm_collection as confirm_collection
from restaurant.orders.collections import locked_collection_ledger as locked_collection_ledger
from restaurant.orders.domain.business_date import business_date_of as business_date_of
from restaurant.orders.domain.pricing import (
    MenuItemNotFound,
    MenuItemSoldOut,
    OrderableItem,
    OrderInputInvalid,
    OrderLineRequest,
    price_order,
)
from restaurant.orders.domain.snapshots import ItemSnapshot, OptionSnapshot, OrderSnapshot
from restaurant.orders.ledger import InvalidOrderCursor as InvalidOrderCursor
from restaurant.orders.ledger import OrderReader as OrderReader
from restaurant.orders.ledger import accepted_detail as accepted_detail
from restaurant.orders.ledger import creation_fields
from restaurant.orders.ledger import placed_snapshot as placed_snapshot
from restaurant.orders.repository.orders import OrderRepository
from restaurant.shared.idempotency import (
    BusinessRejected,
    OutboxEvent,
    WriteSuccess,
    validate_key,
)
from restaurant.shared.money import Money


def _options(groups, selected):
    lookup = {o["id"]: (group, o) for group in groups for o in group["options"]}
    quantities = {group["id"]: 0 for group in groups}
    result = []
    seen = set()
    for entry in selected:
        key = entry["option_id"]
        pair = lookup.get(key)
        if key in seen or pair is None:
            raise BusinessRejected("OPTION_SELECTION_INVALID")
        seen.add(key)
        group, opt = pair
        count = entry.get("quantity", 1)
        if type(count) is not int or not 1 <= count <= opt["max_quantity"]:
            raise BusinessRejected("OPTION_SELECTION_INVALID")
        if opt["sale_status"] != "on_sale":
            raise BusinessRejected("OPTION_SOLD_OUT")
        quantities[group["id"]] += count
        result.append(
            OptionSnapshot(
                UUID(group["id"]),
                group["name"],
                group["price_rule"],
                UUID(key),
                opt["name"],
                Money.from_contract(opt["price_delta"]),
                count,
            )
        )
    for group in groups:
        if not group["min_select"] <= quantities[group["id"]] <= group["max_select"]:
            raise BusinessRejected("OPTION_SELECTION_INVALID")
    return tuple(result)


def calculate(ctx: StoreContext, items: list[dict], catalog: dict[UUID, dict]) -> OrderSnapshot:
    require_permission(ctx.role, Permission.ORDER_CREATE)
    lines = [OrderLineRequest(UUID(i["menu_item_id"]), i["quantity"]) for i in items]
    menu = {
        key: OrderableItem(c["name"], c["price"], c["sale_status"] == "on_sale")
        for key, c in catalog.items()
    }
    try:
        priced = price_order(lines, menu)
        return OrderSnapshot(
            ctx.store_id,
            tuple(
                ItemSnapshot(
                    line.menu_item_id,
                    line.name,
                    line.unit_price,
                    line.quantity,
                    _options(catalog[line.menu_item_id]["groups"], item.get("options", [])),
                )
                for line, item in zip(priced.lines, items, strict=True)
            ),
        )
    except MenuItemNotFound as exc:
        raise BusinessRejected("MENU_ITEM_NOT_FOUND", item_ids=exc.menu_item_ids) from exc
    except MenuItemSoldOut as exc:
        raise BusinessRejected("MENU_ITEM_SOLD_OUT", item_ids=exc.menu_item_ids) from exc
    except OrderInputInvalid as exc:
        raise BusinessRejected("VALIDATION_FAILED") from exc


def quote(snapshot: OrderSnapshot) -> dict:
    return dict(
        items=[
            dict(
                menu_item_id=str(i.menu_item_id),
                name=i.name,
                quantity=i.quantity,
                unit_price=i.unit_price.to_contract(),
                line_total=i.line_total.to_contract(),
                selected_options=[
                    dict(
                        option_group_id=str(o.option_group_id),
                        option_group_name=o.option_group_name,
                        price_rule=o.price_rule,
                        option_id=str(o.option_id),
                        name=o.name,
                        price_delta=o.price_delta.to_contract(),
                        quantity=o.quantity,
                    )
                    for o in i.options
                ],
            )
            for i in snapshot.items
        ],
        adjustments=[],
        items_total=snapshot.items_total.to_contract(),
        total=snapshot.total.to_contract(),
    )


def save(ctx: StoreContext, snapshot: OrderSnapshot) -> WriteSuccess:
    row = OrderRepository(ctx).save(snapshot)
    common = creation_fields(row)
    body = dict(common, id=str(row.id), version=row.version)
    payload = dict(
        common,
        order_id=str(row.id),
        fulfillment_type="takeout",
        items=[
            dict(
                menu_item_id=str(i.menu_item_id),
                name=i.name,
                quantity=i.quantity,
                option_names=[o.name for o in i.options for _ in range(o.quantity)],
            )
            for i in snapshot.items
        ],
    )
    event = OutboxEvent("orders.order.placed", 1, row.id, row.version, payload)
    return WriteSuccess(
        status=201, body=body, target_type="order", target_id=row.id, events=(event,)
    )


# Synthetic revisions. A terminal cancellation retains the last priced lines.
@dataclass(frozen=True)
class Revision:
    order: UUID
    number: int
    version: int
    snapshot: OrderSnapshot
    paid: bool = False
    cancelled: bool = False

    @property
    def total(self) -> Money:
        return Money.won(0) if self.cancelled else self.snapshot.total


@dataclass(frozen=True)
class Addition:
    item: UUID
    quantity: int
    options: tuple[tuple[str, int], ...] = ()

    def line(self):
        return dict(
            menu_item_id=str(self.item),
            quantity=self.quantity,
            options=[dict(option_id=k, quantity=n) for k, n in self.options],
        )


@dataclass(frozen=True)
class Edit:
    store: UUID
    order: UUID
    version: int
    keep: tuple[int, ...]
    add: tuple[Addition, ...]
    confirmed: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class EditPreview:
    before: Revision
    after: OrderSnapshot
    # In addition order. Kept lines are pinned by the original snapshot.
    catalog_versions: tuple[int, ...]


def _authorize_edit(ctx, cmd):
    require_permission(ctx.role, Permission.ORDER_CREATE)
    if ctx.store_id != cmd.store:
        raise PermissionDeniedError
    if (
        type(cmd.version) is not int
        or cmd.version < 1
        or not isinstance(cmd.order, UUID)
        or type(cmd.keep) is not tuple
        or type(cmd.add) is not tuple
        or any(type(n) is not int for n in cmd.keep)
        or any(
            not isinstance(a, Addition)
            or not isinstance(a.item, UUID)
            or type(a.quantity) is not int
            or type(a.options) is not tuple
            or any(
                type(pair) is not tuple
                or len(pair) != 2
                or type(pair[0]) is not str
                or type(pair[1]) is not int
                for pair in a.options
            )
            for a in cmd.add
        )
        or (cmd.confirmed is not None and type(cmd.confirmed) is not int)
        or (cmd.reason is not None and type(cmd.reason) is not str)
    ):
        raise BusinessRejected("INVALID_EDIT")


def _edit_command(tx, cmd, prior=None):
    cmd, result = canonical_change(tx, cmd, prior)
    # No edit reason codes are defined. Existing successes remain replayable.
    if cmd.reason is not None and result is None:
        raise BusinessRejected("REASON")
    return cmd, result


def _reprice(ctx, tx, cmd):
    before = tx.load(ctx.store_id, cmd.order)
    if before.snapshot.store_id != ctx.store_id or before.order != cmd.order:
        raise PermissionDeniedError
    if type(before.version) is not int or before.version != cmd.version:
        raise BusinessRejected("VERSION_CONFLICT")
    old = before.snapshot
    if before.cancelled is not False:
        raise BusinessRejected("CANCELLED")
    if before.paid is not False:
        raise BusinessRejected("PAID")
    evidence = require_editable(tx, cmd, old.total)
    if evidence.state == "done" and ctx.role != Role.OWNER:
        raise BusinessRejected("APPROVAL")
    if evidence.state == "done" and cmd.add:
        raise BusinessRejected("KITCHEN")
    if len(old.items) != len(cmd.keep):
        raise BusinessRejected("INVALID_QUANTITY")
    if not cmd.add and cmd.keep == tuple(item.quantity for item in old.items):
        raise BusinessRejected("UNCHANGED_EDIT")
    lines = []
    for original, n in zip(old.items, cmd.keep, strict=True):
        if evidence.state == "done" and n > original.quantity:
            raise BusinessRejected("KITCHEN")
        if type(n) is not int or not 0 <= n <= original.quantity:
            raise BusinessRejected("INVALID_QUANTITY")
        if n:
            lines.append(replace(original, quantity=n))
    versions = ()
    if cmd.add:
        catalog = tx.catalog(ctx.store_id)
        fresh = calculate(ctx, [row.line() for row in cmd.add], catalog)
        versions = tuple(catalog[row.item].get("version") for row in cmd.add)
        if any(type(v) is not int or v < 1 for v in versions):
            raise BusinessRejected("UNKNOWN_CATALOG_VERSION")
        lines.extend(fresh.items)
    if not lines:
        raise BusinessRejected("EMPTY_EDIT")
    after = replace(old, items=tuple(lines))
    if evidence.paid_exchange and (
        ctx.role != Role.OWNER
        or old.adjustments
        or cmd.confirmed != old.total.amount
        or after.total != old.total
        or not cmd.add
        or sum(a.quantity for a in cmd.add)
        != sum(item.quantity for item in old.items) - sum(cmd.keep)
        or old.items == after.items
    ):
        raise BusinessRejected("PAID")
    return EditPreview(before, after, versions)


def prepare_edit(ctx: StoreContext, repository, cmd: Edit) -> EditPreview:
    _authorize_edit(ctx, cmd)
    with repository.transaction() as tx:
        cmd, _ = _edit_command(tx, cmd)
        return _reprice(ctx, tx, cmd)


def preview_edit(ctx: StoreContext, repository, cmd: Edit) -> dict:
    return quote(prepare_edit(ctx, repository, cmd).after)


def edit_order(ctx: StoreContext, repository, cmd: Edit, *, key: str) -> Revision:
    """Serialize order and request scope. Record the revision, audit and receipt atomically."""
    _authorize_edit(ctx, cmd)
    validate_key(key)
    scope = (ctx.store_id, ctx.user.id, "sim.order.edit", key)
    with repository.transaction() as tx:
        cmd, result = _edit_command(tx, cmd, tx.prior(scope))
        if result is not None:
            if cmd.confirmed is not None and ctx.role != Role.OWNER:
                raise PermissionDeniedError
            if (
                result.order != cmd.order
                or result.snapshot.store_id != ctx.store_id
                or type(result.version) is not int
                or result.version != cmd.version + 1
            ):
                raise PermissionDeniedError
            if cmd.confirmed is not None and result.snapshot.total.amount != cmd.confirmed:
                raise BusinessRejected("INVALID_RECEIPT")
            return result
        try:
            preview = _reprice(ctx, tx, cmd)
            before, snapshot = preview.before, preview.after
            if snapshot.total != before.snapshot.total or cmd.confirmed is not None:
                if ctx.role != Role.OWNER or cmd.confirmed != snapshot.total.amount:
                    raise BusinessRejected("RECONFIRM")
            # The adapter checks the displayed selection, plus owner approval on price changes.
            approved = getattr(tx, "approved_edit", None)
            if not callable(approved) or approved(ctx.user.id, cmd, preview) is not True:
                raise BusinessRejected("APPROVAL")
        except BusinessRejected as exc:
            rejection = exc
            tx.record(scope, cmd, None)
        else:
            after = replace(before, version=before.version + 1, snapshot=snapshot)
            tx.record(scope, cmd, after)
            return after
    raise rejection


def committed_order_ids(
    ctx: StoreContext, day, anchor: UUID | None, limit: int
) -> tuple[UUID, ...]:
    """Read an immutable POS page for one business day. Rescan from the head each pass."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("batch limit")
    batch = OrderRepository(ctx).page(day, 2**31 - 1, anchor, limit)
    if batch is None:
        raise BusinessRejected("STALE")
    return tuple(row.order.id for row in batch)


def latest_accepted_id(ctx: StoreContext, day) -> UUID | None:
    """Read the newest committed number, never the latest screen event or UUID."""
    return OrderRepository(ctx).latest_accepted_id(day)
