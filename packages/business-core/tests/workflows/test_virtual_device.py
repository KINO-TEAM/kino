from dataclasses import fields
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.virtual_device import (
    Action,
    CopyRef,
    DeviceQueue,
    DeviceResult,
    QueueConflict,
)

A, B, DEVICE, COPY, OWNER = (UUID(int=i) for i in range(1, 6))


class Memory:
    def __init__(self):
        self.state = {}
        self.audit = []

    def authorized(self, store, actor):
        return actor == OWNER

    def owns_copy(self, store, copy):
        return (store, copy) in {(A, COPY), (B, COPY)}

    def load(self, store):
        return self.state.get(store)

    def compare_and_record(self, store, prior, state, event):
        if self.state.get(store) != prior:
            raise QueueConflict
        self.state[store] = state
        self.audit.append(event)


def test_store_scope_replay_and_revocation():
    db = Memory()
    a, b = DeviceQueue(A, OWNER, db), DeviceQueue(B, OWNER, db)
    with pytest.raises(PermissionError):
        DeviceQueue(A, DEVICE, db).run(Action("register", DEVICE), key="x")
    for q in (a, b):
        q.run(Action("register", DEVICE), key="register")
        q.run(Action("queue", DEVICE, COPY), key="add")
        q.run(Action("queue", DEVICE, COPY), key="add")
    assert len(db.audit) == 4
    with pytest.raises(KeyReused):
        a.run(Action("revoke", DEVICE), key="add")
    port = a.bind(DEVICE)
    assert port.next() == CopyRef(COPY)
    a.run(Action("revoke", DEVICE), key="off")
    with pytest.raises(PermissionError):
        port.next()
    a.run(Action("register", DEVICE), key="on")
    with pytest.raises(PermissionError):
        port.report(DeviceResult(COPY, "printed"))
    assert b.bind(DEVICE).next() == CopyRef(COPY)


def test_no_foreign_copy_or_server_object_and_only_one_result():
    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="register")
    with pytest.raises(BusinessRejected):
        q.run(Action("queue", DEVICE, UUID(int=99)), key="bad")
    q.run(Action("queue", DEVICE, COPY), key="add")
    port = q.bind(DEVICE)
    ref = port.next()
    assert [f.name for f in fields(ref)] == ["copy"]
    with pytest.raises(ValueError):
        port.report(db)
    assert port.reserve() == ref
    result = DeviceResult(COPY, "printed")
    port.report(result)
    port.report(result)
    assert len(db.audit) == 4 and port.next() is None
    with pytest.raises(BusinessRejected):
        port.report(DeviceResult(COPY, "failed"))


def test_foreign_queue_and_device_cannot_supply_a_result():
    db = Memory()
    a, b = DeviceQueue(A, OWNER, db), DeviceQueue(B, OWNER, db)
    for q in (a, b):
        q.run(Action("register", DEVICE), key="register")
    a.run(Action("queue", DEVICE, COPY), key="add")
    foreign = b.bind(DEVICE)
    assert foreign.next() is None
    with pytest.raises(PermissionError):
        foreign.report(DeviceResult(COPY, "printed"))
    db.state[B] = db.state[A]
    with pytest.raises(PermissionError):
        foreign.next()


class FakePrinter:
    def __init__(self, mode):
        self.mode = mode
        self.jobs = []
        self.answer = "unknown"

    def submit(self, ref):
        assert type(ref) is CopyRef
        self.jobs.append(ref)
        if self.mode == "lost":
            self.answer = "printed"
            raise TimeoutError
        return DeviceResult(ref.copy, self.mode)

    def inspect(self, ref):
        return DeviceResult(ref.copy, self.answer)


