"""create_order_snapshots

Revision ID: 42c716727c9d
Revises: d8b6821ac353
Create Date: 2026-12-19 15:58:41.395393+00:00

새 테이블은 kino_app에 필요한 권한만 GRANT한다(자동 부여 없음).
"""

import sqlalchemy as sa
from alembic import op

revision = "42c716727c9d"
down_revision = "d8b6821ac353"
branch_labels = None
depends_on = None


TABLES = ("order_item_options", "order_adjustments", "order_items", "orders")


def upgrade() -> None:
    op.execute("CREATE SCHEMA orders")
    op.execute("GRANT USAGE ON SCHEMA orders TO kino_app")
    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_date", sa.Date(), nullable=False),
        sa.Column("order_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("items_total_amount", sa.BigInteger(), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        sa.Column("created_by_type", sa.Text(), nullable=False),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("ordered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "ordered_at_kst",
            sa.DateTime(),
            sa.Computed("ordered_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at_kst",
            sa.DateTime(),
            sa.Computed("updated_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint("channel='pos'", name=op.f("ck_orders_channel")),
        sa.CheckConstraint("created_by_type='user'", name=op.f("ck_orders_actor")),
        sa.CheckConstraint("status='accepted'", name=op.f("ck_orders_status")),
        sa.CheckConstraint(
            "items_total_amount >= 0 AND total_amount >= 0", name=op.f("ck_orders_totals")
        ),
        sa.CheckConstraint("order_no >= 1", name=op.f("ck_orders_order_no")),
        sa.CheckConstraint("version>=1", name=op.f("ck_orders_version")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["access.stores.id"],
            name=op.f("fk_orders_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint("store_id", "business_date", "order_no", name="order_number_per_day"),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_orders_store_id_id")),
        schema="orders",
    )
    op.create_index(
        "ledger_by_day",
        "orders",
        [
            "store_id",
            "business_date",
            sa.literal_column("ordered_at DESC"),
            sa.literal_column("id DESC"),
        ],
        unique=False,
        schema="orders",
    )
    op.create_table(
        "order_adjustments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('discount','delivery_fee','packaging_fee','other_fee')",
            name=op.f("ck_order_adjustments_kind"),
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40", name=op.f("ck_order_adjustments_name_length")
        ),
        sa.CheckConstraint(
            "position >= 1 AND amount >= 0", name=op.f("ck_order_adjustments_position_amount")
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "order_id"],
            ["orders.orders.store_id", "orders.orders.id"],
            name=op.f("fk_order_adjustments_store_id_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_adjustments")),
        sa.UniqueConstraint(
            "order_id", "position", name=op.f("uq_order_adjustments_order_id_position")
        ),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_order_adjustments_store_id_id")),
        schema="orders",
    )
    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("base_price_amount", sa.BigInteger(), nullable=False),
        sa.Column("unit_price_amount", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_amount", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "base_price_amount >= 0 AND unit_price_amount >= base_price_amount",
            name=op.f("ck_order_items_price"),
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40 AND name ~ '[^[:space:]]'",
            name=op.f("ck_order_items_name_length"),
        ),
        sa.CheckConstraint("line_no >= 1", name=op.f("ck_order_items_line_no")),
        sa.CheckConstraint(
            "line_total_amount = unit_price_amount * quantity",
            name=op.f("ck_order_items_line_total"),
        ),
        sa.CheckConstraint("quantity BETWEEN 1 AND 99", name=op.f("ck_order_items_quantity")),
        sa.ForeignKeyConstraint(
            ["store_id", "order_id"],
            ["orders.orders.store_id", "orders.orders.id"],
            name=op.f("fk_order_items_store_id_order_id_orders"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
        sa.UniqueConstraint("order_id", "line_no", name=op.f("uq_order_items_order_id_line_no")),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_order_items_store_id_id")),
        schema="orders",
    )
    op.create_index(
        op.f("ix_order_items_store_id_menu_item_id"),
        "order_items",
        ["store_id", "menu_item_id"],
        unique=False,
        schema="orders",
    )
    op.create_table(
        "order_item_options",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("order_item_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("option_group_id", sa.Uuid(), nullable=False),
        sa.Column("option_group_name", sa.Text(), nullable=False),
        sa.Column("price_rule", sa.Text(), nullable=False),
        sa.Column("option_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("price_delta_amount", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "price_rule IN ('sum','max')", name=op.f("ck_order_item_options_price_rule")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40 AND name ~ '[^[:space:]]'",
            name=op.f("ck_order_item_options_name_length"),
        ),
        sa.CheckConstraint(
            "length(option_group_name) BETWEEN 1 AND 40 AND option_group_name ~ '[^[:space:]]'",
            name=op.f("ck_order_item_options_option_group_name_length"),
        ),
        sa.CheckConstraint(
            "position >= 1 AND quantity BETWEEN 1 AND 10",
            name=op.f("ck_order_item_options_position_quantity"),
        ),
        sa.CheckConstraint(
            "price_delta_amount >= 0", name=op.f("ck_order_item_options_price_delta")
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "order_item_id"],
            ["orders.order_items.store_id", "orders.order_items.id"],
            name=op.f("fk_order_item_options_store_id_order_item_id_order_items"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_item_options")),
        sa.UniqueConstraint(
            "order_item_id", "option_id", name=op.f("uq_order_item_options_order_item_id_option_id")
        ),
        sa.UniqueConstraint(
            "order_item_id", "position", name=op.f("uq_order_item_options_order_item_id_position")
        ),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_order_item_options_store_id_id")),
        schema="orders",
    )

    for table in TABLES:
        op.execute(f"ALTER TABLE orders.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY store_isolation ON orders.{table} TO kino_app"
            " USING (store_id = (SELECT public.current_store_id()))"
            " WITH CHECK (store_id = (SELECT public.current_store_id()))"
        )
        op.execute(f"GRANT SELECT, INSERT ON orders.{table} TO kino_app")


def downgrade() -> None:
    """기존 주문이 하나라도 있으면 DDL을 실행하지 않는다."""
    tables = ", ".join(f"orders.{table}" for table in TABLES)
    op.execute(f"LOCK TABLE {tables} IN ACCESS EXCLUSIVE MODE")
    for table in TABLES:
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT FROM orders.{table})")):
            raise RuntimeError("orders records exist: refusing destructive downgrade")
    for table in TABLES:
        op.drop_table(table, schema="orders")
    op.execute("DROP SCHEMA orders")
