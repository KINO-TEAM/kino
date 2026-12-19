"""Store-bound reads and idempotent creates for the catalog."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from restaurant.access.public import AuthenticatedUser, Permission, StoreAccess, run_write
from restaurant.catalog.domain.menu_group import MenuGroupError
from restaurant.catalog.domain.menu_item import MenuItemRules, NewMenuItem
from restaurant.catalog.domain.options import NewOption, OptionError
from restaurant.catalog.repository.catalog import CatalogRepository
from restaurant.shared.idempotency import (
    BusinessRejected,
    InputHasher,
    OutboxEvent,
    WriteContract,
    WriteOutcome,
    WriteRequest,
    WriteSuccess,
)
from restaurant.shared.money import Money, MoneyError

BASE = {"id", "name", "sort_order", "version", "created_at", "updated_at"}
ITEM_CREATED = "catalog.menu_item.created"
CONTRACTS = {
    "menu_group": WriteContract(
        "catalog.menu_group.create", {1: frozenset(BASE | {"description"})}
    ),
    "menu_item": WriteContract(
        "catalog.menu_item.create",
        {
            1: frozenset(
                BASE
                | {
                    "price.amount",
                    "price.currency",
                    "sale_status",
                    "menu_group_id",
                    "option_group_ids",
                }
            )
        },
        {
            (ITEM_CREATED, 1): frozenset(
                {"menu_item_id", "name", "price.amount", "price.currency", "sale_status"}
            )
        },
    ),
    "option_group": WriteContract(
        "catalog.option_group.create",
        {
            1: frozenset(
                BASE
                | {
                    "min_select",
                    "max_select",
                    "price_rule",
                    "options.id",
                    "options.name",
                    "options.sale_status",
                    "options.max_quantity",
                    "options.sort_order",
                    "options.price_delta.amount",
                    "options.price_delta.currency",
                }
            )
        },
    ),
}


class InvalidCatalogInput(ValueError):
    """A malformed cursor or a field outside a storage bound."""


def _base(record):
    return dict(
        id=str(record.id),
        name=record.name,
        sort_order=record.sort_order,
        version=record.version,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
    )


def _item(row, ids: Sequence[UUID]):
    return dict(
        _base(row),
        price=row.price_amount.to_contract(),
        sale_status=row.sale_status,
        menu_group_id=str(row.menu_group_id) if row.menu_group_id else None,
        option_group_ids=[str(i) for i in ids],
    )


def _options(group, options):
    return dict(
        _base(group),
        min_select=group.min_select,
        max_select=group.max_select,
        price_rule=group.price_rule,
        options=[
            dict(
                id=str(row.id),
                name=row.name,
                sort_order=row.sort_order,
                sale_status=row.sale_status,
                max_quantity=row.max_quantity,
                price_delta=row.price_delta_amount.to_contract(),
            )
            for row in options
        ],
    )


def _price(raw):
    price = Money.from_contract(raw)
    if price.amount > 2**63 - 1:
        raise InvalidCatalogInput
    return price


def _insert(repo: CatalogRepository, kind: str, data: dict) -> WriteSuccess:
    # PostgreSQL text columns cannot store NUL. Reject before constructing ORM rows.
    labels = [data["name"], data.get("description") or ""]
    labels.extend(option["name"] for option in data.get("options", []))
    if any("\x00" in label for label in labels):
        raise InvalidCatalogInput
    sort = data.get("sort_order")
    if sort is not None and sort > 2**31 - 1:
        raise InvalidCatalogInput
    events = ()
    if kind == "menu_group":
        row = repo.add_menu_group(data["name"], description=data.get("description"))
        body = dict(_base(row), description=row.description)
    elif kind == "option_group":
        if data["max_select"] > 2**31 - 1 or data["min_select"] > 2**31 - 1:
            raise InvalidCatalogInput
        options = [
            NewOption(
                o["name"],
                _price(o["price_delta"]),
                o.get("sale_status", "on_sale"),
                o.get("max_quantity", 1),
            )
            for o in data["options"]
        ]
        row = repo.add_option_group(
            data["name"],
            min_select=data["min_select"],
            max_select=data["max_select"],
            options=options,
            price_rule=data.get("price_rule", "sum"),
            sort_order=sort,
        )
        body = _options(row, repo.options([row.id])[row.id])
    else:
        group = UUID(data["menu_group_id"]) if data.get("menu_group_id") else None
        ids = [UUID(i) for i in data.get("option_group_ids", [])]
        if not repo.links_exist(group, ids):
            raise BusinessRejected("VALIDATION_FAILED")
        item = NewMenuItem.create(
            name=data["name"],
            price=_price(data["price"]),
            sale_status=data.get("sale_status", "on_sale"),
            sort_order=sort,
        )
        row = repo.add_item(item, menu_group_id=group, option_group_ids=ids)
        body = _item(row, ids)
        payload = dict(
            menu_item_id=str(row.id),
            name=row.name,
            price=body["price"],
            sale_status=row.sale_status,
        )
        events = (OutboxEvent(ITEM_CREATED, 1, row.id, row.version, payload),)
    return WriteSuccess(status=201, body=body, target_type=kind, target_id=row.id, events=events)


@dataclass(frozen=True)
class CatalogService:
    access: StoreAccess
    user: AuthenticatedUser
    store_id: UUID

    def create(
        self, kind: str, data: dict, *, key: str, correlation_id: UUID, hasher: InputHasher
    ) -> WriteOutcome:
        """The validated wire input, excluding unset fields, is also the hash input."""
        request = WriteRequest(CONTRACTS[kind], key, data, correlation_id)

        def save(ctx):
            try:
                return _insert(CatalogRepository(ctx), kind, request.command)
            except (
                MenuGroupError,
                MenuItemRules.Invalid,
                MoneyError,
                OptionError,
                InvalidCatalogInput,
            ) as exc:
                raise BusinessRejected("VALIDATION_FAILED") from exc

        return run_write(
            self.access,
            self.user,
            self.store_id,
            Permission.MENU_WRITE,
            request,
            save,
            hasher=hasher,
        )

    def detail(self, kind: str, key: UUID) -> dict | None:
        with self.access.open(self.user, self.store_id, Permission.MENU_READ) as ctx:
            repo = CatalogRepository(ctx)
            if kind == "option_group":
                group = repo.get_option_group(key)
                return _options(group, repo.options([key])[key]) if group else None
            detail = repo.get_item(key)
            if detail is None:
                return None
            groups = [_options(g.group, g.options) for g in detail.option_groups]
            return dict(
                _item(detail.item, [g.group.id for g in detail.option_groups]), option_groups=groups
            )

    def page(
        self,
        kind: str,
        *,
        cursor: str | None = None,
        limit: int = 50,
        sale_status: str | None = None,
    ) -> dict:
        if not 1 <= limit <= 100:
            raise InvalidCatalogInput
        try:
            anchor = UUID(cursor) if cursor is not None else None
        except ValueError as exc:
            raise InvalidCatalogInput from exc
        with self.access.open(self.user, self.store_id, Permission.MENU_READ) as ctx:
            repo = CatalogRepository(ctx)
            rows = repo.page(kind, limit=limit, cursor=anchor, sale_status=sale_status)
            if rows is None:
                raise InvalidCatalogInput
            more = len(rows) > limit
            rows = rows[:limit]
            ids = [row.id for row in rows]
            if kind == "menu_item":
                links = repo.item_links(ids)
                items = [_item(row, links[row.id]) for row in rows]
            elif kind == "option_group":
                choices = repo.options(ids)
                items = [_options(row, choices[row.id]) for row in rows]
            else:
                items = [dict(_base(row), description=row.description) for row in rows]
            return dict(items=items, next_cursor=str(ids[-1]) if more else None)


def get_orderable_items(ctx, ids: Sequence[UUID]) -> dict[UUID, dict]:
    """호출자의 매장 트랜잭션 안에서 주문 계산에 필요한 값만 복사한다."""
    return {
        entry.item.id: dict(
            name=entry.item.name,
            price=entry.item.price_amount,
            sale_status=entry.item.sale_status,
            groups=[_options(o.group, o.options) for o in entry.option_groups],
        )
        for entry in CatalogRepository(ctx).orderable_items(ids)
    }
