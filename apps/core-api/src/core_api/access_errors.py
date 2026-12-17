"""인증·매장·권한 오류 응답. 나머지 오류와 correlation_id는 공통 오류 PR에서 함께 정한다."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from restaurant.access.public import (
    AccessError,
    PermissionDeniedError,
    StoreNotFoundError,
    UnauthenticatedError,
)

RESPONSES = {
    UnauthenticatedError: (401, "UNAUTHENTICATED", "Unauthorized"),
    StoreNotFoundError: (404, "STORE_NOT_FOUND", "Not Found"),
    PermissionDeniedError: (403, "FORBIDDEN", "Forbidden"),
}


def access_error_response(request: Request, error: AccessError) -> JSONResponse:
    status, code, title = RESPONSES[type(error)]
    return JSONResponse(
        {
            "type": "about:blank",
            "title": title,
            "status": status,
            "code": code,
            "detail": str(error),
        },
        status_code=status,
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
        media_type="application/problem+json",
    )


def install(app: FastAPI) -> None:
    app.add_exception_handler(AccessError, access_error_response)
