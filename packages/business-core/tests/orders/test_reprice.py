from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from threading import Lock
from types import SimpleNamespace
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, PermissionDeniedError, Role
from restaurant.orders.public import (
    Addition,
    Bill,
    Edit,
    Revision,
    calculate,
    edit_order,
    preview_edit,
    quote,
)
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.shared.money import Money

A, B, ITEM, OTHER, ORDER, USER = (UUID(int=i) for i in range(1, 7))


def ctx(store):
    return SimpleNamespace(store_id=store, role=Role.OWNER, user=AuthenticatedUser(USER))


def menu(price):
    return dict(name="pizza", price=Money.won(price), sale_status="on_sale", groups=[], version=1)


class Memory:
    def __init__(self):
        self.rows = {
            (s, ORDER): Revision(
                ORDER,
                42,
                1,
                calculate(ctx(s), [dict(menu_item_id=str(ITEM), quantity=2)], {ITEM: menu(7000)}),
            )
            for s in (A, B)
        }
        self.events = []
        self.keys = {}
        self.lock = Lock()

    @contextmanager
    def transaction(self):
        with self.lock:
            before = self.rows.copy(), self.events.copy(), self.keys.copy()
            try:
                yield self
            except Exception:
                self.rows, self.events, self.keys = before
                raise

    def load(self, store, order):
        return self.rows[store, order]

    def kitchen(self, store, order):
        return "waiting"

    def approved_edit(self, actor, command, preview):
        return actor == USER

    def bill(self, store, order):
        row = self.load(store, order)
        return Bill(store, order, date(2026, 1, 1), row.snapshot.total, row.version)

    def catalog(self, store):
        return {ITEM: menu(9000), OTHER: menu(10000)}

    def prior(self, scope):
        return self.keys.get(scope)

    def record(self, scope, cmd, after):
        self.keys[scope] = (cmd, after)
        if after:
            self.events.append((scope, self.rows[cmd.store, cmd.order], after))
            self.rows[cmd.store, cmd.order] = after


cmd = Edit(A, ORDER, 1, (1,), (Addition(OTHER, 1),))


def run(db, command=cmd, store=A, key="edit"):
    return edit_order(ctx(store), db, command, key=key)


def test_scope_replay_and_confirmation():
    db = Memory()
    with pytest.raises(PermissionDeniedError):
        run(db, store=B)
    with pytest.raises(BusinessRejected, match="RECONFIRM"):
        run(db)
    with pytest.raises(KeyReused):
        run(db, replace(cmd, confirmed=17000))
    confirmed = replace(cmd, confirmed=17000)
    first = run(db, confirmed, key="yes")
    assert first == run(db, confirmed, key="yes")
    assert (first.order, first.number, first.version) == (ORDER, 42, 2)
    assert db.rows[B, ORDER].version == 1
    assert run(db, replace(confirmed, store=B), B, "yes").snapshot.store_id == B
    assert len(db.events) == 2
    assert quote(db.events[0][1].snapshot)["total"]["amount"] == 14000


def test_retained_units_never_repriced():
    db = Memory()
    for keep, item, total in [(1, OTHER, 17000), (2, ITEM, 23000)]:
        request = replace(cmd, keep=(keep,), add=(Addition(item, 1),))
        result = preview_edit(ctx(A), db, request)
        assert result["total"]["amount"] == total
        assert result["items"][0]["unit_price"]["amount"] == 7000
    with pytest.raises(BusinessRejected, match="QUANTITY"):
        run(db, replace(cmd, keep=(3,)))
    assert not db.events


@pytest.mark.parametrize("version", [None, True, 1.0, 0])
def test_addition_requires_a_positive_integer_catalog_version(version):
    db = Memory()
    item = menu(10000)
    if version is None:
        del item["version"]
    else:
        item["version"] = version
    db.catalog = lambda _: {OTHER: item}
    with pytest.raises(BusinessRejected, match="UNKNOWN_CATALOG_VERSION"):
        preview_edit(ctx(A), db, cmd)
    with pytest.raises(BusinessRejected, match="UNKNOWN_CATALOG_VERSION"):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events and db.load(A, ORDER).version == 1


