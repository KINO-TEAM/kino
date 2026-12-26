from dataclasses import replace
from datetime import UTC, date, datetime
from uuid import UUID

import pytest
from restaurant.integrations.public import links
from restaurant.shared.idempotency import BusinessRejected, KeyReused

from fixtures.atomic import Store

A, B, USER, ORDER, OTHER, SHOP = (UUID(int=n) for n in range(1, 7))
source = links.Source(A, "baemin", "42", SHOP, date(2026, 1, 1))
row = links.Link(source, ORDER, 2)


def make(*rows):
    return Store({(A, USER), (B, USER)}, datetime(2026, 1, 1, tzinfo=UTC), confirmed=rows)


def test_store_scoped_restart_reprint_and_replay_do_not_create_another_ticket():
    db = make(row, replace(row, source=replace(source, store=B)))
    for store in (A, B):
        session = db.session(store, USER)
        key = replace(source, store=store)
        assert links.receive(session, key, 2, "event").order == ORDER
        with pytest.raises(PermissionError):
            links.receive(db.session(B if store == A else A, USER), key, 2, "event")
        with pytest.raises(KeyReused):
            links.receive(session, key, 2, "event", reprint=True)
    assert len(db.events) == 2
    restored = make(*db.settings["confirmed"])
    restored.rows, restored.keys = db.rows.copy(), db.keys.copy()
    for store in (A, B):
        s = restored.session(store, USER)
        key = replace(source, store=store)
        for event, reprint in [("event", False), ("again", False), ("paper", True)]:
            assert links.receive(s, key, 2, event, reprint=reprint).order == ORDER
        assert links.resolve(s, key).order == ORDER
    assert restored.events == []


@pytest.mark.parametrize(
    "change", [{"channel": "yogiyo"}, {"day": date(2026, 1, 2)}, {"shop": UUID(int=90)}]
)
def test_number_reuse_requires_verified_scope(change):
    other = replace(source, **change)
    db = make(row, links.Link(other, OTHER, 2))
    a = db.session(A, USER)
    assert links.receive(a, source, 2, "one").order == ORDER
    assert links.receive(a, other, 2, "two").order == OTHER
    assert len(db.events) == 2


def test_missing_conflicting_and_stale_candidates_are_never_guessed():
    db = make()
    a = db.session(A, USER)
    for candidates in [
        (),
        (row, replace(row, order=OTHER)),
        (row, replace(row, source=replace(source, channel="ddangyo"))),
    ]:
        db.settings["confirmed"] = candidates
        with pytest.raises(BusinessRejected):
            links.receive(a, source, 2, "same")
    db.settings["confirmed"] = (row,)
    with pytest.raises(BusinessRejected):
        links.receive(a, source, 2, "paper", reprint=True)
    for version in (1, 3):
        with pytest.raises(BusinessRejected):
            links.receive(a, source, version, str(version))
    assert db.events == []
    assert links.receive(a, source, 2, "same") == row
    db.settings["confirmed"] = (replace(row, version=3, cancelled=True),)
    assert links.receive(a, source, 2, "same") == row
    with pytest.raises(BusinessRejected):
        links.receive(a, source, 2, "fresh")
    with pytest.raises(BusinessRejected):
        links.resolve(a, source)
    assert db.events == [row]


@pytest.mark.parametrize(
    "change", [{"shop": None}, {"day": None}, {"number": ""}, {"channel": "unknown"}]
)
def test_unverified_scope_is_not_a_source(change):
    with pytest.raises(ValueError):
        replace(source, **change)


def test_newer_snapshot_requires_refresh_and_never_reassigns_an_order():
    db = make(row)
    s = db.session(A, USER)
    links.receive(s, source, 2, "first")
    updated = replace(row, version=4)
    db.settings["confirmed"] = (updated,)
    with pytest.raises(BusinessRejected):
        links.resolve(s, source)
    assert links.receive(s, source, 2, "first") == row
    with pytest.raises(BusinessRejected):
        links.receive(s, source, 2, "fresh")
    assert links.receive(s, source, 4, "refresh") == updated
    moved = replace(source, channel="ddangyo")
    db.settings["confirmed"] = (replace(updated, source=moved),)
    with pytest.raises(BusinessRejected):
        links.receive(s, moved, 4, "moved")
    assert db.events == [row]


def test_interrupted_registration_rolls_back_mapping_key_and_ticket(monkeypatch):
    db = make(row)
    s = db.session(A, USER)

    def fail(*args):
        raise OSError

    with monkeypatch.context() as patch:
        patch.setattr(db, "record", fail)
        with pytest.raises(OSError):
            links.receive(s, source, 2, "key")
    assert not db.events and not db.rows and not db.keys
    assert links.receive(s, source, 2, "key") == row
    assert db.events == [row]


def test_concurrent_distinct_keys_create_one_ticket_and_revocation_blocks_replay():
    from concurrent.futures import ThreadPoolExecutor

    db = make(row)
    s = db.session(A, USER)
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda key: links.receive(s, source, 2, key), ["one", "two"])) == [
            row,
            row,
        ]
    assert db.events == [row]
    db.grants.remove((A, USER))
    with pytest.raises(PermissionError):
        links.receive(s, source, 2, "one")
