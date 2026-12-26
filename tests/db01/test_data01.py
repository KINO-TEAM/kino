"""DATA-01: actual creation path plus a disposable candidate revision/collection schema."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from restaurant.shared.db import UnitOfWork, create_db_engine, create_session_factory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.db01.domain_replay import (
    KeyInProgress,
    Placed,
    Stale,
    collect,
    current,
    edit,
    order_pair,
    place,
    scoped,
)

pytestmark = pytest.mark.integration


@pytest.fixture
def replay_engine(migrated_database):
    # Concurrent sessions and disconnects must not change the suite's shared pool.
    engine = create_db_engine(migrated_database.url)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def pair(migrator_engine, replay_engine):
    uow = UnitOfWork(create_session_factory(replay_engine))
    with order_pair(migrator_engine, uow) as result:
        yield result


def test_reconnect_after_lost_ack_preserves_original_and_latest(
    pair, replay_engine, migrator_engine
):
    a, b = pair
    assert a.number == b.number
    with scoped(replay_engine, a) as db:
        edit(db, a, key=uuid4(), expected=1, qty=1)
        collect(db, a, key=uuid4(), expected=2, amount=5000)
        original_pid = db.scalar(text("SELECT pg_backend_pid()"))
    replay_engine.dispose()
    receipt = place(a.service, a.item)
    assert receipt.replayed and receipt.body == a.original
    with scoped(replay_engine, a) as db:
        assert db.scalar(text("SELECT pg_backend_pid()")) != original_pid
        assert current(db, a) == (2, 1, 20900, 20900, 5000, 1)
        assert current(db, b) is None
        assert db.execute(text("SELECT version,total_amount FROM orders.orders")).one() == (
            1,
            41800,
        )
    with scoped(replay_engine, b) as db:
        assert current(db, b) == (1, 2, 20900, 41800, 0, 0)
        assert current(db, a) is None
    with migrator_engine.connect() as db:
        assert db.execute(
            text(
                "SELECT aggregate_version FROM shared.outbox_events "
                "WHERE store_id=:s AND aggregate_id=:o AND type='orders.order.placed'"
            ),
            dict(s=a.store, o=a.id),
        ).scalars().all() == [1]


def test_concurrent_edits_commit_exactly_one_version(pair, replay_engine):
    a, _ = pair
    ready = Barrier(2, timeout=10)

    def attempt():
        try:
            with scoped(replay_engine, a) as db:
                ready.wait()
                edit(db, a, key=uuid4(), expected=1, qty=1)
        except Stale:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: attempt(), range(2))) == [False, True]
    with scoped(replay_engine, a) as db:
        assert current(db, a) == (2, 1, 20900, 20900, 0, 1)


def test_rollback_removes_delta_ledger_and_event(pair, replay_engine):
    a, _ = pair
    with pytest.raises(IntegrityError) as exc:
        with scoped(replay_engine, a) as db:
            edit(db, a, key=uuid4(), expected=1, qty=1)
            collect(db, a, key=uuid4(), expected=2, amount=4000)
            with scoped(replay_engine, a) as reader:
                assert current(reader, a) == (1, 2, 20900, 41800, 0, 0)
            collect(db, a, key=uuid4(), expected=2, amount=-1)
    assert exc.value.orig.sqlstate == "23514"
    with scoped(replay_engine, a) as db:
        assert current(db, a) == (1, 2, 20900, 41800, 0, 0)
        assert db.scalar(text("SELECT count(*) FROM data01.outbox")) == 0
        assert db.scalar(text("SELECT count(*) FROM data01.entries")) == 0


def test_stale_collection_and_cross_store_write_are_rejected(pair, replay_engine):
    a, b = pair
    with scoped(replay_engine, a) as db:
        edit(db, a, key=uuid4(), expected=1, qty=1)
    with pytest.raises(Stale), scoped(replay_engine, a) as db:
        collect(db, a, key=uuid4(), expected=1, amount=41800)
    with pytest.raises(DBAPIError) as exc, scoped(replay_engine, b) as db:
        db.execute(
            text(
                "INSERT INTO data01.entries"
                "(store_id,order_id,revision,amount,actor_id,request_key) "
                "VALUES (:s,:o,2,1000,gen_random_uuid(),gen_random_uuid())"
            ),
            dict(s=a.store, o=a.id),
        )
    assert exc.value.orig.sqlstate == "42501"
    with scoped(replay_engine, a) as db:
        assert current(db, a) == (2, 1, 20900, 20900, 0, 1)
    with scoped(replay_engine, b) as db:
        assert current(db, b) == (1, 2, 20900, 41800, 0, 0)
        assert db.scalar(text("SELECT count(*) FROM data01.revisions")) == 0
    # A pooled connection with no store selected must also see no rows.
    with replay_engine.connect() as db:
        assert db.scalar(text("SELECT count(*) FROM data01.revisions")) == 0


def test_edit_and_collection_replay_after_disconnect(pair, replay_engine):
    a, _ = pair
    edit_key, payment_key = uuid4(), uuid4()
    with scoped(replay_engine, a) as db:
        revision = edit(db, a, key=edit_key, expected=1, qty=1)
        first = collect(db, a, key=payment_key, expected=2, amount=5000)
    replay_engine.dispose()
    with scoped(replay_engine, a) as db:
        assert collect(db, a, key=payment_key, expected=2, amount=5000) == first
        assert edit(db, a, key=edit_key, expected=1, qty=1) == revision == 2
        assert current(db, a) == (2, 1, 20900, 20900, 5000, 1)
    with pytest.raises(ValueError, match="Key reused"), scoped(replay_engine, a) as db:
        collect(db, a, key=payment_key, expected=2, amount=4000)
    with pytest.raises(ValueError, match="Key reused"), scoped(replay_engine, a) as db:
        edit(db, a, key=edit_key, expected=1, qty=2)
    with scoped(replay_engine, a) as db:
        assert current(db, a) == (2, 1, 20900, 20900, 5000, 1)
        assert collect(db, a, key=uuid4(), expected=2, amount=5000) != first
        assert current(db, a) == (2, 1, 20900, 20900, 10000, 1)


@pytest.mark.parametrize("operation", ["edit", "collect"])
@pytest.mark.parametrize("other_order", [False, True])
def test_in_flight_key_conflicts_even_for_another_order(
    pair, replay_engine, operation, other_order
):
    a, _ = pair
    target = a
    if other_order:
        second = place(a.service, a.item, key="another-order")
        target = Placed(a.service, a.item, second.body)
        assert target.id != a.id
    key = uuid4()

    def attempt(db, order):
        if operation == "edit":
            return edit(db, order, key=key, expected=1, qty=1)
        return collect(db, order, key=key, expected=1, amount=5000)

    # Keep transaction one open while the other independent connection tries the key.
    with scoped(replay_engine, a) as first:
        result = attempt(first, a)
        with pytest.raises(KeyInProgress), scoped(replay_engine, target) as db:
            attempt(db, target)
    with scoped(replay_engine, a) as db:
        assert attempt(db, a) == result
        assert current(db, a)[4:] == ((0, 1) if operation == "edit" else (5000, 0))
    if other_order:
        with pytest.raises(ValueError, match="Key reused"), scoped(replay_engine, target) as db:
            attempt(db, target)
        with scoped(replay_engine, target) as db:
            assert current(db, target) == (1, 2, 25000, 50000, 0, 0)


def test_rehearsal_only_direct_collection_and_limits(pair, replay_engine):
    a, _ = pair
    with scoped(replay_engine, a) as db:
        collect(db, a, key=uuid4(), expected=1, amount=5000)
    with pytest.raises(ValueError, match="unpaid"), scoped(replay_engine, a) as db:
        edit(db, a, key=uuid4(), expected=1, qty=1)
    with pytest.raises(ValueError, match="Exceeds"), scoped(replay_engine, a) as db:
        collect(db, a, key=uuid4(), expected=1, amount=36801)
    with scoped(replay_engine, a) as db:
        collect(db, a, key=uuid4(), expected=1, amount=36800)
        assert current(db, a) == (1, 2, 20900, 41800, 41800, 0)


@pytest.mark.parametrize("qty", [0, 2, 3])
def test_rehearsal_only_requires_a_positive_decrease(pair, replay_engine, qty):
    a, _ = pair
    with pytest.raises(ValueError, match="decrease"), scoped(replay_engine, a) as db:
        edit(db, a, key=uuid4(), expected=1, qty=qty)
    with scoped(replay_engine, a) as db:
        assert current(db, a) == (1, 2, 20900, 41800, 0, 0)