@pytest.mark.parametrize("version", [None, True, 1.0])
def test_invalid_order_version_cannot_replay_a_success(version):
    db = Memory()
    confirmed = replace(cmd, confirmed=17000)
    run(db, confirmed)
    with pytest.raises(BusinessRejected, match="INVALID_EDIT"):
        run(db, replace(confirmed, version=version))
    assert len(db.events) == 1


def test_tampered_edit_receipt_cannot_be_replayed():
    db = Memory()
    confirmed = replace(cmd, confirmed=17000)
    result = run(db, confirmed)
    scope, before, _ = db.events[0]
    for invalid in (
        replace(result, order=OTHER),
        replace(result, snapshot=replace(result.snapshot, store_id=B)),
        replace(result, version=3),
        replace(result, version=2.0),
    ):
        db.keys[scope] = (confirmed, invalid)
        with pytest.raises(PermissionDeniedError):
            run(db, confirmed)
    db.keys[scope] = (confirmed, replace(result, snapshot=before.snapshot))
    with pytest.raises(BusinessRejected, match="INVALID_RECEIPT"):
        run(db, confirmed)
    assert db.load(A, ORDER) == result and len(db.events) == 1


def test_same_revision_only_one_writer():
    db = Memory()

    def write(key):
        try:
            return run(db, replace(cmd, confirmed=17000), key=key).version
        except BusinessRejected as exc:
            return exc.code

    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(write, ["first", "second"])) == {2, "VERSION_CONFLICT"}
    assert len(db.events) == 1


def test_paid_or_invalid_quantity_cannot_replay():
    db = Memory()
    db.rows[A, ORDER] = replace(db.rows[A, ORDER], paid=True)
    with pytest.raises(BusinessRejected, match="PAID"):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events
    db = Memory()
    confirmed = replace(cmd, confirmed=17000)
    run(db, confirmed)
    with pytest.raises(BusinessRejected, match="INVALID"):
        run(db, replace(confirmed, keep=(True,)))


def test_failed_commit_rolls_back_changes():
    db = Memory()
    save = db.record

    def fail(*args):
        save(*args)
        raise RuntimeError("simulated failure")

    db.record = fail
    with pytest.raises(RuntimeError, match="simulated"):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events and not db.keys and db.load(A, ORDER).version == 1


@pytest.mark.parametrize("phase", ["cooking", "done", None])
def test_edit_requires_positive_proof_that_kitchen_is_waiting(phase):
    db = Memory()
    db.kitchen = lambda *_: phase
    update = replace(cmd, confirmed=17000)
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        run(db, update)
    with pytest.raises(BusinessRejected, match="KITCHEN"):
        preview_edit(ctx(A), db, update)
    assert not db.events


def test_missing_ledger_blocks_edit_even_if_revision_is_marked_unpaid():
    db = Memory()
    db.bill = lambda *_: None
    with pytest.raises(BusinessRejected, match="LEDGER"):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events


@pytest.mark.parametrize("reader", ["bill", "kitchen"])
def test_legacy_adapter_without_evidence_stays_on_hold(reader):
    db = Memory()
    setattr(db, reader, None)
    with pytest.raises(BusinessRejected):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events


def test_owner_total_alone_cannot_replace_approval_and_replay_rechecks_role():
    db = Memory()
    approved = replace(cmd, confirmed=17000)
    db.approved_edit = lambda *_: False
    with pytest.raises(BusinessRejected, match="APPROVAL"):
        run(db, approved)
    assert not db.events
    db.approved_edit = lambda *_: True
    result = run(db, approved)
    staff = ctx(A)
    staff.role = Role.STAFF
    with pytest.raises(PermissionDeniedError):
        edit_order(staff, db, approved, key="edit")
    db.approved_edit = None
    assert run(db, approved) == result and len(db.events) == 1


def test_equal_total_does_not_override_a_different_confirmed_amount():
    db = Memory()
    db.catalog = lambda _: {OTHER: menu(7000)}
    with pytest.raises(BusinessRejected, match="RECONFIRM"):
        run(db, replace(cmd, confirmed=17000))
    assert not db.events


def test_keeping_every_line_without_additions_cannot_create_an_item_revision():
    db = Memory()
    with pytest.raises(BusinessRejected, match="UNCHANGED"):
        run(db, Edit(A, ORDER, 1, (2,), ()))
    assert not db.events
