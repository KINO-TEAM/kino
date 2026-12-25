"""Bound the body before JSON parsing. This router is absent from create_app."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from kino_contracts.closing import ClosingRequest, ClosingResult
from pydantic import ValidationError
from restaurant.operations.public import preview_closing

from core_api.dependencies import CurrentUserDep, StoreAccessDep

router = APIRouter()
MAX_BYTES = 65536


async def bounded_request(request: Request) -> ClosingRequest:
    if (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BYTES:
            raise HTTPException(413)
        raw.extend(chunk)
    try:
        return ClosingRequest.model_validate_json(raw)
    except ValidationError:
        pass
    # Keep rejected input and exception context out of the HTTP error.
    raise HTTPException(422)


@router.post("/v1/stores/{store_id}/closing/preview")
def preview(
    store_id: UUID,
    user: CurrentUserDep,
    access: StoreAccessDep,
    data: Annotated[ClosingRequest, Depends(bounded_request)],
    response: Response,
) -> ClosingResult:
    response.headers["Cache-Control"] = "no-store"
    return preview_closing(access, user, store_id, data)
