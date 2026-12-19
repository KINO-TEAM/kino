"""POS order creation and side-effect-free quotes."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from kino_contracts.orders import OrderCreated, OrderCreateRequest, OrderQuote
from restaurant.shared.idempotency import BusinessRejected, Rejection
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
    )
