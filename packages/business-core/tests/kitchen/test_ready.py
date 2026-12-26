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
