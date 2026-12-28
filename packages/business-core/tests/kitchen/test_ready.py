from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from restaurant.integrations.public import links
from restaurant.shared.idempotency import BusinessRejected, KeyReused
from restaurant.workflows.ready_notice import Fulfillment, Request, notify
from restaurant.workflows.ticket import Ticket

from fixtures.atomic import Store

A, B, ORDER, USER, SHOP = (UUID(int=n) for n in range(1, 6))
AT = datetime(2026, 1, 1, 18, tzinfo=UTC)


def prepare(owner="platform", kind="delivery", app=True):
    db = Store(
        {(A, USER), (B, USER)},
        AT,
        origin=AT,
        confirmed=(),
        routes={},
        tickets={},
        enabled=set(),
        outcome="confirmed",
        jitter=0,
    )
    for store in (A, B):
        source = links.Source(store, "baemin", "42", SHOP, date(2026, 1, 1)) if app else None
        if source:
            db.settings["confirmed"] += (links.Link(source, ORDER, 1),)
            links.receive(db.session(store, USER), source, 1, "register")
        db.settings["routes"][store, ORDER] = Fulfillment(store, ORDER, 1, kind, owner, source)
        db.settings["tickets"][store, ORDER] = Ticket(store, ORDER, 3, "baking", due=360)
        db.settings["enabled"].update({(store, "agency"), (store, "baemin")})
    return db


def run(db, action="timer", *, store=A, version=3, attempt=0, key="one", revision=1):
    return notify(
        db.session(store, USER), Request(store, ORDER, revision, version, action, attempt), key
    )


def test_k1_old_timer_blocked_after_extension_and_staff_only_once():
    db = prepare()
    db.settings["tickets"][A, ORDER] = Ticket(A, ORDER, 4, "baking", due=480)
    db.now = AT + timedelta(seconds=360)
    with pytest.raises(BusinessRejected):
        run(db)
    with pytest.raises(BusinessRejected):
        run(db, version=4, key="early")
    db.now += timedelta(seconds=60)
    db.settings["tickets"][A, ORDER] = Ticket(A, ORDER, 5, "done", due=480, actual=420)
    result = run(db, "staff", version=5, key="staff")
    assert result.status == "sent" and result.attempts == ("confirmed",)
    db.now += timedelta(seconds=60)
    with pytest.raises(BusinessRejected):
        run(db, version=4, key="late")
    assert len([k for k in db.rows if k[1] == "ready-intent"]) == 1


def test_k2_same_order_and_key_in_two_stores_replayed_once_after_staff_and_edit():
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    for store in (A, B):
        db.now = AT + timedelta(seconds=360)
        first = run(db, store=store)
        assert run(db, store=store) == first
        with pytest.raises(KeyReused):
            run(db, "staff", store=store)
        with pytest.raises(PermissionError):
            notify(
                db.session(B if store == A else A, USER),
                Request(store, ORDER, 1, 3, "timer"),
                "cross",
            )
        db.now = AT + timedelta(seconds=420)
        db.settings["tickets"][store, ORDER] = Ticket(store, ORDER, 4, "done", actual=420, due=360)
        db.settings["routes"][store, ORDER] = replace(
            db.settings["routes"][store, ORDER], revision=2
        )
        assert run(db, "staff", store=store, version=4, revision=2, key="staff") == first
    assert len([k for k in db.rows if k[1] == "ready-delivery"]) == 2


@pytest.mark.parametrize(
    "owner,kind,app,target",
    [
        ("platform", "delivery", True, "baemin"),
        ("store", "delivery", True, "agency"),
        ("store", "delivery", False, "agency"),
        ("customer", "takeout", True, "baemin"),
        ("customer", "takeout", False, "internal"),
        ("customer", "dine_in", False, "internal"),
    ],
)
def test_route_only_to_responsible_party(owner, kind, app, target):
    db = prepare(owner, kind, app)
    db.now = AT + timedelta(seconds=360)
    r = run(db)
    assert r.destination == target
    assert len(r.attempts) == int(target != "internal")


@pytest.mark.parametrize(
    "outcome,status", [("confirmed", "sent"), ("unavailable", "manual"), ("not_delivered", "retry")]
)
def test_k3_lost_response_needs_reconciliation(outcome, status):
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = "lost"
    assert run(db).status == "unknown"
    with pytest.raises(BusinessRejected):
        run(db, "retry", attempt=1, key="repeat")
    db.settings["outcome"] = outcome
    result = run(db, "reconcile", attempt=1, key="lookup")
    assert result.status == status and result.attempts == ("lost",)


def test_k3_retry_budget_and_target_recheck():
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = "not_delivered"
    r = run(db)
    for n in range(1, 4):
        with pytest.raises(BusinessRejected):
            run(db, "retry", key=str(n), attempt=n)
        db.now += timedelta(seconds=2 ** (n - 1))
        r = run(db, "retry", key=str(n), attempt=n)
    assert r.status == "manual" and len(r.attempts) == 4
    with pytest.raises(BusinessRejected):
        run(db, "retry", key="extra", attempt=4)
    db.settings["enabled"].clear()
    with pytest.raises(BusinessRejected):
        run(db, store=B)
    db.settings["enabled"].add((B, "baemin"))
    db.settings["confirmed"] = ()
    with pytest.raises(BusinessRejected):
        run(db, store=B)