@pytest.mark.parametrize(
    "mode,status",
    [
        ("paper_empty", "failed"),
        ("waiting", "waiting"),
        ("lost", "unknown"),
        ("printed", "printed"),
    ],
)
def test_one_copy_at_a_time_and_no_blind_retry(mode, status):
    from restaurant.workflows.virtual_device import dispatch, reconcile

    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="register")
    q.run(Action("queue", DEVICE, COPY), key="add")
    fake = FakePrinter(mode)
    assert dispatch(q.bind(DEVICE), fake) == DeviceResult(COPY, status)
    assert dispatch(q.bind(DEVICE), fake) is None
    if status in ("waiting", "unknown"):
        if mode == "waiting":
            assert reconcile(q.bind(DEVICE), fake, CopyRef(COPY)).status == "unknown"
            fake.answer = "printed"
        assert reconcile(q.bind(DEVICE), fake, CopyRef(COPY)).status == "printed"
    assert len(fake.jobs) == 1
    assert q.bind(DEVICE).next() is None
    q.run(Action("revoke", DEVICE), key="stop")
    with pytest.raises(PermissionError):
        q.bind(DEVICE)


def test_wrong_result_cannot_complete_another_copy():
    from restaurant.workflows.virtual_device import dispatch

    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="register")
    q.run(Action("queue", DEVICE, COPY), key="add")
    fake = FakePrinter("printed")
    fake.submit = lambda ref: DeviceResult(OWNER, "printed")
    assert dispatch(q.bind(DEVICE), fake) == DeviceResult(COPY, "unknown")
    assert q.bind(DEVICE).next() is None


def test_reserve_and_reconcile_require_own_queue():
    from restaurant.workflows.virtual_device import reconcile

    db = Memory()
    a, b = DeviceQueue(A, OWNER, db), DeviceQueue(B, OWNER, db)
    for q in (a, b):
        q.run(Action("register", DEVICE), key="reg")
    other = UUID(int=90)
    a.run(Action("register", other), key="other")
    a.run(Action("queue", DEVICE, COPY), key="add")
    assert a.bind(DEVICE).reserve() == CopyRef(COPY)
    for port in (a.bind(other), b.bind(DEVICE)):
        assert port.reserve() is None
        with pytest.raises(PermissionError):
            reconcile(port, FakePrinter("printed"), CopyRef(COPY))
    db.state[B] = db.state[A]
    with pytest.raises(PermissionError):
        port.reserve()


@pytest.mark.parametrize("status", ["printed", "failed"])
def test_final_result_neither_overwritten_nor_reconciled(status):
    from restaurant.workflows.virtual_device import reconcile

    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="reg")
    q.run(Action("queue", DEVICE, COPY), key="add")
    port = q.bind(DEVICE)
    ref = port.reserve()
    port.report(DeviceResult(COPY, status))
    with pytest.raises(BusinessRejected, match="RESULT_CONFLICT"):
        port.report(DeviceResult(COPY, "unknown"))
    with pytest.raises(BusinessRejected, match="NOT_PENDING"):
        reconcile(port, FakePrinter("printed"), ref)


def test_concurrent_reserve_returns_only_one_reference():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="reg")
    q.run(Action("queue", DEVICE, COPY), key="add")
    barrier, lock = Barrier(2), Lock()
    swap = db.compare_and_record

    def compete(*args):
        barrier.wait(timeout=2)
        with lock:
            swap(*args)

    db.compare_and_record = compete
    with ThreadPoolExecutor(2) as pool:
        assert set(pool.map(lambda _: q.bind(DEVICE).reserve(), range(2))) == {CopyRef(COPY), None}
    assert len(db.audit) == 3


def test_revoked_unstarted_copy_stays_held_until_explicit_transfer():
    from restaurant.workflows.virtual_device import dispatch

    db, replacement = Memory(), UUID(int=6)
    a, b = DeviceQueue(A, OWNER, db), DeviceQueue(B, OWNER, db)
    for q in (a, b):
        q.run(Action("register", DEVICE), key="reg")
        q.run(Action("queue", DEVICE, COPY), key="add")
    old = a.bind(DEVICE)
    assert old.next() == CopyRef(COPY)
    a.run(Action("revoke", DEVICE), key="off")
    a.run(Action("register", replacement), key="new")
    with pytest.raises(BusinessRejected, match="DUPLICATE"):
        a.run(Action("queue", replacement, COPY), key="duplicate")
    a.run(Action("register", DEVICE), key="back")
    assert a.bind(DEVICE).next() is None
    with pytest.raises(PermissionError):
        a.bind(DEVICE).report(DeviceResult(COPY, "printed"))
    move = Action("transfer", replacement, COPY, from_device=DEVICE)
    with pytest.raises(BusinessRejected):
        a.run(move, key="still-active")
    a.run(Action("revoke", DEVICE), key="off-again")
    with pytest.raises(PermissionError):
        DeviceQueue(A, DEVICE, db).run(move, key="denied")
    b.run(Action("register", replacement), key="new")
    with pytest.raises(BusinessRejected):
        b.run(move, key="foreign")
    a.run(move, key="move")
    a.run(move, key="move")
    assert db.audit.count((A, OWNER, move)) == 1
    with pytest.raises(KeyReused):
        a.run(Action("queue", replacement, COPY), key="move")
    with pytest.raises(BusinessRejected):
        a.run(move, key="again")
    a.run(Action("register", DEVICE), key="restore")
    with pytest.raises(PermissionError):
        old.reserve()
    assert a.bind(DEVICE).reserve() is None
    assert b.bind(DEVICE).next() == CopyRef(COPY)
    printer = FakePrinter("printed")
    assert dispatch(a.bind(replacement), printer) == DeviceResult(COPY, "printed")
    assert dispatch(a.bind(replacement), printer) is None
    assert printer.jobs == [CopyRef(COPY)]


