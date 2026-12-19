"""Shared JSON shapes at the HTTP boundary."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
