"""Install the isolated operational journal only on an explicitly selected database."""

from hashlib import sha256
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "f253d970ae01"
down_revision = None
branch_labels = None
depends_on = None

DDL_SHA256 = "b101c7fcc34a76c5742311fde7b987b50a2f316548534399615c7a7f64328e9a"
TABLES = ("attempts", "signals", "history", "commands", "entries", "changes")


def upgrade():
    ddl = (Path(__file__).resolve().parents[2] / "store_operations.sql").read_bytes()
    if sha256(ddl).hexdigest() != DDL_SHA256:
        raise RuntimeError("Store journal revision source changed")
    # Existing unversioned schemas are never silently adopted or replaced.
    op.get_bind().execute(text(ddl.decode("utf-8")))
    op.execute(
        "CREATE VIEW kino_ops.schema_revision AS SELECT version_num FROM public.kino_ops_revision"
    )
    op.execute("GRANT SELECT ON kino_ops.schema_revision TO kino_app")


def downgrade():
    # PostgreSQL validates the CHECK against *all* rows, including those hidden by
    # FORCE RLS from the migration role. The exclusive locks last until commit.
    for table in TABLES:
        # Suppress the database's DETAIL containing the first offending row.
        op.execute(f"""
            DO $guard$
            BEGIN
                ALTER TABLE kino_ops.{table} ADD CONSTRAINT empty_only CHECK (false);
            EXCEPTION WHEN check_violation THEN
                RAISE EXCEPTION 'Store journal is not empty' USING ERRCODE='23514';
            END
            $guard$
        """)
    op.execute("DROP VIEW kino_ops.schema_revision")
    for table in TABLES:
        op.execute(f"DROP TABLE kino_ops.{table}")
    op.execute("DROP SCHEMA kino_ops RESTRICT")
