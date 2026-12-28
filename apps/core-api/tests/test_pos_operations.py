from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.inventory.public import Ingredient, Recipe
from restaurant.orders.public import Edit
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.operation_closing import PinEvidence
from sqlalchemy import text

pytestmark = pytest.mark.integration


def other_store_order(client, members, unit_of_work, migrator_engine):
    """Persist a second store's real sale, booking and slip in the same test database."""
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.workflows.reservations import Booking
    from restaurant.workflows.slips import Issue

    store, owner = members["other"], members["both"]
    with migrator_engine.begin() as db:
        db.execute(
            text("UPDATE access.memberships SET role='owner' WHERE store_id=:s AND user_id=:u"),
            {"s": store, "u": owner},
        )
    token = DevTokens(SecretStr("t" * 40)).issue(owner)

    def add(path, body):
        res = client.post(
            f"/v1/stores/{store}/" + path,
            headers={"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())},
            json=body,
        )
        assert res.status_code == 201
        return UUID(res.json()["id"])

    item = add("menu-items", {"name": "B", "price": {"currency": "KRW", "amount": 23000}})
    order = add("orders", {"items": [{"menu_item_id": str(item), "quantity": 1}]})
    rules = ProductionMap(store, {(item, ()): ("L", 1)}, {item: True}, {("도우", "g"): 1800})
    ops = Operations(
        StoreAccess(unit_of_work),
        AuthenticatedUser(owner),
        store,
        rules,
        can_issue=lambda ctx: ctx.user.id == owner,
    )
    ops.publish(Recipe(store, "L", 1, (Ingredient("도우", "g", 415),)), "recipe")
    ops.prepare(order)
    ops.reserve_order(Booking(store, order, 0, datetime.now(UTC) + timedelta(hours=2)), "book")
    slip = ops.issue(Issue(store, order, "kitchen"), "slip-first")
    assert ops.pending_reservations()["items"][0]["reservation"].ref == order
    assert ops.slip_history(order)[0].slip.id == slip.id
    return order, ops


def test_registered_pos_current_order_reservation_approved_change_and_closing(
    catalog, members, unit_of_work, migrator_engine
):
    from core_api.rest.pos_operations import Decision, Desk, create_pos_router

    client, root = catalog

    def create(url, body):
        response = client.post(root + url, headers={"Idempotency-Key": str(uuid4())}, json=body)
        assert response.status_code == 201
        return UUID(response.json()["id"])

    store, actor = members["store"], members["owner"]
    item = create("/menu-items", {"name": "피자", "price": {"amount": 20000, "currency": "KRW"}})
    order = create("/orders", {"items": [{"menu_item_id": str(item), "quantity": 2}]})
    rules = ProductionMap(
        store,
        {(item, ()): ("L", 1)},
        {item: True},
        {("도우", "g"): 1800},
        preparation_minutes={item: 12},
    )
    ops = Operations(StoreAccess(unit_of_work), AuthenticatedUser(actor), store, rules)
    session = uuid4()
    live = [True]
    pin = [False]
    approved = {}
    slips_allowed = [False]

    def evidence(target):
        now = datetime.now(UTC)
        return (
            PinEvidence(target, now - timedelta(seconds=2), now + timedelta(seconds=10))
            if pin[0]
            else None
        )

    desk = Desk(
        rules,
        resolve=lambda request, user: session if user == actor else None,
        active=lambda s, u, token: live[0] and (s, u, token) == (store, actor, session),
        lookup=approved.get,
        pin=evidence,
        can_read_slips=lambda ctx: slips_allowed[0] and ctx.user.id == actor,
    )
    client.app.include_router(create_pos_router(desk))
    path = f"{root}/desk/orders/{order}"
    with migrator_engine.begin() as db:
        assert db.scalar(text("select current_database()")) == "kino_test"
        db.execute(
            text(
                (
                    Path(__file__).resolve().parents[3] / "deploy/optional/store_operations.sql"
                ).read_text()
            )
        )
    try:
        assert client.get(path).status_code == 409
        ops.publish(Recipe(store, "L", 1, (Ingredient("도우", "g", 415),)), "recipe")
        current = ops.prepare(order)
        assert client.get(path).json()["total"] == 40000
        url = path + "/reservation"
        headers = {"Idempotency-Key": "book"}
        data = {"at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(), "version": 0}
        foreign = path.replace(str(store), str(members["other"]))
        assert client.post(foreign + "/reservation", json=data, headers=headers).status_code == 403
        live[0] = False
        assert client.post(url, json=data, headers=headers).status_code == 403
        live[0] = True
        assert client.get(path).json()["reservation"] is None
        from restaurant.workflows.slips import Issue

        scope = {"X-Kino-Session": str(session)}
        stale = {"X-Kino-Session": str(uuid4())}
        history = path + "/slips"
        assert client.get(url, headers=stale).status_code == 403
        assert client.post(url, json=data, headers=headers | stale).status_code == 403
        assert client.get(url, headers=scope).json() == {
            "store": str(store),
            "order": str(order),
            "cancelled": False,
            "reservation": None,
        }
        assert client.get(history, headers=scope).status_code == 403
        slips_allowed[0] = True
        assert client.get(history, headers=scope).json()["entries"] == []
        issuer = replace(ops, can_issue=lambda ctx: ctx.user.id == actor)
        original = issuer.issue(Issue(store, order, "kitchen"), "slip-first")
        from restaurant.workflows.operation_slips import CopyDesk

        copies = CopyDesk(
            issuer,
            confirm=lambda ctx, last, status, key: (
                last == original and status == "unknown" and key == "slip-again"
            ),
        )
        copy = copies.issue(Issue(store, order, "kitchen", original.id), "slip-again")
        from restaurant.shared.idempotency import BusinessRejected

        with pytest.raises(BusinessRejected):
            issuer.issue(Issue(store, order, "kitchen", copy.id), "chain")
        assert client.get(foreign + "/slips", headers=scope).status_code == 403
        assert client.get(history, headers=stale).status_code == 403
        response = client.get(history, headers=scope)
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "store": str(store),
            "order": str(order),
            "entries": [
                dict(
                    id=str(row.id),
                    original_id=str(original.id),
                    kind="kitchen",
                    action=action,
                    attempt=index,
                    version=1,
                    status="unknown",
                )
                for index, (row, action) in enumerate(
                    ((original, "original"), (copy, "reprint")), 1
                )
            ],
        }
        live[0] = False
        assert client.get(history, headers=scope).status_code == 403
        live[0] = True
        assert client.post(url, json=data, headers=headers).status_code == 200
        assert client.post(url, json=data, headers=headers).json()["version"] == 1
        assert client.get(path).json()["reservation"]["version"] == 1
        assert client.get(url, headers=scope).json()["reservation"]["version"] == 1
        change = dict(data, version=1, minutes=15)
        update = client.post(url, json=change, headers=scope | {"Idempotency-Key": "change"})
        assert update.json()["version"] == 2
        assert (
            client.post(url, json=change, headers={"Idempotency-Key": "stale"}).status_code == 409
        )
        assert client.get(url, headers=scope).json()["reservation"] == update.json()
        queue = root + "/desk/reservations"
        other, other_ops = other_store_order(client, members, unit_of_work, migrator_engine)
        from restaurant.workflows.stock_closing import StockClosing

        a_stock = StockClosing(ops, allow=lambda *_: True, writes_enabled=True)
        b_stock = replace(a_stock, ops=other_ops)
        b_sheet = b_stock.sheet(("도우", "g"))
        with pytest.raises(PermissionError):
            a_stock.count(b_sheet, 1, key="foreign")
        assert b_stock.sheet(b_sheet[1]) == b_sheet
        b_copy = other_ops.slip_history(other)[0].slip
        b_desk = CopyDesk(other_ops)
        assert b_desk.page(other, b_copy.id).label == "원본"
        with pytest.raises(PermissionError):
            copies.page(other, b_copy.id)
        with pytest.raises(PermissionError):
            b_desk.page(order, copy.id)
        checks = path + "/evidence"
        trail = path + "/trail"
        reminders = root + "/desk/reminders"
        for route in (url, history, queue, checks, trail, reminders):
            assert client.get(route).status_code == 403
            assert client.get(route, headers=list(scope.items()) * 2).status_code == 403
        for route in (url, history, checks, trail):
            denied = client.get(route.replace(str(order), str(other)), headers=scope)
            assert denied.status_code == 404
            assert str(other) not in denied.text
        assert client.get(history, headers=scope).json() == response.json()
        assert client.get(url, headers=scope).json()["reservation"] == update.json()
        assert client.get(trail, headers=stale).status_code == 403
        assert client.get(trail + "?version=1", headers=scope).status_code == 403
        assert client.get(foreign + "/trail", headers=scope).status_code == 403
        assert client.get(trail, headers=scope).json() == dict(
            store=str(store), order=str(order), version=1, items=[]
        )
        assert client.get(checks, headers=stale).status_code == 403
        before = client.get(checks, headers=scope)
        assert before.headers["cache-control"] == "no-store"
        assert before.json()["collection"] == "unpaid"
        assert before.json()["reminder"] == dict(version=2, state="waiting", received_at=None)
        assert before.json()["ready"] == dict(version=1, state="none", attempts=0)
        assert client.get(reminders, headers=stale).status_code == 403
        alerts = client.get(reminders, headers=scope)
        assert alerts.headers["cache-control"] == "no-store"
        assert alerts.json()["items"] == [
            dict(
                client.get(queue, headers=scope).json()["items"][0],
                order_version=1,
                preparation=dict(base_minutes=12, unfinished_pies=2, extra_minutes=0),
            )
        ]
        assert alerts.json()["items"][0]["reservation"]["version"] == 2
        assert "preparation" not in other_ops.reservation_reminders()["items"][0]
        with pytest.raises(PermissionError):
            replace(ops, user=AuthenticatedUser(members["staff"])).reservation_reminders()
        assert client.get(queue, headers=stale).status_code == 403
        assert client.get(queue, headers=scope).json() == {
            "store": str(store),
            "more": False,
            "items": [
                {
                    "number": current.sale.order.number,
                    "cancelled": False,
                    "reservation": update.json(),
                }
            ],
        }
        assert (
            client.post(
                url, json=dict(data, version=2, cancel=True), headers={"Idempotency-Key": "cancel"}
            ).json()["due"]
            is None
        )
        assert client.get(queue, headers=scope).json()["items"] == []
        assert client.get(reminders, headers=scope).json()["items"] == []
        # A due reminder is no longer pending once released, without cancelling its order.
        later = replace(other_ops, clock=lambda: datetime.now(UTC) + timedelta(hours=3))
        assert [entry.ref for entry in later.release_due()] == [other]
        assert other_ops.read_order(other)["reservation"].released is True
        assert other_ops.pending_reservations()["items"] == []
        # A worker release is not a human acknowledgement. Keep the latest revision visible.
        assert later.reservation_reminders()["items"][0]["reservation"].released
        assert client.get(reminders, headers=scope).json()["items"] == []
        from restaurant.orders.public import Cancel, CancelPolicy
        from restaurant.workflows.order_trail import order_trail

        # Store B has its own approved cancellation with a non-public reason.
        other_ops.start(other, 1, "cook-b")
        other_cancel = Cancel(members["other"], other, 1, (1,), "test-reason", True)
        replace(
            other_ops,
            policy=CancelPolicy(frozenset({"test-reason"}), "order_day"),
            approve=lambda target: target.command == other_cancel,
        ).modify(other_cancel, "other-cancel")
        (hold,) = b_stock.pending()
        assert a_stock.pending() == ()
        with pytest.raises(PermissionError):
            a_stock.resolve(hold, "used", key="foreign-hold")
        assert b_stock.pending() == (hold,)
        assert other_ops.reservation_reminders()["items"] == []
        other_trail = order_trail(other_ops, other)
        assert other_trail["items"][0]["action"] == "cancel"
        assert other_trail["items"][0]["after_quantity"] == 0
        assert "test-reason" not in str(other_trail)
        assert client.get(trail.replace(str(order), str(other)), headers=scope).status_code == 404
        edit = Edit(store, order, 1, (1,), (), 20000)
        reference = uuid4()
        from restaurant.workflows.order_changes import OwnerPinTarget

        command = Decision(
            store,
            actor,
            session,
            edit,
            datetime.now(UTC) + timedelta(minutes=1),
            OwnerPinTarget(actor, edit, current.sale.order, current.ticket, ops.quote(edit)),
        )
        approved[reference] = replace(command, session=uuid4())
        url = path + "/apply"

        def apply():
            return client.post(
                url, json={"reference": str(reference)}, headers={"Idempotency-Key": str(reference)}
            )

        assert apply().status_code == 403
        approved[reference] = replace(command, store=members["other"])
        assert apply().status_code == 403
        approved[reference] = command
        assert (
            client.post(
                foreign + "/apply",
                json={"reference": str(reference)},
                headers={"Idempotency-Key": str(reference)},
            ).status_code
            == 403
        )
        assert client.get(path).json()["total"] == 40000
        assert apply().status_code == 204
        assert apply().status_code == 204
        assert client.get(path).json()["total"] == 20000
        receipt = client.get(trail, headers=scope)
        assert receipt.headers["cache-control"] == "no-store"
        assert str(actor) not in receipt.text and str(reference) not in receipt.text
        (entry,) = receipt.json()["items"]
        assert datetime.fromisoformat(entry.pop("at")).utcoffset() is not None
        assert entry == dict(
            version=2,
            action="edit",
            before_total=40000,
            after_total=20000,
            before_quantity=2,
            after_quantity=1,
            staff_done=False,
            waste=None,
        )
        assert client.get(path.replace(str(store), str(members["other"]))).status_code == 403
        closing = root + "/desk/closing/" + str(current.sale.bill.order_day)
        assert client.get(closing).status_code == 403
        pin[0] = True
        assert client.get(closing.replace(str(store), str(members["other"]))).status_code == 403
        assert client.get(closing).json()["total"] == 20000
        from restaurant.orders.public import Confirmation
        from restaurant.shared.money import Money

        reference = uuid4()
        payment = Confirmation(
            store,
            order,
            uuid4(),
            2,
            current.sale.bill.order_day,
            "cash",
            Money.won(10000),
            True,
            displayed_total=Money.won(20000),
        )
        expired = replace(
            command, command=payment, target=None, expires=datetime.now(UTC) - timedelta(minutes=1)
        )
        approved[reference] = expired
        assert apply().status_code == 403
        approved[reference] = replace(expired, expires=datetime.now(UTC) + timedelta(minutes=1))
        assert apply().status_code == 204
        assert apply().status_code == 204
        assert client.get(path).json()["outstanding"] == 10000
        assert client.get(path).json()["collection"] == "partial"
        result = client.get(checks, headers=scope).json()
        assert result["store"] == str(store) and result["order"] == str(order)
        assert result["collection"] == "partial" and result["outstanding"] == 10000
        assert result["reminder"] == dict(version=3, state="cancelled", received_at=None)
        assert result["history"] == [
            dict(
                collected=str(payment.collected),
                method="cash",
                amount=10000,
                corrected=False,
                effective=True,
            )
        ]
        assert str(actor) not in str(result) and str(payment.reference) not in str(result)
        assert client.get(checks, headers=scope).json() == result
        assert client.get(trail, headers=scope).json() == receipt.json()
        # Replace the original cash receipt, then collect the remainder by external card.
        for command_part in (
            replace(payment, version=3, correct=True, amount=Money.won(6000)),
            replace(
                payment,
                reference=uuid4(),
                version=4,
                method="external_card",
                amount=Money.won(14000),
            ),
        ):
            reference = uuid4()
            approved[reference] = replace(
                expired, command=command_part, expires=datetime.now(UTC) + timedelta(minutes=1)
            )
            assert apply().status_code == 204
        settled = client.get(checks, headers=scope).json()
        assert settled["collection"] == "confirmed" and settled["outstanding"] == 0
        assert [
            (r["amount"], r["method"], r["corrected"], r["effective"]) for r in settled["history"]
        ] == [
            (10000, "cash", False, False),
            (6000, "cash", True, True),
            (14000, "external_card", False, True),
        ]
        assert (
            sum(row["amount"] for row in settled["history"] if row["effective"]) == settled["total"]
        )

        # Prepaid is an independent source, never a direct POS collection.
        prepaid = create("/orders", {"items": [{"menu_item_id": str(item), "quantity": 1}]})
        sale = ops.prepare(prepaid).sale
        with ops._open() as (_, tx):
            tx.save(store, "sale", prepaid, replace(sale, bill=replace(sale.bill, prepaid=True)))
        prepaid_path = checks.replace(str(order), str(prepaid))
        app = client.get(prepaid_path, headers=scope).json()
        assert (
            app["collection"] == "app_prepaid" and app["history"] == [] and app["outstanding"] == 0
        )
        from restaurant.workflows.order_evidence import order_evidence

        with pytest.raises(PermissionError):
            order_evidence(
                replace(ops, user=AuthenticatedUser(members["staff"])), prepaid, session, None
            )
        live[0] = False
        assert client.get(closing).status_code == 403
        assert apply().status_code == 403
        assert client.get(path).status_code == 403
        assert client.get(trail, headers=scope).status_code == 403
    finally:
        with migrator_engine.begin() as db:
            db.exec_driver_sql("DROP SCHEMA kino_ops CASCADE")
