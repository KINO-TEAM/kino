from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected
from restaurant.workflows.rehearsal import execute

from fixtures.atomic import Store


@dataclass(frozen=True)
class Command:
    store: UUID


def test_rejected_transition_rolls_back_rows_and_events_but_binds_key_and_audit():
    store, actor = UUID(int=1), UUID(int=2)
    db = Store({(store, actor)}, datetime(2026, 1, 1, tzinfo=UTC))
    command = Command(store)

    def reject(tx, cmd):
        tx.save(cmd.store, "example", actor, cmd)
        tx.enqueue(cmd)
        raise BusinessRejected("DECLINED")

    with pytest.raises(BusinessRejected, match="DECLINED"):
        execute(db.session(store, actor), "sim.example", command, "one", reject)
    assert not db.rows and not db.events
    assert db.keys == {(store, actor, "sim.example", "one"): (command, None)}
    assert db.audit == [(store, actor, "sim.example", "DECLINED", db.now)]
