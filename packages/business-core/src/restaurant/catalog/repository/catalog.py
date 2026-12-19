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
        # Ties use created_at, then id. Never overflow the int4 position.
        return 0 if last is None else min(last + 1, 2**31 - 1)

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

    def page(self, kind: str, *, limit: int, cursor: UUID | None, sale_status: str | None):
        """Keyset pagination. Resolve anchors inside the same filtered store."""
        from sqlalchemy import tuple_

        require_permission(self._role, Permission.MENU_READ)
        model = {"menu_item": MenuItem, "menu_group": MenuGroup, "option_group": OptionGroup}[kind]
        stmt = select(model).where(model.store_id == self._store)
        if sale_status is not None:
            if model is not MenuItem:
                raise ValueError("sale_status")
            stmt = stmt.where(MenuItem.sale_status == sale_status)
        order = (model.sort_order, model.created_at, model.id)
        if cursor is not None:
            anchor = self._session.scalar(stmt.where(model.id == cursor))
            if anchor is None:
                return None
            stmt = stmt.where(tuple_(*order) > (anchor.sort_order, anchor.created_at, anchor.id))
        return self._session.scalars(stmt.order_by(*order).limit(limit + 1)).all()

    def item_links(self, ids: Sequence[UUID]) -> dict[UUID, list[UUID]]:
        require_permission(self._role, Permission.MENU_READ)
        link = MenuItemOptionGroup
        rows = self._session.execute(
            select(link.menu_item_id, link.option_group_id)
            .where(link.store_id == self._store, link.menu_item_id.in_(ids))
            .order_by(link.sort_order)
        )
        result = {i: [] for i in ids}
        for item_id, group_id in rows:
            result[item_id].append(group_id)
        return result

    def options(self, ids: Sequence[UUID]) -> dict[UUID, list[Option]]:
        require_permission(self._role, Permission.MENU_READ)
        rows = self._session.scalars(
            select(Option)
            .where(Option.store_id == self._store, Option.option_group_id.in_(ids))
            .order_by(Option.sort_order)
        )
        result = {i: [] for i in ids}
        for option in rows:
            result[option.option_group_id].append(option)
        return result

    def get_option_group(self, key: UUID) -> OptionGroup | None:
        require_permission(self._role, Permission.MENU_READ)
        return self._session.scalar(
            select(OptionGroup).where(OptionGroup.store_id == self._store, OptionGroup.id == key)
        )

    def links_exist(self, menu_group_id: UUID | None, option_group_ids: Sequence[UUID]) -> bool:
        require_permission(self._role, Permission.MENU_WRITE)
        if (
            menu_group_id is not None
            and self._session.scalar(
                select(MenuGroup.id).where(
                    MenuGroup.store_id == self._store, MenuGroup.id == menu_group_id
                )
            )
            is None
        ):
            return False
        if not option_group_ids:
            return True
        matches = self._session.scalars(
            select(OptionGroup.id)
            .where(OptionGroup.store_id == self._store, OptionGroup.id.in_(option_group_ids))
            .order_by(OptionGroup.id)
        ).all()
        return len(matches) == len(option_group_ids)

    def orderable_items(self, ids: Sequence[UUID]) -> list[ItemDetail]:
        """한 문장의 스냅샷으로 가격과 연결된 옵션을 읽는다. 누락과 타 매장을 구분하지 않는다."""
        require_permission(self._role, Permission.MENU_READ)
        link = MenuItemOptionGroup
        rows = self._session.execute(
            select(MenuItem, OptionGroup, Option)
            .select_from(MenuItem)
            .outerjoin(link)
            .outerjoin_from(link, OptionGroup)
            .outerjoin_from(OptionGroup, Option)
            .where(MenuItem.store_id == self._store, MenuItem.id.in_(ids))
            .order_by(MenuItem.id, link.sort_order, OptionGroup.id, Option.sort_order, Option.id)
            .execution_options(populate_existing=True)
        )
        result = []
        for item, children in groupby(rows, key=lambda row: row[0]):
            groups = tuple(
                GroupOptions(group, tuple(row[2] for row in opts if row[2] is not None))
                for group, opts in groupby(children, key=lambda row: row[1])
                if group is not None
            )
            result.append(ItemDetail(item, None, groups))
        return result
