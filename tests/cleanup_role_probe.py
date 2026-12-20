"""BASE-07 local rehearsal, explicitly selected by path outside ordinary pytest discovery.

Use a fresh isolated kino_test from ./kino db test. Provision a dedicated login named
kino_probe_<32 lowercase hex digits>, CONNECT to kino_test only, no membership and no
object privileges. Pass its name and ephemeral password as KINO_PROBE_ROLE and
KINO_PROBE_PASSWORD in the local test environment. Select this file with
pytest -q -m integration tests/cleanup_role_probe.py. Drop that login after the checks.
No admin credentials enter pytest. The normal application DELETE test runs in CI.
"""

import os
import re
from datetime import timedelta
from uuid import uuid4

import pytest
from restaurant.shared.db import create_db_engine
from restaurant.shared.db.cleanup import prune_expired
from restaurant.shared.db.local_only import require_local_connection
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.integration
TABLE = "shared.idempotency_records"


def test_worker_can_only_prune_expired_records_of_one_fixture_store(
    migrated_database, migrator_engine
):
    role = os.environ["KINO_PROBE_ROLE"]
    if not re.fullmatch("kino_probe_[0-9a-f]{32}", role):
        raise ValueError("expected a dedicated test role")
    allowed, other = uuid4(), uuid4()
    worker = create_db_engine(
        migrated_database.url.set(username=role, password=os.environ["KINO_PROBE_PASSWORD"])
    )
    policy = f"probe_{allowed.hex}"
    prepared = False
    try:
        with worker.connect() as conn:
            require_local_connection(conn)
            assert conn.execute(
                text(
                    "SELECT current_database(),rolname,rolsuper,rolbypassrls,rolcreaterole,"
                    "rolcreatedb,rolreplication,has_schema_privilege('shared','USAGE'),"
                    "EXISTS (SELECT FROM pg_auth_members WHERE member=r.oid OR roleid=r.oid) "
                    "FROM pg_roles r WHERE rolname=current_user"
                )
            ).one() == ("kino_test", role, False, False, False, False, False, False, False)
        with migrator_engine.begin() as db:
            require_local_connection(db)
            assert db.scalar(text("SELECT current_database()")) == "kino_test"
            now = db.scalar(text("SELECT now()"))
            db.execute(text(f"GRANT USAGE ON SCHEMA shared TO {role}"))
            db.execute(text(f"GRANT SELECT,DELETE,UPDATE(expires_at) ON {TABLE} TO {role}"))
            for store, expires in (
                (allowed, now),
                (allowed, now + timedelta(days=1)),
                (other, now),
            ):
                db.execute(
                    text(
                        f"INSERT INTO {TABLE} (id,store_id,actor_type,actor_id,"
                        "operation,idempotency_key,"
                        "input_hash,hash_version,status,created_at,expires_at) VALUES "
                        "(:id,:store,'user',:actor,'probe.create',:key,:digest,1,'retryable',:created,:expires)"
                    ),
                    dict(
                        id=uuid4(),
                        store=store,
                        actor=uuid4(),
                        key=uuid4().hex,
                        digest=bytes(32),
                        created=now - timedelta(days=92),
                        expires=expires,
                    ),
                )
        prepared = True
        with Session(worker) as session:
            assert session.scalar(text("SELECT row_security_active('shared.idempotency_records')"))
            with pytest.raises(RuntimeError, match="policy"):
                prune_expired(session, allowed, clock=lambda: now)
        with migrator_engine.begin() as db:
            # Scope comes from the fixture, never from the worker's request or session variables.
            db.execute(
                text(
                    f"CREATE POLICY {policy} ON {TABLE} TO {role} "
                    f"USING(store_id='{allowed}' AND expires_at<=now()) WITH CHECK(false)"
                )
            )
        with Session(worker) as session, session.begin():
            assert session.scalar(text(f"SELECT count(*) FROM {TABLE}")) == 1
            assert not session.scalar(
                text(f"SELECT has_table_privilege(current_user,'{TABLE}','INSERT,UPDATE,TRUNCATE')")
            )
            assert not session.scalar(
                text(
                    "SELECT has_table_privilege(current_user,"
                    "'shared.audit_entries','SELECT,DELETE')"
                )
            )
            with pytest.raises(DBAPIError) as denied, session.begin_nested():
                session.execute(text(f"UPDATE {TABLE} SET expires_at=now()"))
            assert denied.value.orig.sqlstate == "42501"
            assert prune_expired(session, other, clock=lambda: now) == 0
            assert (
                prune_expired(session, allowed, clock=lambda: now - timedelta(microseconds=1)) == 0
            )
            assert prune_expired(session, allowed, clock=lambda: now) == 1
            assert prune_expired(session, allowed, clock=lambda: now + timedelta(days=2)) == 0
        with migrator_engine.connect() as db:
            rows = db.execute(
                text(f"SELECT store_id,expires_at FROM {TABLE} WHERE store_id IN (:a,:b)"),
                {"a": allowed, "b": other},
            ).all()
            assert sorted(rows) == sorted([(other, now), (allowed, now + timedelta(days=1))])
    finally:
        worker.dispose()
        if prepared:
            with migrator_engine.begin() as db:
                db.execute(text(f"DROP POLICY IF EXISTS {policy} ON {TABLE}"))
                db.execute(
                    text(f"DELETE FROM {TABLE} WHERE store_id IN (:a,:b)"),
                    {"a": allowed, "b": other},
                )
                db.execute(text(f"REVOKE SELECT,DELETE,UPDATE(expires_at) ON {TABLE} FROM {role}"))
                db.execute(text(f"REVOKE USAGE ON SCHEMA shared FROM {role}"))
