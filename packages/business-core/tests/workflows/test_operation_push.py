"""Synthetic SDK responses. Persistence tests use the restricted PostgreSQL role only."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.access.public import AuthenticatedUser, StoreNotFoundError
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.operation_codec import dumps, loads
from restaurant.workflows.operation_push import (
    Endpoint,
    Enrolment,
    Notice,
    Registration,
    Reply,
    ReservationPush,
    read_schedule,
)
from restaurant.workflows.relay import Relay, Signal
from restaurant.workflows.reservations import Booking, Schedule

from .test_operation_observation_db import stores as stores

NOW = datetime(2026, 10, 3, 9, tzinfo=UTC)
STORE, DEVICE, ENDPOINT, REF, SIGNAL, OTHER = (UUID(int=i) for i in range(1, 7))
GRANT = Registration(STORE, DEVICE, 1, ENDPOINT)
NOTICE = Notice(GRANT, Signal(STORE, SIGNAL, "booking.due", REF, 1))


def test_lost_response_looks_up_the_same_device_key_and_never_implies_a_receipt():
    calls = []

    def send(job):
        calls.append(job.key)
        raise TimeoutError("private provider detail")

    def check(job):
        calls.append(job.key)
        return Reply(job, "accepted")

    endpoint = Endpoint(GRANT, True, True, send, check)
    assert endpoint.invoke(NOTICE, lookup=False) == "unknown"
    assert endpoint.invoke(NOTICE, lookup=True) == "confirmed"
    assert calls == [NOTICE.key, NOTICE.key]
    for grant in (replace(GRANT, device=OTHER), replace(GRANT, generation=2)):
        assert replace(NOTICE, registration=grant).key != NOTICE.key


@pytest.mark.parametrize("field", ["device", "store", "endpoint", "generation"])
def test_wrong_binding_never_reaches_the_sdk(field):
    other = replace(GRANT, **{field: 2 if field == "generation" else OTHER})
    endpoint = Endpoint(other, True, True, pytest.fail, pytest.fail)
    assert endpoint.invoke(NOTICE, lookup=False) == "manual"
    assert endpoint.invoke(NOTICE, lookup=True) == "manual"


@pytest.mark.parametrize("consent, enabled", [(False, True), (True, False), (1, True), (True, 1)])
def test_requires_explicit_consent_and_active_device(consent, enabled):
    endpoint = Endpoint(GRANT, consent, enabled, pytest.fail, pytest.fail)
    assert endpoint.invoke(NOTICE, lookup=False) == "manual"


@pytest.mark.parametrize(
    "reply",
    [
        None,
        "accepted",
        Reply(NOTICE, "received"),
        Reply(replace(NOTICE, signal=replace(NOTICE.signal, version=2)), "accepted"),
        Reply(replace(NOTICE, registration=replace(GRANT, device=OTHER)), "accepted"),
    ],
)
def test_uncorrelated_or_ambiguous_reply_cannot_confirm_or_authorize_resending(reply):
    endpoint = Endpoint(GRANT, True, True, lambda job: reply, lambda job: reply)
    assert endpoint.invoke(NOTICE, lookup=False) == "unknown"
    assert endpoint.invoke(NOTICE, lookup=True) == "manual"


def test_unconfigured_push_has_no_routes_and_cannot_enrol_or_accept_a_receipt():
    service = ReservationPush(None)
    assert service.routes() == ()
    with pytest.raises(PermissionError):
        service.register(GRANT, "request")
    with pytest.raises(PermissionError):
        service.acknowledge(NOTICE, "ack")
    partial = replace(service, allow=pytest.fail, bind=pytest.fail)
    assert partial.poll() == []
    with pytest.raises(PermissionError):
        partial.register(GRANT, "request")


@pytest.mark.parametrize("generation", [0, True, -1, 2**63])
def test_invalid_consent_generation_is_not_a_registration(generation):
    with pytest.raises(ValueError):
        replace(GRANT, generation=generation)


def test_initial_registration_and_reenrolment_exclude_old_signals_and_overdue_backlogs():
    minute = timedelta(minutes=1)
    now = NOW
    db_time = now + timedelta(days=5)
    current = Schedule(STORE, REF, 1, now + 30 * minute, now.date(), now, True)
    enrolment = Enrolment(GRANT, now, db_time, True)
    assert enrolment.allows(NOTICE, current, db_time + minute, now)
    assert not enrolment.allows(NOTICE, current, db_time, now)
    assert not enrolment.allows(NOTICE, current, db_time - minute, now)
    assert not enrolment.allows(NOTICE, replace(current, due=now - minute), db_time + minute, now)
    assert not enrolment.allows(NOTICE, current, db_time + minute, now - minute)
    assert not replace(enrolment, active=False).allows(NOTICE, current, db_time + minute, now)
    other = replace(enrolment, registration=replace(GRANT, generation=2))
    assert not other.allows(NOTICE, current, db_time + minute, now)
    for changed in [
        None,
        replace(current, released=False),
        replace(current, due=None),
        replace(current, version=2),
        replace(current, store=OTHER),
        replace(current, ref=OTHER),
    ]:
        assert not enrolment.allows(NOTICE, changed, db_time + minute, now)


def test_after_booking_time_only_prior_effects_can_be_reconciled():
    minute = timedelta(minutes=1)
    row = Schedule(STORE, REF, 1, NOW + minute, NOW.date(), NOW, True)
    enrolment = Enrolment(GRANT, NOW, NOW, True)
    later = NOW + 2 * minute
    assert not enrolment.allows(NOTICE, row, NOW + minute, later)
    assert enrolment.allows(NOTICE, row, NOW + minute, later, reconcile=True)


@pytest.fixture
def connected(stores):
    a, b, _, _ = stores
    grant = replace(GRANT, store=a.store)
    calls = []
    clock = [NOW]

    def send(job):
        # A second transaction must be able to take the store lock while the SDK runs.
        assert a.read(REF) is None
        calls.append(("send", job))
        return Reply(job, "accepted")

    def check(job):
        calls.append(("check", job))
        return Reply(job, "accepted")

    registry = {DEVICE: Endpoint(grant, True, True, send, check)}
    service = ReservationPush(
        replace(a, clock=lambda: clock[0]),
        allow=lambda ctx, action, registration, signal: registration.store == ctx.store_id,
        bind=lambda store, device: registry[device],
        verify_receipt=lambda store, proof: proof if proof == calls[0][1] else None,
    )
    return service, b, grant, registry, clock, calls


def book_due(service, version=0, minutes=30):
    command = Booking(service.ops.store, REF, version, NOW + timedelta(minutes=minutes))
    return service.ops.book(command, f"booking-{version}")


@pytest.mark.integration
def test_concurrent_workers_restart_and_authenticated_receipt_are_independent(connected):
    service, other, grant, registry, clock, calls = connected
    assert service.register(grant, "enrol") == grant
    assert service.register(grant, "enrol") == grant
    book_due(service)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: replace(service).poll(), range(2)))
    assert sorted(results) == [[], ["confirmed"]]
    assert len(calls) == 1
    job = calls[0][1]
    assert service.status(grant, REF, 1).state == "confirmed"
    assert service.status(grant, REF, 1).received_at is None
    with pytest.raises(PermissionError):
        service.acknowledge(replace(job, signal=replace(job.signal, id=OTHER)), "bad")
    with pytest.raises(PermissionError):
        replace(service, verify_receipt=None).acknowledge(job, "bad")
    with pytest.raises(PermissionError):
        replace(service, ops=other).acknowledge(job, "bad")
    assert replace(service).acknowledge(job, "ack") == NOW
    clock[0] += timedelta(minutes=1)
    assert replace(service).acknowledge(job, "ack") == NOW
    assert service.acknowledge(job, "again") == NOW
    assert service.status(grant, REF, 1).received_at == NOW
    assert replace(service).poll() == []
    assert not replace(service, ops=other).routes()
    assert len(calls) == 1


@pytest.mark.integration
def test_server_permission_registration_and_store_must_all_agree(connected):
    service, other, grant, registry, clock, calls = connected
    for blocked in [
        replace(service, allow=None),
        replace(service, allow=lambda *args: 1),
        replace(service, bind=None),
        replace(service, verify_receipt=None),
        replace(service, ops=other),
        replace(service, ops=replace(service.ops, user=AuthenticatedUser(OTHER))),
    ]:
        with pytest.raises((PermissionError, StoreNotFoundError)):
            blocked.register(grant, "enrol")
    assert not service.routes()
    original = registry[DEVICE]
    for changed in [
        replace(original, enabled=False),
        replace(original, consented=False),
        replace(original, registration=replace(grant, endpoint=OTHER)),
    ]:
        registry[DEVICE] = changed
        with pytest.raises(PermissionError):
            service.register(grant, "enrol")
    assert not service.routes()
    registry[DEVICE] = original
    service.register(grant, "enrol")
    book_due(service)
    blocked = replace(service, allow=lambda ctx, action, *args: action != "send")
    assert blocked.poll() == ["manual"]
    assert not calls


@pytest.mark.integration
def test_reregister_does_not_get_old_signals_even_when_application_clock_is_frozen(connected):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "first")
    old = service.routes()[0]
    book_due(service)
    service.ops.release_due()
    service.revoke(grant, "off")
    assert service.routes() == ()
    with pytest.raises(BusinessRejected):
        service.register(grant, "replay")
    next_grant = replace(grant, generation=2, endpoint=OTHER)
    registry[DEVICE] = replace(registry[DEVICE], registration=next_grant)
    with pytest.raises(KeyReused):
        service.register(next_grant, "first")
    service.register(next_grant, "again")
    service.revoke(grant, "off")  # Replay of the old withdrawal must not revoke the new grant.
    assert Relay(service.ops, old).poll() == ["manual"]
    assert service.poll() == []  # The new generation never claims pre-registration notifications.
    assert not calls
    book_due(service, 1)
    assert replace(service).poll() == ["confirmed"]
    assert [job.registration for _, job in calls] == [next_grant]
    assert calls[0][1].signal.version == 2
    service.revoke(next_grant, "withdraw")
    with pytest.raises(PermissionError):
        service.acknowledge(calls[0][1], "stale")


@pytest.mark.integration
@pytest.mark.parametrize("action", ["move", "cancel", "revoke", "disable", "withdraw", "rotate"])
def test_changes_during_sdk_binding_block_the_stale_claim(connected, action):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "enrol")
    book_due(service)

    def bind(store, device):
        endpoint = registry[device]
        if action in ("move", "cancel"):
            service.ops.book(
                Booking(store, REF, 1, NOW + timedelta(hours=2), cancel=action == "cancel"),
                "change",
            )
        if action == "revoke":
            service.revoke(grant, "off")
        if action == "disable":
            return replace(endpoint, enabled=False)
        if action == "withdraw":
            return replace(endpoint, consented=False)
        if action == "rotate":
            return replace(endpoint, registration=replace(grant, endpoint=OTHER))
        return endpoint

    assert replace(service, bind=bind).poll() == ["manual"]
    assert not calls
    assert service.poll() == []


@pytest.mark.integration
@pytest.mark.parametrize("crash", [True, False])
def test_restart_only_looks_up_the_original_send_after_lost_response(connected, crash):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "enrol")
    book_due(service)

    class Interrupted(BaseException):
        pass

    def interrupted(job):
        calls.append(("send", job))
        if crash:
            raise Interrupted
        raise TimeoutError("private provider detail")

    registry[DEVICE] = replace(registry[DEVICE], send=interrupted)
    if crash:
        with pytest.raises(Interrupted):
            service.poll()
    else:
        assert service.poll() == ["unknown"]
    job = calls[0][1]
    with pytest.raises(BusinessRejected, match="NOT_SENT"):
        service.acknowledge(job, "ack")
    clock[0] += timedelta(minutes=1)
    assert replace(service).poll() == ["confirmed"]
    assert calls == [("send", job), ("check", job)]
    assert service.status(grant, REF, 1).received_at is None
    assert replace(service).acknowledge(job, "ack") == clock[0]
    assert not service.poll()


@pytest.mark.integration
def test_unresolved_lookup_and_late_receipt_never_replay_a_send(connected):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "enrol")
    book_due(service)

    def uncertain(job):
        calls.append(("attempt", job))
        raise TimeoutError

    registry[DEVICE] = replace(registry[DEVICE], send=uncertain, check=uncertain)
    assert service.poll() == ["unknown"]
    clock[0] += timedelta(minutes=1)
    assert replace(service).poll() == ["manual"]
    assert service.status(grant, REF, 1).state == "manual"
    assert len(calls) == 2 and calls[0] == calls[1]
    assert not service.poll()
    service.ops.book(Booking(grant.store, REF, 1, NOW, cancel=True), "cancel")
    with pytest.raises((PermissionError, BusinessRejected)):
        service.acknowledge(calls[0][1], "ack")


@pytest.mark.integration
def test_two_stores_share_the_same_device_and_reservation_ids_without_sharing_evidence(connected):
    service, other, grant, registry, clock, calls = connected
    second = replace(grant, store=other.store)
    other_service = replace(
        service,
        ops=replace(other, clock=lambda: clock[0]),
        bind=lambda s, d: replace(registry[d], registration=second),
    )
    service.register(grant, "same")
    other_service.register(second, "same")
    first = book_due(service)
    assert read_schedule(other_service.ops, REF) is None
    assert service.poll() == ["confirmed"]
    assert other_service.status(second, REF, 1).state is None
    book_due(other_service)
    assert other_service.poll() == ["confirmed"]
    assert calls[0][1].key != calls[1][1].key
    service.acknowledge(calls[0][1], "ack")
    assert other_service.status(second, REF, 1).received_at is None
    moved = service.ops.book(Booking(grant.store, REF, 1, first.at, minutes=10), "move")
    assert read_schedule(service.ops, REF) == moved
    assert moved.due == NOW + timedelta(minutes=20)
    with pytest.raises(BusinessRejected, match="STALE"):
        service.acknowledge(calls[0][1], "late")
    cancelled = service.ops.book(Booking(grant.store, REF, 2, first.at, cancel=True), "cancel")
    assert read_schedule(service.ops, REF) == cancelled and cancelled.due is None
    assert read_schedule(other_service.ops, REF).version == 1
    assert service.status(grant, REF, 1).received_at == NOW


@pytest.mark.integration
def test_revoked_or_replaced_device_does_not_lookup_or_retry_an_uncertain_send(connected):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "first")
    book_due(service)

    def lost(job):
        calls.append(("send", job))
        raise TimeoutError

    registry[DEVICE] = replace(registry[DEVICE], send=lost)
    assert service.poll() == ["unknown"]
    clock[0] += timedelta(minutes=1)
    registry[DEVICE] = replace(registry[DEVICE], consented=False)
    assert replace(service).poll() == ["manual"]
    assert len(calls) == 1
    replace(service, bind=None).revoke(grant, "stop")
    assert not service.routes()


@pytest.mark.parametrize("result", ["rejected", "not_delivered"])
def test_explicit_failure_never_inherits_another_channels_retry_budget(result):
    endpoint = Endpoint(GRANT, True, True, lambda job: Reply(job, result), pytest.fail)
    assert endpoint.invoke(NOTICE, lookup=False) == "manual"


def test_notice_cannot_cross_stores_or_change_topic_or_use_untyped_identifiers():
    for signal in [
        replace(NOTICE.signal, store=OTHER),
        replace(NOTICE.signal, id="invalid"),
        replace(NOTICE.signal, topic="order.ready"),
        replace(NOTICE.signal, version=True),
    ]:
        with pytest.raises(ValueError):
            Notice(GRANT, signal)
    with pytest.raises(ValueError):
        replace(GRANT, endpoint="not-an-opaque-id")


def test_persisted_registration_can_only_be_restored_under_its_own_store_and_device():
    saved = dumps((GRANT.identity, NOW, NOW, True))
    value = loads(json.loads(saved), STORE)
    assert Enrolment.decode(STORE, DEVICE, value) == Enrolment(GRANT, NOW, NOW, True)
    for store, device in [(OTHER, DEVICE), (STORE, OTHER)]:
        with pytest.raises(PermissionError):
            Enrolment.decode(store, device, value)


@pytest.mark.integration
@pytest.mark.parametrize("action", ["register", "send", "ack"])
def test_permission_is_rechecked_after_resolving_the_provider_binding(connected, action):
    service, _, grant, registry, _, calls = connected
    allowed = True

    def bind(store, device):
        nonlocal allowed
        allowed = False
        return registry[device]

    changed = replace(
        service,
        allow=lambda ctx, operation, *args: operation != action or allowed,
        bind=bind,
    )
    if action == "register":
        with pytest.raises(PermissionError):
            changed.register(grant, "register")
        assert not service.routes()
        return
    service.register(grant, "register")
    book_due(service)
    if action == "send":
        assert changed.poll() == ["manual"]
        assert not calls
        return
    assert service.poll() == ["confirmed"]
    with pytest.raises(PermissionError):
        changed.acknowledge(calls[0][1], "ack")
    assert service.status(grant, REF, 1).received_at is None


@pytest.mark.integration
def test_bad_device_record_cannot_block_valid_device_or_receive_its_notice(connected):
    service, other, grant, registry, clock, calls = connected
    service.register(grant, "active")
    with service.ops._open() as (_, tx):
        for n, row in enumerate(
            [
                ("invalid",),
                (grant.identity, None, None, True),
                ((other.store, UUID(int=1002), 1, grant.endpoint), NOW, NOW, True),
                (
                    (grant.store, UUID(int=1003), 1, grant.endpoint),
                    NOW,
                    NOW.replace(tzinfo=None),
                    True,
                ),
            ]
        ):
            tx.save(tx.store, "push-device", UUID(int=1000 + n), row)
    book_due(service)
    assert service.poll() == ["confirmed"]
    assert [job.registration for _, job in calls] == [grant]
    assert service.poll() == []


@pytest.mark.integration
def test_pos_evidence_separates_delivery_receipt_and_revocation(connected):
    from restaurant.access.public import Permission
    from restaurant.workflows.order_evidence import ReminderAccess, _reminder

    service, other, grant, _, _, calls = connected
    ops = service.ops
    access = ReminderAccess(lambda ctx, session: grant, service.allow)

    def read(binding=access):
        with ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx):
            return _reminder(ops, ctx, tx, REF, DEVICE, binding)

    service.register(grant, "grant")
    book_due(service)
    assert read()["state"] == "waiting"
    assert ops.release_due()[0].ref == REF
    assert read()["state"] == "queued"
    assert service.poll() == ["confirmed"]
    assert read() == dict(state="confirmed", version=1, received_at=None)
    service.acknowledge(calls[0][1], "ack")
    assert read()["received_at"] == NOW
    denied = dict(state="unavailable", version=1, received_at=None)
    assert read(None) == denied
    assert read(replace(access, allow=lambda *args: False)) == denied
    assert read(replace(access, target=lambda *_: replace(grant, store=other.store))) == denied
    service.revoke(grant, "revoke")
    assert read() == denied
    assert len(calls) == 1
