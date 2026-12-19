"""Catalog v1. Derive caller and store from the route's verified context."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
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
from restaurant.shared.idempotency import (
    ExpiredKey,
    InProgress,
    InvalidKey,
    KeyReused,
    Rejection,
    ResultUnavailable,
    WriteRolledBack,
)

from core_api.access_errors import problem
from core_api.dependencies import CurrentUserDep, StoreAccessDep

router = APIRouter(prefix="/v1/stores/{store_id}", tags=["catalog"])


def service(store_id: UUID, user: CurrentUserDep, access: StoreAccessDep) -> CatalogService:
    return CatalogService(access, user, store_id)


Catalog = Annotated[CatalogService, Depends(service)]
Key = Annotated[list[str] | None, Header(alias="Idempotency-Key")]


def create(
    request: Request,
    response: Response,
    svc: CatalogService,
    kind: str,
    data: Contract,
    keys: list[str] | None,
):
    hasher = request.app.state.input_hasher
    if not keys or len(keys) != 1:
        return problem(request, 400, InvalidKey.code, "요청 키를 하나만 지정해 주세요.")
    if hasher is None:
        return problem(request, 503, "WRITE_UNAVAILABLE", "저장 설정을 확인해 주세요.")
    try:
        result = svc.create(
            kind,
            data.model_dump(mode="json", exclude_unset=True),
            key=keys[0],
            correlation_id=request.state.correlation_id,
            hasher=hasher,
        )
    except InvalidKey:
        return problem(request, 400, InvalidKey.code, "요청 키를 확인해 주세요.")
    except KeyReused:
        return problem(request, 422, KeyReused.code, "같은 키로 다른 입력을 보낼 수 없어요.")
    except InProgress:
        return problem(request, 409, InProgress.code, "잠시 뒤 같은 키로 확인해 주세요.")
    except (ExpiredKey, ResultUnavailable) as exc:
        return problem(request, 409, exc.code, "다시 등록하기 전에 목록을 확인해 주세요.")
    except WriteRolledBack:
        return problem(request, 503, WriteRolledBack.code, "같은 키로 다시 시도해 주세요.")
    if isinstance(result, Rejection):
        return problem(request, 422, result.code, "메뉴와 옵션 구성을 확인해 주세요.")
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    response.status_code = result.status
    return result.body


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