def test_future_staff_measurement_and_redirected_retry_are_blocked():
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["tickets"][A, ORDER] = Ticket(A, ORDER, 4, "done", due=360, actual=420)
    with pytest.raises(BusinessRejected, match="NOT_READY"):
        run(db, "staff", version=4)
    db.now += timedelta(seconds=60)
    db.settings["outcome"] = "not_delivered"
    assert run(db, "staff", version=4).status == "retry"
    db.settings["routes"][A, ORDER] = replace(
        db.settings["routes"][A, ORDER], owner="store", revision=2
    )
    db.now += timedelta(seconds=2)
    with pytest.raises(BusinessRejected, match="MANUAL"):
        run(db, "retry", revision=2, version=4, attempt=1, key="again")
    assert len([k for k in db.rows if k[1] == "ready-delivery"]) == 1


@pytest.mark.parametrize("first,action", [("not_delivered", "retry"), ("lost", "reconcile")])
def test_current_redirect_requires_manual_review_even_if_route_changes_back(first, action):
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = first
    sent = run(db)
    route = db.settings["routes"][A, ORDER]
    db.settings["routes"][A, ORDER] = replace(route, owner="store", revision=2)
    db.now += timedelta(seconds=2)
    db.settings["outcome"] = "confirmed"
    for key in ["redirect", "redirect", "duplicate"]:
        with pytest.raises(BusinessRejected, match="MANUAL"):
            run(db, action, revision=2, attempt=1, key=key)
    db.settings["routes"][A, ORDER] = replace(route, revision=3)
    with pytest.raises(BusinessRejected):
        run(db, action, revision=3, attempt=1, key="back")
    row = db.load(A, "ready-delivery", (ORDER, 1, "baemin", "ready"))
    assert row.status == "manual" and row.attempts == sent.attempts and row.retry_at is None
    assert db.events.count((A, ORDER, "baemin", "check-ready")) == 1
    assert run(db, store=B).status == "sent"


@pytest.mark.parametrize("attempt,seconds", [(1, 0), (2, 2)])
def test_redirected_early_or_superseded_retry_cannot_freeze_valid_delivery(attempt, seconds):
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = "not_delivered"
    run(db)
    route = db.settings["routes"][A, ORDER]
    db.settings["routes"][A, ORDER] = replace(route, owner="store", revision=2)
    db.now += timedelta(seconds=seconds)
    with pytest.raises(BusinessRejected):
        run(db, "retry", revision=2, attempt=attempt, key="invalid")
    db.settings["routes"][A, ORDER] = replace(route, revision=3)
    db.now += timedelta(seconds=2)
    db.settings["outcome"] = "confirmed"
    assert run(db, "retry", revision=3, attempt=1, key="valid").status == "sent"
    assert not any(isinstance(event, tuple) and "check-ready" in event for event in db.events)


def test_redirect_audit_failure_rolls_back_hold_and_operator_notice(monkeypatch):
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = "lost"
    run(db)
    alert = (A, ORDER, "baemin", "check-ready")
    assert alert not in db.events
    db.settings["routes"][A, ORDER] = replace(db.settings["routes"][A, ORDER], owner="store")
    before = db.rows.copy(), db.keys.copy(), db.audit.copy(), db.events.copy()

    def fail(*args):
        assert db.events.count(alert) == 1
        assert db.load(A, "ready-delivery", (ORDER, 1, "baemin", "ready")).status == "manual"
        raise OSError("audit unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(db, "record", fail)
        with pytest.raises(OSError, match="audit unavailable"):
            run(db, "reconcile", attempt=1, key="redirect")
    assert (db.rows, db.keys, db.audit, db.events) == before
    with pytest.raises(BusinessRejected, match="MANUAL"):
        run(db, "reconcile", attempt=1, key="redirect")
    assert db.audit[-1] == (A, USER, "sim.ready", "MANUAL", db.now)
    assert db.events.count(alert) == 1


@pytest.mark.parametrize("redirect", [True, False])
def test_missing_retry_time_cannot_authorize_an_attempt_or_a_redirect(redirect):
    db = prepare()
    db.now = AT + timedelta(seconds=360)
    db.settings["outcome"] = "not_delivered"
    run(db)
    key = (ORDER, 1, "baemin", "ready")
    broken = replace(db.load(A, "ready-delivery", key), retry_at=None)
    db.save(A, "ready-delivery", key, broken)
    if redirect:
        db.settings["routes"][A, ORDER] = replace(db.settings["routes"][A, ORDER], owner="store")
    with pytest.raises(BusinessRejected):
        run(db, "retry", attempt=1, key="retry")
    assert db.load(A, "ready-delivery", key) == broken
    assert (A, ORDER, "baemin", "check-ready") not in db.events


@pytest.mark.parametrize("kind,expected", [("takeout", "pos"), ("dine_in", "hall")])
def test_walk_in_and_phone_never_use_customer_sms(kind, expected):
    route = Fulfillment(A, ORDER, 1, kind, "customer", None)
    assert route.target == expected


def test_unsupported_delivery_channel_requires_manual_verification():
    from restaurant.workflows.ready_notice import ready_target

    with pytest.raises(BusinessRejected, match="MANUAL"):
        ready_target("delivery", "platform", "other")
