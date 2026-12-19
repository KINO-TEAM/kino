"""Catalog v1. Derive caller and store from the route's verified context."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from kino_contracts.catalog import (
    MenuGroup,
    MenuGroupCreate,
    MenuItem,
    MenuItemCreate,
    MenuItemDetail,
    MenuItemListQuery,
    OptionGroup,
    OptionGroupCreate,
)
from kino_contracts.common import Contract, Page, PageQuery
from restaurant.catalog.public import CatalogService, InvalidCatalogInput

from core_api.access_errors import problem
from core_api.dependencies import CurrentUserDep, StoreAccessDep
from core_api.rest.keyed import Key, create_once

router = APIRouter(prefix="/v1/stores/{store_id}", tags=["catalog"])


def service(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep) -> CatalogService:
    return CatalogService(access, user, store_id)


Catalog = Annotated[CatalogService, Depends(service)]


def _rejected(request, result):
    return problem(request, 422, result.code, "메뉴와 옵션 구성을 확인해 주세요.")


def create(
    request: Request,
    response: Response,
    svc: CatalogService,
    kind: str,
    data: Contract,
    keys: list[str] | None,
):
    return create_once(
        request,
        response,
        keys,
        lambda **kwargs: svc.create(
            kind, data.model_dump(mode="json", exclude_unset=True), **kwargs
        ),
        _rejected,
    )


@router.post("/menu-groups", response_model=MenuGroup, status_code=201)
def create_group(
    request: Request, response: Response, svc: Catalog, data: MenuGroupCreate, key: Key = None
):
    return create(request, response, svc, "menu_group", data, key)


@router.post("/option-groups", response_model=OptionGroup, status_code=201)
def create_options(
    request: Request, response: Response, svc: Catalog, data: OptionGroupCreate, key: Key = None
):
    return create(request, response, svc, "option_group", data, key)


@router.post("/menu-items", response_model=MenuItem, status_code=201)
def create_item(
    request: Request, response: Response, svc: Catalog, data: MenuItemCreate, key: Key = None
):
    return create(request, response, svc, "menu_item", data, key)


def page(request: Request, svc: CatalogService, kind: str, query: PageQuery):
    try:
        return svc.page(kind, **query.model_dump())
    except InvalidCatalogInput:
        return problem(request, 422, "VALIDATION_FAILED", "목록 조회 조건을 확인해 주세요.")


@router.get("/menu-groups", response_model=Page[MenuGroup])
def groups(request: Request, svc: Catalog, query: Annotated[PageQuery, Query()]):
    return page(request, svc, "menu_group", query)


@router.get("/option-groups", response_model=Page[OptionGroup])
def options(request: Request, svc: Catalog, query: Annotated[PageQuery, Query()]):
    return page(request, svc, "option_group", query)


@router.get("/menu-items", response_model=Page[MenuItem])
def items(request: Request, svc: Catalog, query: Annotated[MenuItemListQuery, Query()]):
    return page(request, svc, "menu_item", query)


@router.get("/option-groups/{group_id}", response_model=OptionGroup)
def option_group(request: Request, svc: Catalog, group_id: UUID):
    return svc.detail("option_group", group_id) or problem(
        request, 404, "OPTION_GROUP_NOT_FOUND", "옵션 그룹을 찾을 수 없어요."
    )


@router.get("/menu-items/{item_id}", response_model=MenuItemDetail)
def item(request: Request, svc: Catalog, item_id: UUID):
    return svc.detail("menu_item", item_id) or problem(
        request, 404, "MENU_ITEM_NOT_FOUND", "메뉴를 찾을 수 없어요."
    )
