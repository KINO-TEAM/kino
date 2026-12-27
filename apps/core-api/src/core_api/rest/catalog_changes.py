"""Opt-in menu commands. No implicit manager, PIN verifier, or price-channel mapping."""

from uuid import UUID

from fastapi import APIRouter, Request, Response
from kino_contracts.catalog_changes import (
    CatalogChangeRequest,
    CatalogChangeResult,
    CatalogPlan,
    MenuChangeQuoteRequest,
    PizzaPriceQuoteRequest,
)
from restaurant.catalog.public import CatalogChanges, CatalogPolicy, CatalogWriteUnavailable
from restaurant.shared.idempotency import BusinessRejected, Rejection
from restaurant.shared.money import Money

from core_api.access_errors import problem
from core_api.rest.catalog import Catalog
from core_api.rest.keyed import Key, create_once


def _rejected(request: Request, error: BusinessRejected | Rejection):
    status, detail = {
        "VERSION_CONFLICT": (412, "현재 메뉴와 개정을 다시 확인해 주세요."),
        "PLAN_MISMATCH": (412, "채널과 사이즈별 견적을 다시 확인해 주세요."),
        "APPROVAL_REQUIRED": (403, "해당 가격 변경에 대한 점주 확인이 필요해요."),
        "MENU_ITEM_NOT_FOUND": (404, "메뉴를 찾을 수 없어요."),
    }.get(error.code, (422, "메뉴와 변경 내용을 확인해 주세요."))
    return problem(request, status, error.code, detail)


def create_catalog_changes_router(policy: CatalogPolicy | None = None) -> APIRouter:
    router = APIRouter(prefix="/v1/stores/{store_id}/catalog", tags=["catalog"])
    if policy is None:
        return router

    @router.post("/menu-items/{item_id}/quote", response_model=CatalogPlan)
    def quote_item(request: Request, svc: Catalog, item_id: UUID, data: MenuChangeQuoteRequest):
        price = Money.won(data.new_price.amount) if data.new_price is not None else None
        try:
            return CatalogChanges(svc, policy).quote_item(item_id, price, data.new_sale_status)
        except BusinessRejected as error:
            return _rejected(request, error)

    @router.post("/pizza-prices/quote", response_model=CatalogPlan)
    def quote(request: Request, svc: Catalog, data: PizzaPriceQuoteRequest):
        try:
            return CatalogChanges(svc, policy).quote(
                data.menu_item_ids, Money.won(data.increase.amount)
            )
        except BusinessRejected as error:
            return _rejected(request, error)

    @router.post("/changes", response_model=CatalogChangeResult)
    def apply(
        request: Request,
        response: Response,
        svc: Catalog,
        data: CatalogChangeRequest,
        key: Key = None,
    ):
        changes = CatalogChanges(svc, policy)
        try:
            return create_once(
                request,
                response,
                key,
                lambda **kwargs: changes.apply(
                    data.plan.model_dump(mode="json"), approval_id=data.approval_id, **kwargs
                ),
                _rejected,
                unknown_message="새 요청 전에 대상 메뉴의 가격과 판매 상태를 대조해 주세요.",
            )
        except CatalogWriteUnavailable:
            return problem(
                request, 503, "WRITE_UNAVAILABLE", "메뉴 변경 권한 설정을 확인해 주세요."
            )

    return router
