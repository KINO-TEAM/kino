"""Opt-in registered POS reads and confirmation references. Never accepts a PIN or a paid flag."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool
from restaurant.access.public import Permission, Role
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
from restaurant.workflows.operation_closing import ClosingDesk
from restaurant.workflows.order_changes import OwnerPinTarget, read_collection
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


class Reservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(strict=True, ge=0)
    at: AwareDatetime
    minutes: int = Field(default=30, strict=True, ge=0, le=10080)
    cancel: StrictBool = False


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
    def opened(store, user, access, request, response):
        response.headers["Cache-Control"] = "no-store"
        if store != desk.rules.store or request.scope["query_string"]:
            raise HTTPException(403)
        try:
            session = desk.resolve(request, user.id)

            def clock():
                if type(session) is not UUID or desk.active(store, user.id, session) is not True:
                    raise PermissionError
                return utc_now()

            clock()
            yield Operations(access, user, store, desk.rules, clock=clock), session
            clock()
        except PermissionError:
            raise HTTPException(403) from None
        except (BusinessRejected, ResultUnavailable, KeyReused):
            raise HTTPException(409) from None
        except (InvalidKey, OverflowError):
            raise HTTPException(422) from None

    @router.get("/orders/{order}")
    def current(
        store_id: UUID,
        order: UUID,
        user: CurrentUserDep,
        access: StoreAccessDep,
        request: Request,
        response: Response,
    ):
        with (
            opened(store_id, user, access, request, response) as (ops, _),
            ops._open(Permission.ORDER_READ, read_only=True) as (ctx, tx),
        ):
            row = ops._current(tx, order)
            if row is None:
                raise ResultUnavailable
            sale = row.sale.order
            bill = read_collection(ctx, tx, order)
            schedule = tx.load(store_id, "booking", order)
            if schedule is not None and (schedule.store, schedule.ref) != (store_id, order):
                raise PermissionError
            return dict(
                order=order,
                version=sale.version,
                cancelled=sale.cancelled,
                total=sale.total.amount,
                ticket=row.ticket.state,
                ticket_version=row.ticket.version,
                outstanding=bill.outstanding,
                collection=bill.status,
                collection_version=bill.version,
                reservation=schedule,
                lines=[
                    dict(
                        item=line.menu_item_id,
                        quantity=line.quantity,
                        unit_price=line.unit_price.amount,
                    )
                    for line in sale.snapshot.items
                ]
                if not sale.cancelled
                else [],
            )

    @router.post("/orders/{order}/reservation")
    def book(
        store_id: UUID,
        order: UUID,
        data: Reservation,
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

    @router.get("/closing/{day}")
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
                ops, session, lambda ctx, _: ctx.role == Role.OWNER, desk.pin
            ).read(store_id, day)
            return dict(store=store_id, day=day, total=totals.total.amount)

    return router
