"""주문 이력은 메뉴의 현재 가격과 별도로 보존한다."""

from datetime import date, datetime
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


def _parent(key: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["store_id", key], [f"orders.{table}.store_id", f"orders.{table}.id"], ondelete="RESTRICT"
    )


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("store_id", "id"),
        UniqueConstraint("store_id", "business_date", "order_no", name="order_number_per_day"),
        CheckConstraint("order_no >= 1", name="order_no"),
        CheckConstraint("items_total_amount >= 0 AND total_amount >= 0", name="totals"),
        CheckConstraint("version>=1", name="version"),
        CheckConstraint("status='accepted'", name="status"),
        CheckConstraint("channel='pos'", name="channel"),
        CheckConstraint("created_by_type='user'", name="actor"),
        Index(
            "ledger_by_day", "store_id", "business_date", text("ordered_at DESC"), text("id DESC")
        ),
        {"schema": "orders"},
    )
    id: Mapped[UuidPk]
    store_id: Mapped[UUID] = mapped_column(ForeignKey("access.stores.id", ondelete="RESTRICT"))
    business_date: Mapped[date]
    order_no: Mapped[int]
    status: Mapped[str] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(server_default=text("1"))
    items_total_amount: Mapped[Money]
    total_amount: Mapped[Money]
    created_by_type: Mapped[str] = mapped_column(Text)
    created_by_id: Mapped[UUID]
    ordered_at: Mapped[datetime]
    ordered_at_kst: Mapped[datetime] = kst_of("ordered_at")
    created_at: Mapped[datetime]
    created_at_kst: Mapped[datetime] = kst_of("created_at")
    updated_at: Mapped[datetime]
    updated_at_kst: Mapped[datetime] = kst_of("updated_at")


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        _parent("order_id", "orders"),
        UniqueConstraint("store_id", "id"),
        UniqueConstraint("order_id", "line_no"),
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40 AND name ~ '[^[:space:]]'", name="name_length"
        ),
        CheckConstraint("line_no >= 1", name="line_no"),
        CheckConstraint("quantity BETWEEN 1 AND 99", name="quantity"),
        CheckConstraint(
            "base_price_amount >= 0 AND unit_price_amount >= base_price_amount", name="price"
        ),
        CheckConstraint("line_total_amount = unit_price_amount * quantity", name="line_total"),
        Index(None, "store_id", "menu_item_id"),
        {"schema": "orders"},
    )
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    order_id: Mapped[UUID]
    line_no: Mapped[int]
    menu_item_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(Text)
    base_price_amount: Mapped[Money]
    unit_price_amount: Mapped[Money]
    quantity: Mapped[int]
    line_total_amount: Mapped[Money]


class OrderItemOption(Base):
    __tablename__ = "order_item_options"
    __table_args__ = (
        _parent("order_item_id", "order_items"),
        UniqueConstraint("store_id", "id"),
        UniqueConstraint("order_item_id", "position"),
        UniqueConstraint("order_item_id", "option_id"),
        CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40 AND name ~ '[^[:space:]]'", name="name_length"
        ),
        CheckConstraint(
            "length(option_group_name) BETWEEN 1 AND 40 AND option_group_name ~ '[^[:space:]]'",
            name="option_group_name_length",
        ),
        CheckConstraint("position >= 1 AND quantity BETWEEN 1 AND 10", name="position_quantity"),
        CheckConstraint("price_rule IN ('sum','max')", name="price_rule"),
        CheckConstraint("price_delta_amount >= 0", name="price_delta"),
        {"schema": "orders"},
    )
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    order_item_id: Mapped[UUID]
    position: Mapped[int]
    option_group_id: Mapped[UUID]
    option_group_name: Mapped[str] = mapped_column(Text)
    price_rule: Mapped[str] = mapped_column(Text)
    option_id: Mapped[UUID]
    name: Mapped[str] = mapped_column(Text)
    price_delta_amount: Mapped[Money]
    quantity: Mapped[int]


class OrderAdjustment(Base):
    __tablename__ = "order_adjustments"
    __table_args__ = (
        _parent("order_id", "orders"),
        UniqueConstraint("store_id", "id"),
        UniqueConstraint("order_id", "position"),
        CheckConstraint("position >= 1 AND amount >= 0", name="position_amount"),
        CheckConstraint("char_length(name) BETWEEN 1 AND 40", name="name_length"),
        CheckConstraint(
            "kind IN ('discount','delivery_fee','packaging_fee','other_fee')", name="kind"
        ),
        {"schema": "orders"},
    )
    id: Mapped[UuidPk]
    store_id: Mapped[UUID]
    order_id: Mapped[UUID]
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    amount: Mapped[Money]