@pytest.mark.parametrize("mode", ["lost", "waiting", "paper_empty", "printed"])
def test_started_copy_cannot_move_or_restart_after_revocation(mode):
    from restaurant.workflows.virtual_device import dispatch, reconcile

    db, replacement = Memory(), UUID(int=6)
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="reg")
    q.run(Action("queue", DEVICE, COPY), key="add")
    printer = FakePrinter(mode)
    dispatch(q.bind(DEVICE), printer)
    q.run(Action("revoke", DEVICE), key="off")
    q.run(Action("register", replacement), key="new")
    with pytest.raises(BusinessRejected, match="NOT_TRANSFERABLE"):
        q.run(Action("transfer", replacement, COPY, from_device=DEVICE), key="move")
    assert dispatch(q.bind(replacement), printer) is None
    with pytest.raises(PermissionError):
        reconcile(q.bind(replacement), printer, CopyRef(COPY))
    q.run(Action("register", DEVICE), key="back")
    assert dispatch(q.bind(DEVICE), printer) is None
    if mode == "lost":
        result = reconcile(q.bind(DEVICE), printer, CopyRef(COPY))
        assert result.status == "printed"
    assert printer.jobs == [CopyRef(COPY)]


def test_competing_transfers_leave_one_device_with_one_reservation():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Lock

    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    targets = (UUID(int=6), UUID(int=7))
    for device in (DEVICE, *targets):
        q.run(Action("register", device), key=str(device))
    q.run(Action("queue", DEVICE, COPY), key="add")
    q.run(Action("revoke", DEVICE), key="off")
    barrier, lock = Barrier(2), Lock()
    swap = db.compare_and_record

    def compete(*args):
        barrier.wait(timeout=2)
        with lock:
            swap(*args)

    def move(device):
        try:
            q.run(Action("transfer", device, COPY, from_device=DEVICE), key=f"move-{device}")
        except QueueConflict:
            return False
        return True

    db.compare_and_record = compete
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(move, targets)) == 1
    db.compare_and_record = swap
    assert {q.bind(device).reserve() for device in targets} == {None, CopyRef(COPY)}


def test_reservation_alone_blocks_transfer_of_only_the_started_copy():
    db, replacement, second = Memory(), UUID(int=6), UUID(int=7)
    db.owns_copy = lambda store, ref: store == A and ref in (COPY, second)
    q = DeviceQueue(A, OWNER, db)
    q.run(Action("register", DEVICE), key="reg")
    q.run(Action("register", replacement), key="new")
    q.run(Action("queue", DEVICE, COPY), key="first")
    q.run(Action("queue", DEVICE, second), key="second")
    assert q.bind(DEVICE).reserve() == CopyRef(COPY)
    q.run(Action("revoke", DEVICE), key="off")
    with pytest.raises(BusinessRejected, match="NOT_TRANSFERABLE"):
        q.run(Action("transfer", replacement, COPY, from_device=DEVICE), key="reserved")
    q.run(Action("transfer", replacement, second, from_device=DEVICE), key="move")
    assert q.bind(replacement).reserve() == CopyRef(second)
    assert q.bind(replacement).reserve() is None


