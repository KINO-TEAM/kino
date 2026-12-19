"""create_catalog

Revision ID: d8b6821ac353
Revises: fcc0ab9b9982
Create Date: 2026-12-19 13:40:58.536316+00:00

새 테이블은 kino_app에 필요한 권한만 GRANT한다(자동 부여 없음).
"""

import sqlalchemy as sa
from alembic import op

revision = "d8b6821ac353"
down_revision = "fcc0ab9b9982"
branch_labels = None
depends_on = None


# 자식부터 제거한다. 테이블 이름은 이 리비전에서만 정한다.
TABLES = ("menu_item_option_groups", "options", "menu_items", "option_groups", "menu_groups")


def upgrade() -> None:
    op.execute("CREATE SCHEMA catalog")
    op.execute("GRANT USAGE ON SCHEMA catalog TO kino_app")
    op.create_table(
        "menu_groups",
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "updated_at_kst",
            sa.DateTime(),
            sa.Computed("updated_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "char_length(description) <= 200", name=op.f("ck_menu_groups_description_length")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40", name=op.f("ck_menu_groups_name_length")
        ),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_menu_groups_sort_order")),
        sa.CheckConstraint("version > 0", name=op.f("ck_menu_groups_version")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["access.stores.id"],
            name=op.f("fk_menu_groups_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_groups")),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_menu_groups_store_id_id")),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_menu_groups_store_id_sort_order_created_at"),
        "menu_groups",
        ["store_id", "sort_order", "created_at"],
        unique=False,
        schema="catalog",
    )
    op.create_table(
        "option_groups",
        sa.Column("min_select", sa.Integer(), nullable=False),
        sa.Column("max_select", sa.Integer(), nullable=False),
        sa.Column("price_rule", sa.Text(), server_default=sa.text("'sum'"), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "updated_at_kst",
            sa.DateTime(),
            sa.Computed("updated_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint("price_rule IN ('sum','max')", name=op.f("ck_option_groups_price_rule")),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40", name=op.f("ck_option_groups_name_length")
        ),
        sa.CheckConstraint(
            "min_select >= 0 AND max_select >= 1 AND max_select >= min_select",
            name=op.f("ck_option_groups_selection"),
        ),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_option_groups_sort_order")),
        sa.CheckConstraint("version > 0", name=op.f("ck_option_groups_version")),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["access.stores.id"],
            name=op.f("fk_option_groups_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_option_groups")),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_option_groups_store_id_id")),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_option_groups_store_id_sort_order_created_at"),
        "option_groups",
        ["store_id", "sort_order", "created_at"],
        unique=False,
        schema="catalog",
    )
    op.create_table(
        "menu_items",
        sa.Column("menu_group_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price_amount", sa.BigInteger(), nullable=False),
        sa.Column("sale_status", sa.Text(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "updated_at_kst",
            sa.DateTime(),
            sa.Computed("updated_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sale_status IN ('on_sale','sold_out')", name=op.f("ck_menu_items_sale_status")
        ),
        sa.CheckConstraint(
            "char_length(description) <= 200", name=op.f("ck_menu_items_description_length")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40", name=op.f("ck_menu_items_name_length")
        ),
        sa.CheckConstraint("price_amount >= 0", name=op.f("ck_menu_items_price_amount")),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_menu_items_sort_order")),
        sa.CheckConstraint("version > 0", name=op.f("ck_menu_items_version")),
        sa.ForeignKeyConstraint(
            ["store_id", "menu_group_id"],
            ["catalog.menu_groups.store_id", "catalog.menu_groups.id"],
            name=op.f("fk_menu_items_store_id_menu_group_id_menu_groups"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id"],
            ["access.stores.id"],
            name=op.f("fk_menu_items_store_id_stores"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_menu_items")),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_menu_items_store_id_id")),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_menu_items_store_id_menu_group_id"),
        "menu_items",
        ["store_id", "menu_group_id"],
        unique=False,
        schema="catalog",
    )
    op.create_index(
        op.f("ix_menu_items_store_id_sort_order_created_at"),
        "menu_items",
        ["store_id", "sort_order", "created_at"],
        unique=False,
        schema="catalog",
    )
    op.create_table(
        "options",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("option_group_id", sa.Uuid(), nullable=False),
        sa.Column("price_delta_amount", sa.BigInteger(), nullable=False),
        sa.Column("sale_status", sa.Text(), nullable=False),
        sa.Column("max_quantity", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column(
            "updated_at_kst",
            sa.DateTime(),
            sa.Computed("updated_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "sale_status IN ('on_sale','sold_out')", name=op.f("ck_options_sale_status")
        ),
        sa.CheckConstraint(
            "char_length(name) BETWEEN 1 AND 40", name=op.f("ck_options_name_length")
        ),
        sa.CheckConstraint("max_quantity BETWEEN 1 AND 10", name=op.f("ck_options_max_quantity")),
        sa.CheckConstraint("price_delta_amount >= 0", name=op.f("ck_options_price_delta_amount")),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_options_sort_order")),
        sa.ForeignKeyConstraint(
            ["store_id", "option_group_id"],
            ["catalog.option_groups.store_id", "catalog.option_groups.id"],
            name=op.f("fk_options_store_id_option_group_id_option_groups"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_options")),
        sa.UniqueConstraint(
            "option_group_id", "sort_order", name=op.f("uq_options_option_group_id_sort_order")
        ),
        sa.UniqueConstraint("store_id", "id", name=op.f("uq_options_store_id_id")),
        schema="catalog",
    )
    op.create_table(
        "menu_item_option_groups",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("menu_item_id", sa.Uuid(), nullable=False),
        sa.Column("option_group_id", sa.Uuid(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint("sort_order >= 0", name=op.f("ck_menu_item_option_groups_sort_order")),
        sa.ForeignKeyConstraint(
            ["store_id", "menu_item_id"],
            ["catalog.menu_items.store_id", "catalog.menu_items.id"],
            name=op.f("fk_menu_item_option_groups_store_id_menu_item_id_menu_items"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["store_id", "option_group_id"],
            ["catalog.option_groups.store_id", "catalog.option_groups.id"],
            name=op.f("fk_menu_item_option_groups_store_id_option_group_id_option_groups"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint(
            "store_id", "menu_item_id", "option_group_id", name=op.f("pk_menu_item_option_groups")
        ),
        sa.UniqueConstraint(
            "store_id",
            "menu_item_id",
            "sort_order",
            name=op.f("uq_menu_item_option_groups_store_id_menu_item_id_sort_order"),
        ),
        schema="catalog",
    )
    op.create_index(
        op.f("ix_menu_item_option_groups_store_id_option_group_id"),
        "menu_item_option_groups",
        ["store_id", "option_group_id"],
        unique=False,
        schema="catalog",
    )

    for table in TABLES:
        op.execute(f"ALTER TABLE catalog.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY store_isolation ON catalog.{table} TO kino_app"
            " USING (store_id = (SELECT public.current_store_id()))"
            " WITH CHECK (store_id = (SELECT public.current_store_id()))"
        )
        op.execute(f"GRANT SELECT, INSERT ON catalog.{table} TO kino_app")


def downgrade() -> None:
    """기존 메뉴가 하나라도 있으면 DDL을 실행하지 않는다."""
    tables = ", ".join(f"catalog.{table}" for table in TABLES)
    op.execute(f"LOCK TABLE {tables} IN ACCESS EXCLUSIVE MODE")
    for table in TABLES:
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT FROM catalog.{table})")):
            raise RuntimeError("catalog records exist: refusing destructive downgrade")
    for table in TABLES:
        op.drop_table(table, schema="catalog")
    op.execute("DROP SCHEMA catalog")
