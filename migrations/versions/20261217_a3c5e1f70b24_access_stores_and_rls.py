"""access 스키마: 매장·사용자·소속과 매장 격리(RLS).

Revision ID: a3c5e1f70b24
Revises: 6ef67926d6ac
Create Date: 2026-12-17

public.current_store_id()와 public.current_user_id()는 모든 모듈의 policy가 함께 쓴다(ADR-008).
"""

import sqlalchemy as sa
from alembic import op

revision = "a3c5e1f70b24"
down_revision = "6ef67926d6ac"
branch_labels = None
depends_on = None


def created_at_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
    ]


def upgrade() -> None:
    for name in ("store_id", "user_id"):
        # 설정한 적 없으면 NULL, 트랜잭션이 끝난 연결에서는 ''이다. 둘 다 NULL로 만들어
        # 어떤 행과도 같지 않게 한다. UUID가 아닌 값은 오류가 나서 열리지 않는다.
        op.execute(
            f"CREATE FUNCTION public.current_{name}() RETURNS uuid"
            " LANGUAGE sql STABLE PARALLEL SAFE"
            f" RETURN nullif(current_setting('kino.{name}', true), '')::uuid"
        )
        op.execute(f"REVOKE ALL ON FUNCTION public.current_{name}() FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION public.current_{name}() TO kino_app")

    op.execute("CREATE SCHEMA access")
    op.create_table(
        "stores",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "business_day_cutoff",
            sa.Time(),
            server_default=sa.text("'05:00'"),
            nullable=False,
            comment="영업일 마감 시각(Asia/Seoul HH:MM). 이 시각 전의 주문은 전날 영업일이다.",
        ),
        *created_at_columns(),
        sa.CheckConstraint(
            "extract(second FROM business_day_cutoff) = 0 AND business_day_cutoff < '24:00'",
            name=op.f("ck_stores_business_day_cutoff_minute"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stores")),
        schema="access",
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(), nullable=False),
        *created_at_columns(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        schema="access",
    )
    op.create_table(
        "memberships",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        *created_at_columns(),
        sa.CheckConstraint("role IN ('owner', 'staff')", name=op.f("ck_memberships_role")),
        sa.ForeignKeyConstraint(
            ["store_id"], ["access.stores.id"], name=op.f("fk_memberships_store_id_stores")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["access.users.id"], name=op.f("fk_memberships_user_id_users")
        ),
        sa.PrimaryKeyConstraint("store_id", "user_id", name=op.f("pk_memberships")),
        schema="access",
    )

    # users에는 앱 권한을 주지 않는다. 아직 읽는 기능이 없다.
    op.execute("GRANT USAGE ON SCHEMA access TO kino_app")
    op.execute("GRANT SELECT ON access.stores, access.memberships TO kino_app")
    for table in ("stores", "users", "memberships"):
        op.execute(f"ALTER TABLE access.{table} ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY store_isolation ON access.stores FOR SELECT"
        " USING (id = (SELECT public.current_store_id()))"
    )
    op.execute(
        "CREATE POLICY own_memberships ON access.memberships FOR SELECT"
        " USING (user_id = (SELECT public.current_user_id()))"
    )


def downgrade() -> None:
    """모든 매장·사용자·소속이 지워진다. 다시 upgrade하면 빈 테이블만 생긴다.

    데이터는 미리 만든 백업으로만 복구할 수 있다(packages/business-core/README.md).
    """
    for table in ("memberships", "users", "stores"):
        op.drop_table(table, schema="access")
    op.execute("DROP SCHEMA access")
    op.execute("DROP FUNCTION public.current_store_id(), public.current_user_id()")
