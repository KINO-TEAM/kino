"""Synthetic ports exercise the real StoreAdapters route and independent device module."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from kino_contracts.bridge import (
    BridgeAttempt,
    BridgeCopy,
    BridgeRegistration,
    BridgeResult,
)
from restaurant.workflows.relay import Signal
from restaurant.workflows.slips import Content, Slip

A, B, USER, DEVICE, OTHER, COPY, SECOND, KEY, ATTEMPT = (UUID(int=i) for i in range(1, 10))
REF = BridgeCopy(store_id=A, device_id=DEVICE, copy_id=COPY)
EVENT = Signal(A, KEY, "receipt.print", COPY, 1)


def registration(device=DEVICE, action="register", store=A):
    return BridgeRegistration(store_id=store, device_id=device, action=action)


class Journal:
    locked = False

    def __init__(self, store=A):
        self.store = store
        self.entries = {}
        self.history = []
        self.permissions = []
        for copy in (COPY, SECOND):
            self.entries["slip", copy] = Slip(
                copy, store, KEY, USER, None, Content("kitchen", 1, 1, 1, None), "unknown"
            )
        self.db = SimpleNamespace(scalar=lambda query, args: args["id"] == KEY)
        self.can_issue = lambda ctx: True

    @contextmanager
    def _open(self, permission=None):
        assert not self.locked
        self.permissions.append(permission)
        self.locked = True
        try:
            yield SimpleNamespace(store_id=self.store), self
        finally:
            self.locked = False

    def load(self, store, kind, ref):
        assert self.locked and store == self.store
        return self.entries.get((kind, ref))

    def save(self, store, kind, ref, value):
        assert self.locked and store == self.store
        self.entries[kind, ref] = value

    def audit(self, *args):
        assert self.locked
        self.history.append(args)


@pytest.fixture
def setup(monkeypatch):
    from core_api.bridge import BridgeService

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "kino-bridge"))
    from kino_bridge import BridgeDevice

    ops = Journal()
    calls = []

    def submit(copy):
        assert not ops.locked
        calls.append(("submit", copy))
        raise TimeoutError("SYNTHETIC-PRIVATE")

    def inspect(copy):
        assert not ops.locked
        calls.append(("inspect", copy))
        return copy, "printed"

    def exchange(attempt, lookup):
        assert not ops.locked
        return device.handle(attempt, lookup=lookup)

    service = BridgeService(
        ops, allow=lambda *args: True, exchange=exchange, new_attempt=lambda: ATTEMPT
    )
    device = BridgeDevice(A, DEVICE, service.claim, submit, inspect)
    service.registration(registration())
    service.enqueue(REF)
    return service, device, calls


def test_missing_permissions_and_cross_store_never_reach_transport(setup):
    from core_api.bridge import BridgeService

    service, device, calls = setup
    assert not BridgeService(service.ops).routes()
    for blocked in (BridgeService(service.ops), replace(service, allow=lambda *args: 1)):
        with pytest.raises(PermissionError):
            blocked.registration(registration(OTHER))
    with pytest.raises(PermissionError):
        service.registration(registration(store=B))
    with pytest.raises(PermissionError):
        service.enqueue(REF.model_copy(update={"store_id": B}))
    (route,) = service.routes()
    assert route.send(replace(EVENT, store=B)) == "manual"
    attempt = BridgeAttempt(**REF.model_dump(), attempt_id=ATTEMPT)
    for invalid in (
        replace(device, store=B),
        replace(device, device=OTHER),
        replace(device, claim=None),
    ):
        with pytest.raises(PermissionError):
            invalid.handle(attempt, lookup=False)
    assert not calls


def test_loss_restart_and_duplicate_report_never_repeat_output(setup, caplog):
    service, device, calls = setup
    original = service.ops.entries["slip", COPY]
    assert service.progress(COPY).status == "queued"
    (route,) = service.routes()
    assert route.send(EVENT) == "unknown"
    unknown = service.progress(COPY)
    assert unknown == BridgeResult(**REF.model_dump(), attempt_id=ATTEMPT, status="unknown")
    attempt = BridgeAttempt(**REF.model_dump(), attempt_id=ATTEMPT)
    with pytest.raises(PermissionError):
        device.handle(attempt, lookup=False)
    (resumed,) = replace(service).routes()
    assert resumed.send(EVENT) == "manual"
    assert resumed.check(EVENT) == "confirmed"
    result = service.progress(COPY)
    assert result.status == "printed"
    before = list(service.ops.history)
    service.report(result)
    with pytest.raises(ValueError):
        service.report(unknown)
    assert service.ops.history == before
    assert calls == [("submit", COPY), ("inspect", COPY)]
    assert service.ops.entries["slip", COPY] == original
    assert "SYNTHETIC-PRIVATE" not in caplog.text


def test_other_store_with_same_references_cannot_claim_or_report(setup):
    service, _, calls = setup
    other = replace(service, ops=Journal(B))
    other.registration(registration(store=B))
    other.enqueue(REF.model_copy(update={"store_id": B}))
    before = dict(other.ops.entries)
    (route,) = service.routes()
    assert route.send(EVENT) == "unknown"
    result = service.progress(COPY)
    with pytest.raises(PermissionError):
        other.report(result.model_copy(update={"status": "printed"}))
    with pytest.raises(PermissionError):
        other.claim(BridgeAttempt(**result.model_dump(exclude={"status"})), False)
    assert other.ops.entries == before
    assert calls == [("submit", COPY)]


def test_late_first_packet_after_manual_reconciliation_cannot_start_output(setup):
    service, device, calls = setup
    packets = []

    def lost(attempt, lookup):
        packets.append(attempt)
        raise TimeoutError

    (route,) = replace(service, exchange=lost).routes()
    assert route.send(EVENT) == "unknown"
    assert route.check(EVENT) == "manual"
    with pytest.raises(PermissionError):
        device.handle(packets[0], lookup=False)
    assert not calls


def test_revocation_separates_held_from_unknown_and_replacement_cannot_resend(setup):
    service, _, calls = setup
    service.enqueue(REF.model_copy(update={"copy_id": SECOND}))
    (route,) = service.routes()
    assert route.send(EVENT) == "unknown"
    service.registration(registration(action="revoke"))
    service.registration(registration(OTHER))
    assert service.progress(COPY).status == "unknown"
    assert service.progress(SECOND).status == "held"
    with pytest.raises(PermissionError):
        service.registration(registration())
    with pytest.raises(PermissionError):
        service.enqueue(REF.model_copy(update={"device_id": OTHER}))
    with pytest.raises(PermissionError):
        service.report(service.progress(COPY).model_copy(update={"status": "printed"}))
    assert route.send(EVENT) == route.check(EVENT) == "manual"
    assert calls == [("submit", COPY)]


@pytest.mark.parametrize("field", ["store_id", "device_id", "attempt_id", "copy_id"])
def test_wrong_result_identity_is_never_confirmed(setup, field):
    service, _, calls = setup

    def wrong(attempt, lookup):
        service.exchange(attempt, lookup)
        return BridgeResult(**attempt.model_dump(), status="printed").model_copy(update={field: B})

    (route,) = replace(service, exchange=wrong).routes()
    assert route.send(EVENT) == "unknown"
    assert service.progress(COPY).status == "unknown"
    assert calls == [("submit", COPY)]


def test_registration_uses_store_settings_permission_and_cannot_resurrect_generation(setup):
    from restaurant.access.public import Permission

    service, _, _ = setup
    assert service.ops.permissions[0] == Permission.STORE_SETTINGS
    service.registration(registration())
    service.registration(registration(action="revoke"))
    service.registration(registration(action="revoke"))
    with pytest.raises(PermissionError):
        service.registration(registration())
    service.registration(registration(OTHER))
    service.enqueue(REF.model_copy(update={"device_id": OTHER}))
    assert service.progress(COPY).device_id == OTHER
    assert service.progress(COPY).status == "queued"


def test_revoked_during_io_blocks_result_and_does_not_expose_another_job(setup):
    service, device, calls = setup

    def revoke(copy):
        calls.append(("submit", copy))
        service.registration(registration(action="revoke"))
        return copy, "printed"

    def exchange(attempt, lookup):
        return replace(device, submit=revoke).handle(attempt, lookup=lookup)

    (route,) = replace(service, exchange=exchange).routes()
    assert route.send(EVENT) == "unknown"
    assert route.check(EVENT) == "manual"
    assert service.progress(COPY).status == "unknown"
    assert calls == [("submit", COPY)]


def test_result_before_claim_and_unapproved_device_are_blocked(setup):
    service, device, calls = setup

    def exchange(attempt, lookup):
        return BridgeResult(**attempt.model_dump(), status="printed")

    (route,) = replace(service, exchange=exchange).routes()
    assert route.send(EVENT) == "unknown"
    result = service.progress(COPY)
    assert result.status == "unknown"
    with pytest.raises(PermissionError):
        service.report(result.model_copy(update={"status": "printed"}))
    blocked = replace(service, allow=lambda ctx, action, subject: action != "bridge.claim")
    attempt = BridgeAttempt(**result.model_dump(exclude={"status"}))
    with pytest.raises(PermissionError):
        replace(device, claim=blocked.claim).handle(attempt, lookup=False)
    assert not calls


@pytest.mark.parametrize("answer", [(B, "printed"), (COPY, "confirmed"), None])
def test_uncorrelated_or_invalid_driver_answer_stays_unknown(setup, answer):
    service, device, _ = setup

    def exchange(attempt, lookup):
        return replace(device, submit=lambda copy: answer).handle(attempt, lookup=lookup)

    (route,) = replace(service, exchange=exchange).routes()
    assert route.send(EVENT) == "unknown"
    assert service.progress(COPY).status == "unknown"


def test_replay_of_waiting_does_not_erase_later_evidence(setup):
    service, device, _ = setup

    def exchange(attempt, lookup):
        return replace(device, submit=lambda copy: (copy, "waiting")).handle(attempt, lookup=lookup)

    (route,) = replace(service, exchange=exchange).routes()
    assert route.send(EVENT) == "unknown"
    waiting = service.progress(COPY)
    assert waiting.status == "waiting"
    assert route.check(EVENT) == "confirmed"
    with pytest.raises(ValueError):
        service.report(waiting)
    assert service.progress(COPY).status == "printed"


@pytest.mark.parametrize("ambiguous", [False, True])
def test_authenticated_channel_uses_only_reference_json_and_rejects_ambiguous_results(
    setup, ambiguous
):
    from core_api.bridge import BridgeChannel

    service, device, calls = setup

    def submit(store, registration, request):
        assert (store, registration) == (A, DEVICE)
        assert not service.ops.locked
        expected = BridgeAttempt(**REF.model_dump(), attempt_id=ATTEMPT)
        assert BridgeAttempt.model_validate_json(request) == expected
        response = device.handle_json(request, lookup=False)
        if ambiguous:
            return response[:-1] + b',"status":"printed"}'
        return response

    def inspect(store, registration, request):
        return device.handle_json(request, lookup=True)

    (route,) = replace(service, exchange=BridgeChannel(submit, inspect)).routes()
    assert route.send(EVENT) == "unknown"
    assert service.progress(COPY).status == "unknown"
    assert route.check(EVENT) == "confirmed"
    assert calls == [("submit", COPY), ("inspect", COPY)]


def test_bad_configuration_does_not_install_route_or_expose_verifier_diagnostics(setup):
    service, _, _ = setup
    assert not replace(service, exchange=False).routes()
    assert not replace(service, allow=False).routes()

    def broken(*args):
        raise RuntimeError("SYNTHETIC-PRIVATE")

    with pytest.raises(PermissionError) as error:
        replace(service, allow=broken).registration(registration(OTHER))
    assert "SYNTHETIC-PRIVATE" not in str(error.value)
    assert ("bridge-device", OTHER) not in service.ops.entries
