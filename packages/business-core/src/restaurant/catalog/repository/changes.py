"""Optional catalog write path. This adapter never grants privileges."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import select, text

from restaurant.access.public import Permission, require_permission
from restaurant.shared.idempotency import BusinessRejected
from restaurant.shared.money import Money

from .catalog import CatalogRepository
from .models import MenuItem

_CAN_UPDATE = text("""
    SELECT row_security_active('catalog.menu_items')
        AND has_column_privilege('catalog.menu_items', 'price_amount', 'UPDATE')
        AND has_column_privilege('catalog.menu_items', 'sale_status', 'UPDATE')
        AND has_column_privilege('catalog.menu_items', 'version', 'UPDATE')
        AND has_column_privilege('catalog.menu_items', 'updated_at', 'UPDATE')
""")


class CatalogChangeRepository(CatalogRepository):
    def can_update(self) -> bool:
        require_permission(self._role, Permission.MENU_WRITE)
        return self._session.scalar(_CAN_UPDATE) is True

    def sold_out(self) -> list[MenuItem]:
        require_permission(self._role, Permission.MENU_WRITE)
        return list(
            self._session.scalars(
                select(MenuItem)
                .where(MenuItem.store_id == self._store, MenuItem.sale_status == "sold_out")
                .order_by(MenuItem.sort_order, MenuItem.id)
                .execution_options(populate_existing=True)
            )
        )

    def targets(self, ids: Sequence[UUID], *, lock: bool) -> list[MenuItem]:
        require_permission(self._role, Permission.MENU_WRITE)
        if not ids or len(set(ids)) != len(ids):
            raise BusinessRejected("INVALID_TARGET")
        stmt = (
            select(MenuItem)
            .where(MenuItem.store_id == self._store, MenuItem.id.in_(ids))
            .order_by(MenuItem.id)
            .execution_options(populate_existing=True)
        )
        # Overlapping batches always acquire locks in the same order.
        rows = self._session.scalars(stmt.with_for_update() if lock else stmt)
        found = {row.id: row for row in rows}
        if len(found) != len(ids):
            raise BusinessRejected("MENU_ITEM_NOT_FOUND")
        return [found[i] for i in ids]

    def apply(self, row: MenuItem, price: Money, status: str) -> int:
        require_permission(self._role, Permission.MENU_WRITE)
        table = MenuItem.__table__
        c = table.c
        stmt = (
            table.update()
            .where(
                c.store_id == self._store,
                c.id == row.id,
                c.version == row.version,
                c.price_amount == row.price_amount,
                c.sale_status == row.sale_status,
            )
            .values(
                price_amount=price,
                sale_status=status,
                version=c.version + 1,
                updated_at=self._clock(),
            )
            .returning(c.version, c.price_amount, c.sale_status)
        )
        saved = self._session.execute(stmt).one_or_none()
        if saved is None or tuple(saved) != (row.version + 1, price, status):
            raise BusinessRejected("VERSION_CONFLICT")
        return saved.version