def test_copy_progress_survives_reconnect_and_never_reassigns_an_unknown_attempt():
    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    assert q.progress(COPY).status == "not_queued"
    q.run(Action("register", DEVICE), key="register")
    q.run(Action("queue", DEVICE, COPY), key="queue")
    queued = q.progress(COPY)
    assert queued.status == "queued" and queued.attempt is None
    with pytest.raises(BusinessRejected, match="NOT_STARTED"):
        q.bind(DEVICE).report(DeviceResult(COPY, "printed"))
    port = q.bind(DEVICE)
    assert port.reserve() == CopyRef(COPY)
    pending = DeviceQueue(A, OWNER, db).progress(COPY)
    assert pending.status == "unknown" and isinstance(pending.attempt, UUID)
    assert db.audit[-1] == (A, DEVICE, DeviceResult(COPY, "unknown"), pending.attempt)
    assert pending.device == DEVICE and pending.copy == COPY
    assert DeviceQueue(B, OWNER, db).progress(COPY).status == "not_queued"
    assert q.bind(DEVICE).reserve() is None
    port.report(DeviceResult(COPY, "waiting"))
    assert q.progress(COPY).attempt == pending.attempt
    port.report(DeviceResult(COPY, "printed"))
    assert q.progress(COPY).status == "printed"
    assert q.progress(COPY).attempt == pending.attempt
    assert len(db.state[A].attempts) == 1
    with pytest.raises(PermissionError):
        DeviceQueue(A, DEVICE, db).progress(COPY)
    with pytest.raises(PermissionError):
        q.progress(UUID(int=99))


def test_held_copy_has_no_attempt_and_transfer_starts_exactly_one():
    db = Memory()
    q = DeviceQueue(A, OWNER, db)
    replacement = UUID(int=7)
    q.run(Action("register", DEVICE), key="device")
    q.run(Action("queue", DEVICE, COPY), key="queue")
    q.run(Action("revoke", DEVICE), key="off")
    assert q.progress(COPY).status == "held"
    assert q.progress(COPY).attempt is None
    q.run(Action("register", replacement), key="replacement")
    q.run(Action("transfer", replacement, COPY, DEVICE), key="transfer")
    assert q.progress(COPY).status == "queued"
    assert q.bind(replacement).reserve() == CopyRef(COPY)
    before = q.progress(COPY)
    assert before.device == replacement and before.attempt is not None
    q.run(Action("revoke", replacement), key="off2")
    assert q.progress(COPY) == before


def test_progress_is_scoped_even_with_identical_copy_ids_and_rejects_foreign_rows():
    db = Memory()
    a, b = DeviceQueue(A, OWNER, db), DeviceQueue(B, OWNER, db)
    a.run(Action("register", DEVICE), key="register")
    a.run(Action("queue", DEVICE, COPY), key="queue")
    assert a.bind(DEVICE).reserve() == CopyRef(COPY)
    assert a.progress(COPY).attempt is not None
    assert b.progress(COPY).status == "not_queued"
    assert b.progress(COPY).attempt is None
    db.state[B] = db.state[A]
    with pytest.raises(PermissionError):
        b.progress(COPY)
    db.owns_copy = lambda store, copy: store == A and copy == COPY
    del db.state[B]
    with pytest.raises(PermissionError):
        b.progress(COPY)


def test_invalid_or_reused_attempt_cannot_consume_another_copy():
    db = Memory()
    other = UUID(int=83)
    db.owns_copy = lambda store, copy: store == A and copy in (COPY, other)
    q = DeviceQueue(A, OWNER, db, new_attempt=lambda: UUID(int=84))
    q.run(Action("register", DEVICE), key="register")
    q.run(Action("queue", DEVICE, COPY), key="one")
    q.run(Action("queue", DEVICE, other), key="two")
    assert q.bind(DEVICE).reserve() == CopyRef(COPY)
    before = db.state[A], db.audit.copy()
    for queue in (q, DeviceQueue(A, OWNER, db, new_attempt=lambda: "bad")):
        with pytest.raises(BusinessRejected, match="INVALID_ATTEMPT"):
            queue.bind(DEVICE).reserve()
        assert (db.state[A], db.audit) == before
        assert queue.progress(other).status == "queued"
