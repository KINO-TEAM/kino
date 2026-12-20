"""Order application functions. The workflow owns the transaction."""

from uuid import UUID

from restaurant.access.public import Permission, StoreContext, require_permission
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
from restaurant.orders.repository.orders import OrderRepository
from restaurant.shared.idempotency import BusinessRejected, OutboxEvent, WriteSuccess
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
    common = dict(
        order_no=row.order_no,
        status=row.status,
        channel=row.channel,
        ordered_at=row.ordered_at.isoformat(),
        business_date=row.business_date.isoformat(),
        total=row.total_amount.to_contract(),
    )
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
