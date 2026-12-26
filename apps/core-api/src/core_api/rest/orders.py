"""POS order creation, quotes, ledger and read-only acceptance recovery."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from kino_contracts.orders import (
    Order,
    OrderCreated,
    OrderCreateRequest,
    OrderListQuery,
    OrderPage,
    OrderQuote,
)
from pydantic import ValidationError
from restaurant.orders.public import InvalidOrderCursor, OrderReader
from restaurant.shared.idempotency import (
    BusinessRejected,
    ExpiredKey,
    InProgress,
    InvalidKey,
    KeyReused,
    Rejection,
    ResultUnavailable,
)
from restaurant.workflows.public import OrderService

from core_api.access_errors import problem
from core_api.dependencies import CurrentUserDep, StoreAccessDep
from core_api.rest.keyed import Key, create_once

router = APIRouter(prefix="/v1/stores/{store_id}/orders", tags=["orders"])


def service(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep) -> OrderService:
    return OrderService(access, user, store_id)


Orders = Annotated[OrderService, Depends(service)]


def _rejected(request: Request, result: BusinessRejected | Rejection):
    status, detail = {
        "MENU_ITEM_NOT_FOUND": (422, "주문할 수 없는 메뉴가 있어요."),
        "MENU_ITEM_SOLD_OUT": (409, "품절된 메뉴가 있어요."),
        "OPTION_SELECTION_INVALID": (422, "옵션의 종류와 수량을 확인해 주세요."),
        "OPTION_SOLD_OUT": (409, "품절된 옵션이 있어요."),
        "CATALOG_CHANGED": (409, "메뉴가 바뀌었어요. 다시 견적을 확인해 주세요."),
        "ORDER_FIELDS_UNSUPPORTED": (422, "이 매장에서는 메뉴와 옵션만 있는 포장 주문을 지원해요."),
    }.get(result.code, (422, "주문 내용을 확인해 주세요."))
    return problem(request, status, result.code, detail, menu_item_ids=result.item_ids)


@router.post("/quote", response_model=OrderQuote)
def quote(request: Request, svc: Orders, data: OrderCreateRequest):
    try:
        return svc.quote(data.model_dump(mode="json", exclude_unset=True))
    except BusinessRejected as error:
        return _rejected(request, error)


@router.post("", response_model=OrderCreated, status_code=201)
def create(
    request: Request, response: Response, svc: Orders, data: OrderCreateRequest, key: Key = None
):
    return create_once(
        request,
        response,
        key,
        lambda **kwargs: svc.create(data.model_dump(mode="json", exclude_unset=True), **kwargs),
        _rejected,
        unknown_message="다시 접수하기 전에 주문 장부에서 저장 여부를 확인해 주세요.",
    )


def _recovered_order(detail: dict, actor: UUID) -> Order:
    # The general detail contract can also represent deliveries and private notes.
    try:
        order = Order.model_validate(detail)
    except ValidationError:
        raise ResultUnavailable from None
    if (
        order.version != 1
        or order.channel != "pos"
        or order.created_by.actor_type != "user"
        or order.created_by.actor_id != actor
        or order.fulfillment_type != "takeout"
        or order.payment_status != "unpaid"
        or order.utensils_needed
        or order.adjustments
        or order.table_label is not None
        or order.payment_method is not None
        or order.paid_at is not None
        or order.customer_id is not None
        or order.contact is not None
        or order.memo is not None
        or order.store_request is not None
        or order.rider_request is not None
    ):
        raise ResultUnavailable
    return order


recovery_router = APIRouter(prefix=router.prefix, tags=["orders"])


@recovery_router.post("/recover", response_model=Order)
def recover(
    request: Request, response: Response, svc: Orders, data: OrderCreateRequest, key: Key = None
):
    """Look up the original POS order. This operation never submits an order."""
    if request.query_params or not key or len(key) != 1:
        return problem(request, 400, InvalidKey.code, "요청 키를 헤더에 하나만 지정해 주세요.")
    hasher = request.app.state.input_hasher
    if hasher is None:
        return problem(request, 503, "WRITE_UNAVAILABLE", "접수 결과를 확인할 수 없어요.")
    try:
        detail = svc.recover(
            data.model_dump(mode="json", exclude_unset=True),
            key=key[0],
            correlation_id=request.state.correlation_id,
            hasher=hasher,
        )
        order = _recovered_order(detail, svc.user.id)
    except InvalidKey:
        return problem(request, 400, InvalidKey.code, "요청 키를 확인해 주세요.")
    except KeyReused:
        return problem(request, 422, KeyReused.code, "같은 키로 다른 입력을 보낼 수 없어요.")
    except InProgress:
        return problem(request, 409, InProgress.code, "잠시 뒤 같은 키로 다시 조회해 주세요.")
    except (ExpiredKey, ResultUnavailable) as error:
        return problem(request, 409, error.code, "주문 장부에서 접수 여부를 확인해 주세요.")

    response.headers["Cache-Control"] = "no-store"
    return order


def reader(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep) -> OrderReader:
    return OrderReader(access, user, store_id)


Reader = Annotated[OrderReader, Depends(reader)]


@router.get("", response_model=OrderPage)
def page(request: Request, svc: Reader, query: Annotated[OrderListQuery, Query()]):
    try:
        return svc.page(**query.model_dump(exclude_none=True))
    except InvalidOrderCursor:
        return problem(
            request, 422, "VALIDATION_FAILED", "같은 매장과 조건에서 목록을 다시 열어 주세요."
        )


@router.get("/{order_id}", response_model=Order)
def detail(request: Request, svc: Reader, order_id: UUID):
    return svc.detail(order_id) or problem(
        request, 404, "ORDER_NOT_FOUND", "주문을 찾을 수 없어요."
    )
