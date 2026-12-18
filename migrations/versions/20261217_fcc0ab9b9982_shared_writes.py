"""공통 멱등 기록, 감사 기록, Outbox, 조기 COMMIT 차단.

Revision ID: fcc0ab9b9982
Revises: a3c5e1f70b24
Create Date: 2026-12-17 08:16:18.771334+00:00

새 테이블은 kino_app에 필요한 권한만 GRANT한다(자동 부여 없음).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "fcc0ab9b9982"
down_revision = "a3c5e1f70b24"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA shared")
    op.execute("GRANT USAGE ON SCHEMA shared TO kino_app")
    op.create_table(
        "audit_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("actor_type", sa.String(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(), nullable=False),
        sa.Column("target_type", sa.String(), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("input_hash", sa.LargeBinary(), nullable=False),
        sa.Column("hash_version", sa.Integer(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "occurred_at_kst",
            sa.DateTime(),
            sa.Computed("occurred_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_entries")),
        schema="shared",
    )
    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("actor_type", sa.String(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("operation", sa.String(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=False),
        sa.Column("input_hash", sa.LargeBinary(), nullable=False),
        sa.Column("hash_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("result_status", sa.Integer(), nullable=True),
        sa.Column(
            "result_body", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True
        ),
        sa.Column("result_version", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at_kst",
            sa.DateTime(),
            sa.Computed("created_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column("succeeded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "succeeded_at_kst",
            sa.DateTime(),
            sa.Computed("succeeded_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=True,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "expires_at_kst",
            sa.DateTime(),
            sa.Computed("expires_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(status = 'retryable' AND succeeded_at IS NULL AND result_status IS NULL "
            "AND result_body IS NULL AND result_version IS NULL) OR (status = "
            "'succeeded' AND succeeded_at IS NOT NULL AND result_status IS NOT NULL AND "
            "result_status BETWEEN 200 AND 299 AND result_version IS NOT NULL AND "
            "result_version > 0 AND result_body IS NOT NULL AND "
            "jsonb_typeof(result_body) = 'object')",
            name=op.f("ck_idempotency_records_outcome"),
        ),
        sa.CheckConstraint(
            "length(idempotency_key) > 0 AND length(input_hash) = 32 AND hash_version > 0",
            name=op.f("ck_idempotency_records_input"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_idempotency_records")),
        sa.UniqueConstraint(
            "store_id",
            "actor_type",
            "actor_id",
            "operation",
            "idempotency_key",
            name="uq_idempotency_scope_key",
        ),
        schema="shared",
    )
    op.create_index(
        "ix_idempotency_expiry",
        "idempotency_records",
        ["store_id", "expires_at", "id"],
        unique=False,
        schema="shared",
    )
    op.create_table(
        "outbox_events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("aggregate_id", sa.Uuid(), nullable=False),
        sa.Column("aggregate_version", sa.Integer(), nullable=False),
        sa.Column("correlation_id", sa.Uuid(), nullable=False),
        sa.Column("causation_id", sa.Uuid(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "occurred_at_kst",
            sa.DateTime(),
            sa.Computed("occurred_at AT TIME ZONE 'Asia/Seoul'", persisted=True),
            nullable=False,
        ),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.CheckConstraint(
            "schema_version > 0 AND aggregate_version > 0", name=op.f("ck_outbox_events_versions")
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_outbox_events")),
        schema="shared",
    )
    # 커밋된 행이 없으므로 WAL과 백업이 필요 없다.
    op.create_table(
        "write_guards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_write_guards")),
        schema="shared",
        prefixes=["UNLOGGED"],
    )
    # COMMIT 시점에 돈다. 공통 쓰기가 기록을 마치고 닫지 않았으면 트랜잭션 전체가 취소된다.
    # 행을 조회하지 않고 설정값만 비교하므로 매장 문맥이 바뀌어도 통과하지 않는다.
    op.execute(
        """
        CREATE FUNCTION shared.require_closed_write() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF current_setting('kino.write_closed', true) IS DISTINCT FROM NEW.id::text THEN
                RAISE EXCEPTION 'commit before the shared write was recorded'
                    USING ERRCODE = 'invalid_transaction_termination';
            END IF;
            RETURN NULL;
        END $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER require_closed_write AFTER INSERT ON shared.write_guards "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "EXECUTE FUNCTION shared.require_closed_write()"
    )
    op.execute("GRANT SELECT, INSERT, DELETE ON shared.write_guards TO kino_app")
    op.execute("GRANT INSERT ON shared.audit_entries, shared.outbox_events TO kino_app")
    op.execute(
        "GRANT SELECT, INSERT, UPDATE (status, result_status, result_body, "
        "result_version, succeeded_at, expires_at) ON shared.idempotency_records TO kino_app"
    )
    store = "store_id = (SELECT public.current_store_id())"
    for table in ("idempotency_records", "audit_entries", "outbox_events", "write_guards"):
        op.execute(f"ALTER TABLE shared.{table} ENABLE ROW LEVEL SECURITY")
        if table in ("idempotency_records", "write_guards"):
            op.execute(
                f"CREATE POLICY store_isolation ON shared.{table} TO kino_app "
                f"USING ({store}) WITH CHECK ({store})"
            )
        else:
            op.execute(
                f"CREATE POLICY store_isolation ON shared.{table} FOR INSERT TO kino_app "
                f"WITH CHECK ({store})"
            )
    for table in ("idempotency_records", "audit_entries"):
        op.execute(
            f"CREATE POLICY own_actor ON shared.{table} AS RESTRICTIVE TO kino_app "
            "USING (actor_type = 'user' AND actor_id = (SELECT public.current_user_id()))"
        )
    op.execute(
        "CREATE POLICY finish_only ON shared.idempotency_records "
        "AS RESTRICTIVE FOR UPDATE TO kino_app "
        "USING (status = 'retryable') WITH CHECK (status = 'succeeded')"
    )


def downgrade() -> None:
    """기록이 남아 있으면 되돌리기를 중단한다. 앱만 이전 버전으로 복구한다."""
    tables = ("audit_entries", "idempotency_records", "outbox_events")
    op.execute(
        "LOCK TABLE shared.audit_entries, shared.idempotency_records, shared.outbox_events "
        "IN ACCESS EXCLUSIVE MODE"
    )
    for name in tables:
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS (SELECT FROM shared.{name})")):
            raise RuntimeError("shared records exist: refusing destructive downgrade")
    op.drop_table("write_guards", schema="shared")
    op.execute("DROP FUNCTION shared.require_closed_write()")
    op.drop_table("outbox_events", schema="shared")
    op.drop_index("ix_idempotency_expiry", table_name="idempotency_records", schema="shared")
    op.drop_table("idempotency_records", schema="shared")
    op.drop_table("audit_entries", schema="shared")
    op.execute("DROP SCHEMA shared")
