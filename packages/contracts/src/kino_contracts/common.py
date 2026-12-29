"""Shared JSON shapes at the HTTP boundary."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    MISSING,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
)


# POS timestamps require an explicit time zone and cannot be numeric Unix times.
def _timestamp(value: object) -> object:
    if isinstance(value, datetime) or (isinstance(value, str) and "T" in value):
        return value
    raise ValueError("expected an ISO-8601 timestamp with time zone")


Timestamp = Annotated[AwareDatetime, BeforeValidator(_timestamp)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Money(Contract):
    amount: Annotated[int, Field(strict=True, ge=0)]
    currency: Literal["KRW"]


Cursor = Annotated[str, Field(min_length=1)]


class PageQuery(Contract):
    cursor: Cursor | None = None
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 50

    @field_validator("limit", mode="before")
    @classmethod
    def parse_http_integer(cls, value: object) -> object:
        if isinstance(value, str) and value.isascii() and value.isdecimal():
            return int(value)
        return value


class Page[T](Contract):
    items: list[T]
    next_cursor: Cursor | None


class Problem(Contract):
    """Safe problem details. Omit errors rather than sending null."""

    type: str
    title: str
    status: Annotated[int, Field(strict=True, ge=400, le=599)]
    code: str
    detail: str
    correlation_id: UUID
    errors: list[dict[str, str | None]] | MISSING = MISSING
