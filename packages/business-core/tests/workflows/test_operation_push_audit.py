"""Check the committed rows in kino_test without adding read access for kino_app."""

from hashlib import sha256

import pytest
from restaurant.workflows.operation_store import StoreTransaction
from sqlalchemy import text

from .test_operation_observation_db import stores as stores
from .test_operation_push import NOW, book_due
from .test_operation_push import connected as connected


def history(engine):
    # Only the test schema owner can see this uncommitted policy. Closing rolls it back.
    with engine.connect() as db:
        assert db.scalar(text("SELECT current_database()")) == "kino_test"
        db.exec_driver_sql(
            "CREATE POLICY test_push_audit ON kino_ops.history FOR SELECT TO CURRENT_USER "
            "USING (operation IN ('push.register','push.ack','push.revoke'))"
        )
        return db.exec_driver_sql(
            "SELECT store_id,actor_id,operation,outcome,key_id FROM kino_ops.history "
            "WHERE operation IN ('push.register','push.ack','push.revoke') ORDER BY id"
        ).all()


@pytest.mark.integration
def test_change_and_audit_commit_once_or_roll_back_together(
    connected, migrator_engine, monkeypatch
):
    service, _, grant, _, _, calls = connected

    def row(action, key):
        digest = sha256(key.encode()).hexdigest()
        return (grant.store, service.ops.user.id, "push." + action, "accepted", digest)

    service.register(grant, "enrol")
    service.register(grant, "enrol")
    book_due(service)
    assert service.poll() == ["confirmed"]
    assert service.acknowledge(calls[0][1], "received") == NOW
    before = [row("register", "enrol"), row("ack", "received")]
    assert history(migrator_engine) == before
    routes = service.routes()
    assert routes

    audit = StoreTransaction.audit

    def fail_after_insert(tx, *args, **kwargs):
        audit(tx, *args, **kwargs)
        raise RuntimeError("injected failure after audit")

    with monkeypatch.context() as patch:
        patch.setattr(StoreTransaction, "audit", fail_after_insert)
        with pytest.raises(RuntimeError, match="injected failure after audit"):
            service.revoke(grant, "off")
    assert [r.consumer for r in service.routes()] == [r.consumer for r in routes]
    assert history(migrator_engine) == before

    service.revoke(grant, "off")
    assert not service.routes()
    assert history(migrator_engine) == [*before, row("revoke", "off")]
