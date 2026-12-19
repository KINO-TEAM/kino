"""확인된 매장 문맥과 호출자의 트랜잭션을 사용한다. 커밋은 서비스가 맡는다."""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import groupby
from uuid import UUID

from sqlalchemy import func, select

from restaurant.access.public import Permission, StoreContext, require_permission
from restaurant.catalog.domain.menu_group import NewMenuGroup
from restaurant.catalog.domain.menu_item import NewMenuItem
from restaurant.catalog.domain.options import NewOption, NewOptionGroup, PriceRule
from restaurant.shared.clock import Clock, utc_now

from .models import MenuGroup, MenuItem, MenuItemOptionGroup, Option, OptionGroup


@dataclass(frozen=True, slots=True)
class GroupOptions:
    group: OptionGroup
    options: tuple[Option, ...]


@dataclass(frozen=True, slots=True)
class ItemDetail:
    item: MenuItem
    group: MenuGroup | None
    option_groups: tuple[GroupOptions, ...]


class CatalogRepository:
    def __init__(self, ctx: StoreContext, *, clock: Clock = utc_now):
        self._session = ctx.session
        self._store = ctx.store_id
        self._role = ctx.role
        self._clock = clock

    def _position(
        self, model: type[MenuGroup] | type[MenuItem] | type[OptionGroup], position: int | None
    ) -> int:
        if position is not None:
            return position
        last = self._session.scalar(
            select(func.max(model.sort_order)).where(model.store_id == self._store)
        )
        return 0 if last is None else last + 1

    def add_menu_group(self, name: str, *, description: str | None = None) -> MenuGroup:
        require_permission(self._role, Permission.MENU_WRITE)
        new = NewMenuGroup.create(name, description)
        now = self._clock()
        group = MenuGroup(
            store_id=self._store,
            name=new.name,
            description=new.description,
            sort_order=self._position(MenuGroup, None),
            created_at=now,
            updated_at=now,
        )
        self._session.add(group)
        self._session.flush()
        return group

    def add_option_group(
        self,
        name: str,
        *,
        min_select: int,
        max_select: int,
        options: Sequence[NewOption],
        price_rule: str = PriceRule.SUM,
        sort_order: int | None = None,
    ) -> OptionGroup:
        require_permission(self._role, Permission.MENU_WRITE)
        new = NewOptionGroup.create(
            name=name,
            min_select=min_select,
            max_select=max_select,
            price_rule=price_rule,
            options=options,
            sort_order=sort_order,
        )
        now = self._clock()
        group = OptionGroup(
            store_id=self._store,
            name=new.name,
            min_select=new.min_select,
            max_select=new.max_select,
            price_rule=new.price_rule.value,
            sort_order=self._position(OptionGroup, new.sort_order),
            created_at=now,
            updated_at=now,
        )
        self._session.add(group)
        self._session.flush()
        self._session.add_all(
            Option(
                store_id=self._store,
                option_group_id=group.id,
                name=option.name,
                price_delta_amount=option.price_delta,
                sale_status=option.sale_status.value,
                max_quantity=option.max_quantity,
                sort_order=i,
                created_at=now,
                updated_at=now,
            )
            for i, option in enumerate(new.options)
        )
        self._session.flush()
        return group

    def add_item(
        self,
        new: NewMenuItem,
        *,
        menu_group_id: UUID | None = None,
        option_group_ids: Sequence[UUID] = (),
    ) -> MenuItem:
        require_permission(self._role, Permission.MENU_WRITE)
        now = self._clock()
        item = MenuItem(
            store_id=self._store,
            name=new.name,
            menu_group_id=menu_group_id,
            price_amount=new.price,
            sale_status=new.sale_status.value,
            sort_order=self._position(MenuItem, new.sort_order),
            created_at=now,
            updated_at=now,
        )
        self._session.add(item)
        self._session.flush()
        self._session.add_all(
            MenuItemOptionGroup(
                store_id=self._store, menu_item_id=item.id, option_group_id=key, sort_order=i
            )
            for i, key in enumerate(option_group_ids)
        )
        self._session.flush()
        return item

    def get_item(self, item_id: UUID) -> ItemDetail | None:
        """복합 외래 키로 매장까지 조인하고 연결 순서대로 옵션을 한 번에 읽는다."""
        require_permission(self._role, Permission.MENU_READ)
        row = self._session.execute(
            select(MenuItem, MenuGroup)
            .outerjoin(MenuGroup)
            .where(MenuItem.store_id == self._store, MenuItem.id == item_id)
        ).one_or_none()
        if row is None:
            return None
        link = MenuItemOptionGroup
        rows = self._session.execute(
            select(OptionGroup, Option)
            .select_from(link)
            .join(OptionGroup)
            .join_from(OptionGroup, Option)
            .where(link.store_id == self._store, link.menu_item_id == item_id)
            .order_by(link.sort_order, Option.sort_order)
        )
        groups = tuple(
            GroupOptions(group, tuple(r[1] for r in options))
            for group, options in groupby(rows, key=lambda r: r[0])
        )
        return ItemDetail(row[0], row[1], groups)
