"""Fail closed before accepting traffic for the optional operations schema."""

from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

REVISION = "f253d970ae01"
_COLUMNS = {
    "entries": "store_id kind ref value due_at on_board",
    "commands": "store_id actor_id operation key_id request result",
    "history": "id store_id actor_id operation key_id outcome recorded_at",
    "changes": "id store_id actor_id kind ref snapshot recorded_at",
    "signals": "store_id signal_id topic entity version created_at retired",
    "attempts": "store_id signal_id consumer token state attempts due_at",
}
_UPDATES = {
    "entries": {"value", "due_at", "on_board"},
    "commands": {"result"},
    "signals": {"retired"},
    "attempts": {"token", "state", "attempts", "due_at"},
}
_POLICY = "(store_id = ( SELECT current_store_id() AS current_store_id))"

_TABLES = text("""
SELECT c.relname AS name, c.relrowsecurity AND c.relforcerowsecurity AS protected,
       pg_get_expr(p.polqual,c.oid) AS predicate, pg_get_expr(p.polwithcheck,c.oid) AS guard,
       p.polname = 'store_boundary' AND p.polcmd = '*' AND p.polpermissive AND
           p.polroles = ARRAY['kino_app'::regrole::oid] AS correct_role,
       has_table_privilege(c.oid,'INSERT') AS can_add,
       has_table_privilege(c.oid,'DELETE,TRUNCATE,TRIGGER') AS excessive,
       array_agg(a.attname ORDER BY a.attnum) AS columns,
       array_agg(a.attname) FILTER (WHERE has_column_privilege(c.oid,a.attnum,'UPDATE')) AS edits,
       bool_and(has_column_privilege(c.oid,a.attnum,'SELECT')) AS full_read,
       bool_or(has_column_privilege(c.oid,a.attnum,'SELECT')) AS any_read
FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
JOIN pg_catalog.pg_policy p ON p.polrelid=c.oid
JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid AND a.attnum>0 AND NOT a.attisdropped
WHERE n.nspname='kino_ops' AND c.relkind='r'
    AND c.relowner='kino_migrator'::regrole
GROUP BY c.oid,n.oid,p.oid
""")


def _ready(db):
    if not db.scalar(
        text("""
        SELECT current_user='kino_app' AND session_user='kino_app' AND NOT rolsuper
        AND NOT rolbypassrls AND NOT rolcreaterole
        AND NOT pg_has_role('kino_migrator','MEMBER')
        AND NOT has_schema_privilege('kino_ops','CREATE')
        AND NOT has_any_column_privilege('kino_ops.schema_revision', 'UPDATE,INSERT')
        AND NOT has_table_privilege('kino_ops.schema_revision', 'DELETE')
        AND NOT has_any_column_privilege('public.kino_ops_revision', 'UPDATE,INSERT')
        AND NOT has_table_privilege('public.kino_ops_revision', 'DELETE,TRUNCATE')
        FROM pg_catalog.pg_roles WHERE rolname=current_user
    """)
    ):
        return False
    if db.scalars(text("SELECT version_num FROM kino_ops.schema_revision")).all() != [REVISION]:
        return False
    rows = db.execute(_TABLES).all()
    if len(rows) != len(_COLUMNS) or {row.name for row in rows} != _COLUMNS.keys():
        return False
    for row in rows:
        if not (
            row.protected
            and row.correct_role
            and row.predicate == row.guard == _POLICY
            and row.can_add
            and not row.excessive
            and row.columns == _COLUMNS[row.name].split()
            and set(row.edits or []) == _UPDATES.get(row.name, set())
            and (row.full_read if row.name in _UPDATES else not row.any_read)
        ):
            return False
    return True


def require_store_schema(connection: Connection) -> None:
    """Use a fresh Core application connection before mounting the store worker."""
    try:
        if _ready(connection):
            return
    except SQLAlchemyError:
        pass
    raise RuntimeError("Store operations schema or runtime permissions are not ready")
