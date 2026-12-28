"""Opt-in registered POS reads and confirmation references. Never accepts a PIN or a paid flag."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from kino_contracts.desk import (
    DeskHistory,
    DeskQueue,
    DeskReminders,
    DeskReservation,
    OrderEvidence,
    OrderTrail,
    ReservationRequest,
)
from pydantic import BaseModel, ConfigDict
from restaurant.access.public import Role
from restaurant.orders.public import Cancel, CancelPolicy, Confirmation, Edit
from restaurant.shared.clock import utc_now
from restaurant.shared.idempotency import (
    BusinessRejected,
    InvalidKey,
    KeyReused,
    ResultUnavailable,
    validate_key,
)
from restaurant.workflows.operating import Operations, ProductionMap
from restaurant.workflows.operation_bridge import BridgeRead
from restaurant.workflows.operation_closing import ClosingDesk
from restaurant.workflows.order_changes import OwnerPinTarget
from restaurant.workflows.order_evidence import ReminderAccess, order_evidence
from restaurant.workflows.order_trail import order_trail
from restaurant.workflows.reservations import Booking, Schedule

from core_api.dependencies import CurrentUserDep, StoreAccessDep
from core_api.rest.keyed import Key


@dataclass(frozen=True)
class Decision:
    """Immutable reference supplied by a trusted verifier, never deserialized from HTTP."""

    store: UUID
    actor: UUID
    session: UUID
    command: Edit | Cancel | Confirmation
    expires: datetime
    target: OwnerPinTarget | None = None


@dataclass(frozen=True)
class Desk:
    rules: ProductionMap
    resolve: Callable[[Request, UUID], UUID | None]
    active: Callable[[UUID, UUID, UUID], bool]
    lookup: Callable[[UUID], Decision | None] | None = None
    pin: Callable | None = None
    cancellation: CancelPolicy | None = None
    can_read_slips: Callable | None = None
    reminders: ReminderAccess | None = None
    bridge_read: BridgeRead | None = None


class Line(BaseModel):
    item: UUID
    quantity: int
    unit_price: int


class DeskOrder(BaseModel):
    order: UUID
    version: int
    cancelled: bool
    total: int
    ticket: str
    ticket_version: int
    outstanding: int
    collection: str
    collection_version: int
    reservation: Schedule | None
    lines: list[Line]


class Closing(BaseModel):
    store: UUID
    day: date
    total: int


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reference: UUID


def _key(keys):
    if keys is None or len(keys) != 1:
        raise HTTPException(422)
    validate_key(keys[0])
    return keys[0]


def create_pos_router(desk: Desk):
    router = APIRouter(prefix="/v1/stores/{store_id}/desk")

    @contextmanager
    def opened(store, user, access, request, response, *, bound=False):
        response.headers["Cache-Control"] = "no-store"
        if store != desk.rules.store or request.scope["query_string"]:
            raise HTTPException(403)
        try:
            session = desk.resolve(request, user.id)

            expected = request.headers.getlist("x-kino-session")
            if (bound or expected) and expected != [str(session)]:
                raise PermissionError

            def clock():
                if type(session) is not UUID or desk.active(store, user.id, session) is not True:
                    raise PermissionError
                return utc_now()

            clock()
            yield Operations(access, user, store, desk.rules, clock=clock), session
            if request.method == "GET":
                clock()
        except PermissionError:
            raise HTTPException(403) from None
        except (BusinessRejected, ResultUnavailable, KeyReused):
            raise HTTPException(409) from None
        except (InvalidKey, OverflowError):
            raise HTTPException(422) from None

    @router.get("/orders/{order}", response_model=DeskOrder)
    def current(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response) as (ops, _):
            return ops.read_order(order)

    @router.get("/orders/{order}/trail", response_model=OrderTrail)
    def trail(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, _):
            result = order_trail(ops, order)
            if result is None:
                raise HTTPException(404)
            return result

    @router.get("/orders/{order}/evidence", response_model=OrderEvidence)
    def evidence(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, session):
            result = order_evidence(ops, order, session, desk.reminders)
            if result is None:
                raise HTTPException(404)
            return result

    @router.get("/reminders", response_model=DeskReminders, response_model_exclude_unset=True)
    def reminders(
        store_id: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, _):
            return ops.reservation_reminders()

    @router.get("/reservations", response_model=DeskQueue)
    def pending(
        store_id: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, _):
            return ops.pending_reservations()

    @router.get("/orders/{order}/reservation", response_model=DeskReservation)
    def reservation(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, _):
            try:
                row = ops.read_order(order)
            except ResultUnavailable:
                raise HTTPException(404) from None
            return dict(
                store=store_id,
                order=order,
                cancelled=row["cancelled"],
                reservation=row["reservation"],
            )

    @router.get(
        "/orders/{order}/slips", response_model=DeskHistory, response_model_exclude_unset=True
    )
    def history(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response, bound=True) as (ops, _):
            if desk.can_read_slips is None:
                raise PermissionError
            rows = replace(ops, can_issue=desk.can_read_slips).slip_history(order)
            statuses = (
                desk.bridge_read.statuses(ops, order, rows, desk.can_read_slips)
                if desk.bridge_read and rows
                else {}
            )
            if not rows and ops.read(order) is None:
                raise HTTPException(404)
            return dict(
                store=store_id,
                order=order,
                entries=[
                    dict(
                        id=row.slip.id,
                        original_id=row.original_id,
                        kind=row.slip.content.kind,
                        action=row.action,
                        attempt=row.attempt,
                        version=row.slip.content.version,
                        status=row.slip.status,
                        **(
                            {"device_status": statuses[row.slip.id]}
                            if row.slip.id in statuses
                            else {}
                        ),
                    )
                    for row in rows
                ],
            )

    @router.post("/orders/{order}/reservation")
    def book(
        store_id: UUID,
        order: UUID,
        data: ReservationRequest,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
        keys: Key = None,
    ) -> Schedule:
        with opened(store_id, user, access, request, response) as (ops, _):
            request_key = _key(keys)
            command = Booking(store_id, order, data.version, data.at, data.minutes, data.cancel)
            return ops.reserve_order(command, request_key)

    @router.post("/orders/{order}/apply", status_code=204)
    def apply(
        store_id: UUID,
        order: UUID,
        data: Approval,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
        keys: Key = None,
    ):
        with opened(store_id, user, access, request, response) as (ops, session):
            key = _key(keys)
            if desk.lookup is None or key != str(data.reference):
                raise PermissionError
            decision = desk.lookup(data.reference)
            if (
                type(decision) is not Decision
                or (decision.store, decision.actor, decision.session)
                != (store_id, user.id, session)
                or decision.expires.utcoffset() is None
                or decision.expires <= ops.clock()
            ):
                raise PermissionError
            cmd = decision.command
            if type(cmd) not in (Confirmation, Edit, Cancel) or (cmd.store, cmd.order) != (
                store_id,
                order,
            ):
                raise PermissionError

            def valid():
                return desk.lookup(data.reference) == decision and ops.clock() < decision.expires

            if type(cmd) is Confirmation:
                replace(ops, can_collect=lambda ctx, c: c == cmd and valid()).collect(cmd, key)
            else:
                target = decision.target
                if (
                    type(target) is not OwnerPinTarget
                    or target.actor != user.id
                    or target.command != cmd
                ):
                    raise PermissionError
                replace(
                    ops, policy=desk.cancellation, approve=lambda t: t == target and valid()
                ).modify(cmd, key, target.preview)
            return Response(status_code=204, headers={"Cache-Control": "no-store"})

    @router.get("/closing/{day}", response_model=Closing)
    def closing(
        store_id: UUID,
        day: date,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with opened(store_id, user, access, request, response) as (ops, session):
            totals = ClosingDesk(
                ops,
                session,
                lambda ctx, _: (
                    ctx.role == Role.OWNER and desk.active(store_id, user.id, session) is True
                ),
                desk.pin,
            ).read(store_id, day)
            return dict(store=store_id, day=day, total=totals.total.amount)

    return router
