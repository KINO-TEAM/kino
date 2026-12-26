from dataclasses import fields
from uuid import UUID

import pytest
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.virtual_device import Action, CopyRef, DeviceQueue, DeviceResult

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
            raise RuntimeError("concurrent")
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
    result = DeviceResult(COPY, "printed")
    port.report(result)
    port.report(result)
    assert len(db.audit) == 3 and port.next() is None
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
