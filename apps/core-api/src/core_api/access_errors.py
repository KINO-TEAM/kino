"""공통 추적과 오류 응답. 요청 본문, 검증 입력, 예외 원문은 돌려주지 않는다."""

import logging
from http import HTTPStatus
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from kino_contracts.common import Problem
from restaurant.access.public import (
    AccessError,
    PermissionDeniedError,
    StoreNotFoundError,
    UnauthenticatedError,
)
from restaurant.shared.ids import new_id
from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADER = "X-Correlation-Id"
logger = logging.getLogger(__name__)
RESPONSES = {
    UnauthenticatedError: (401, "UNAUTHENTICATED", "로그인이 필요해요."),
    StoreNotFoundError: (404, "STORE_NOT_FOUND", "매장을 찾을 수 없어요."),
    PermissionDeniedError: (403, "FORBIDDEN", "이 작업을 할 권한이 없어요."),
}


def correlation_id(headers: Headers) -> UUID:
    values = headers.getlist(HEADER)
    if len(values) == 1 and len(values[0]) == 36:
        try:
            value = UUID(values[0])
        except ValueError:
            pass
        else:
            if str(value) == values[0].lower():
                return value
    return new_id()


def problem(
    request: Request,
    status: int,
    code: str,
    detail: str,
    *,
    allow: str | None = None,
    menu_item_ids: tuple[UUID, ...] = (),
) -> JSONResponse:
    headers = {}
    if status == 401:
        headers["WWW-Authenticate"] = "Bearer"
    if status == 405 and allow:
        headers["Allow"] = allow
    body = Problem(
        type="about:blank",
        title=HTTPStatus(status).phrase if status in HTTPStatus else "Error",
        status=status,
        code=code,
        detail=detail,
        correlation_id=request.state.correlation_id,
    )
    if menu_item_ids:
        body.errors = [{"menu_item_id": str(i)} for i in menu_item_ids]
    return JSONResponse(
        body.model_dump(mode="json"),
        status_code=status,
        headers=headers,
        media_type="application/problem+json",
    )


class RequestTrace:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        trace = correlation_id(request.headers)
        request.state.correlation_id = trace
        started = False

        async def traced(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)[HEADER] = str(trace)
            await send(message)

        try:
            await self.app(scope, receive, traced)
        except Exception:
            logger.error("Request failed correlation_id=%s", trace)
            if started:
                # A second HTTP response would corrupt a stream already in progress.
                raise RuntimeError(f"Response interrupted correlation_id={trace}") from None
            response = problem(request, 500, "INTERNAL_ERROR", "요청을 처리하지 못했어요.")
            await response(scope, receive, traced)


def install(app: FastAPI) -> None:
    app.add_middleware(RequestTrace)

    @app.exception_handler(AccessError)
    async def access_error(request: Request, error: AccessError):
        return problem(request, *RESPONSES[type(error)])

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, error: RequestValidationError):
        return problem(request, 422, "VALIDATION_FAILED", "입력값을 확인해 주세요.")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        status = error.status_code
        return problem(
            request,
            status,
            f"HTTP_{status}",
            "요청을 처리할 수 없어요.",
            allow=Headers(error.headers or {}).get("allow"),
        )
