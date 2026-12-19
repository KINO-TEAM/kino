"""매장별 메뉴·옵션 테이블. 모든 자식은 부모의 매장 키까지 참조한다."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from restaurant.shared.db import Base, UuidPk, kst_of
from restaurant.shared.money import Money


class _Named:
    id: Mapped[UuidPk]
    name: Mapped[str] = mapped_column(Text)
    sort_order: Mapped[int]
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")
    updated_at_kst: Mapped[datetime] = kst_of("updated_at")


class _Root(_Named):
    store_id: Mapped[UUID] = mapped_column(ForeignKey("access.stores.id", ondelete="RESTRICT"))
    version: Mapped[int] = mapped_column(server_default=text("1"))


def _named_constraints():
    return (
        UniqueConstraint("store_id", "id"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 40", name="name_length"),
        CheckConstraint("sort_order >= 0", name="sort_order"),
    )


def _root_constraints():
    return (
        *_named_constraints(),
        CheckConstraint("version > 0", name="version"),
        Index(None, "store_id", "sort_order", "created_at"),
    )


def _parent(key: str, table: str, *, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["store_id", key], [f"catalog.{table}.store_id", f"catalog.{table}.id"], ondelete=ondelete
    )


class MenuGroup(_Root, Base):
    __tablename__ = "menu_groups"
    __table_args__ = (
        *_root_constraints(),
        CheckConstraint("char_length(description) <= 200", name="description_length"),
        {"schema": "catalog"},
    )
    description: Mapped[str | None] = mapped_column(Text)


class MenuItem(_Root, Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        *_root_constraints(),
        CheckConstraint("char_length(description) <= 200", name="description_length"),
        CheckConstraint("price_amount >= 0", name="price_amount"),
        CheckConstraint("sale_status IN ('on_sale','sold_out')", name="sale_status"),
        _parent("menu_group_id", "menu_groups"),
        Index(None, "store_id", "menu_group_id"),
        {"schema": "catalog"},
    )
    menu_group_id: Mapped[UUID | None]
    description: Mapped[str | None] = mapped_column(Text)
    price_amount: Mapped[Money]
    sale_status: Mapped[str] = mapped_column(Text)


class OptionGroup(_Root, Base):
    __tablename__ = "option_groups"
    __table_args__ = (
        *_root_constraints(),
        CheckConstraint(
            "min_select >= 0 AND max_select >= 1 AND max_select >= min_select", name="selection"
        ),
        CheckConstraint("price_rule IN ('sum','max')", name="price_rule"),
        {"schema": "catalog"},
    )
    min_select: Mapped[int]
    max_select: Mapped[int]
    price_rule: Mapped[str] = mapped_column(Text, server_default=text("'sum'"))


class Option(_Named, Base):
    __tablename__ = "options"
    __table_args__ = (
        *_named_constraints(),
        _parent("option_group_id", "option_groups", ondelete="CASCADE"),
        UniqueConstraint("option_group_id", "sort_order"),
        CheckConstraint("price_delta_amount >= 0", name="price_delta_amount"),
        CheckConstraint("sale_status IN ('on_sale','sold_out')", name="sale_status"),
        CheckConstraint("max_quantity BETWEEN 1 AND 10", name="max_quantity"),
        {"schema": "catalog"},
    )
    store_id: Mapped[UUID]
    option_group_id: Mapped[UUID]
    price_delta_amount: Mapped[Money]
    sale_status: Mapped[str] = mapped_column(Text)
    max_quantity: Mapped[int] = mapped_column(server_default=text("1"))


class MenuItemOptionGroup(Base):
    __tablename__ = "menu_item_option_groups"
    __table_args__ = (
        _parent("menu_item_id", "menu_items"),
        _parent("option_group_id", "option_groups"),
        UniqueConstraint("store_id", "menu_item_id", "sort_order"),
        CheckConstraint("sort_order >= 0", name="sort_order"),
        Index(None, "store_id", "option_group_id"),
        {"schema": "catalog"},
    )
    store_id: Mapped[UUID] = mapped_column(primary_key=True)
    menu_item_id: Mapped[UUID] = mapped_column(primary_key=True)
    option_group_id: Mapped[UUID] = mapped_column(primary_key=True)
    sort_order: Mapped[int]
