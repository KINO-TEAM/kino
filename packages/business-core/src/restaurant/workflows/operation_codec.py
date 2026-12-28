"""Versioned data only. Never import a class named by an incoming record."""

import json
from dataclasses import fields
from datetime import date, datetime
from uuid import UUID

import restaurant.inventory.public as inv
import restaurant.orders.public as orders
from restaurant.integrations.public import links, ready
from restaurant.kitchen.public import ReadyIntent, Ticket
from restaurant.shared.money import Money
from restaurant.workflows import (
    booking_push,
    order_changes,
    ready_notice,
    reservations,
    slips,
    ticket,
)

_TYPES = {
    cls.__name__: cls
    for cls in (
        Money,
        slips.Issue,
        slips.Slip,
        slips.Content,
        slips.IssueAudit,
        orders.OptionSnapshot,
        orders.ItemSnapshot,
        orders.OrderSnapshot,
        orders.Revision,
        orders.Bill,
        orders.Edit,
        orders.EditPreview,
        orders.Addition,
        orders.Cancel,
        orders.CancelState,
        orders.Cancellation,
        orders.Confirmation,
        orders.CollectionAudit,
        order_changes.Sale,
        order_changes.OwnerPinTarget,
        order_changes.ChangeAudit,
        inv.Selection,
        inv.Recipe,
        inv.Ingredient,
        inv.Requirements,
        inv.stock.Event,
        inv.stock.Movement,
        inv.stock.ShortageNotice,
        inv.stock.Balance,
        inv.stock.CountedBalance,
        Ticket,
        ticket.Action,
        ReadyIntent,
        reservations.Booking,
        reservations.Schedule,
        booking_push.Push,
        links.Source,
        links.Link,
        ready_notice.Request,
    )
}
_TYPES.update(PlatformDelivery=ready.Delivery, PushDelivery=booking_push.Delivery)
_NAMES = {cls: k for k, cls in _TYPES.items()}
_SCALARS = {"UUID": UUID, "datetime": datetime.fromisoformat, "date": date.fromisoformat}


def _encode(value):
    cls = type(value)
    if value is None or cls in (int, bool, str):
        return value
    if cls is UUID:
        return ["UUID", str(value)]
    if cls in (datetime, date):
        return [cls.__name__, value.isoformat()]
    if cls is tuple:
        return ["tuple", [_encode(v) for v in value]]
    if cls not in _NAMES:
        raise TypeError("unsupported operational value")
    return [_NAMES[cls], {f.name: _encode(getattr(value, f.name)) for f in fields(cls)}]


def dumps(value):
    return json.dumps({"v": 1, "data": _encode(value)}, separators=(",", ":"))


def _restore(value, store):
    if value is None or type(value) in (int, bool, str):
        return value
    if type(value) is not list or len(value) != 2:
        raise ValueError("invalid record")
    name, body = value
    if name in _SCALARS:
        return _SCALARS[name](body)
    if name == "tuple":
        if type(body) is not list:
            raise ValueError("invalid tuple")
        return tuple(_restore(v, store) for v in body)
    cls = _TYPES.get(name)
    if cls is None or type(body) is not dict or set(body) != {f.name for f in fields(cls)}:
        raise ValueError("unsupported record")
    result = cls(**{key: _restore(v, store) for key, v in body.items()})
    if getattr(result, "store", store) != store or getattr(result, "store_id", store) != store:
        raise PermissionError
    return result


def loads(row, store):
    if (
        type(row) is not dict
        or set(row) != {"v", "data"}
        or type(row["v"]) is not int
        or row["v"] != 1
    ):
        raise ValueError("unknown operations schema")
    return _restore(row["data"], store)
