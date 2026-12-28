"""Versioned booking commands and read-only registered POS projections."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool

from .common import Contract


class ReservationRequest(Contract):
    version: int = Field(strict=True, ge=0)
    at: AwareDatetime
    minutes: int = Field(default=30, strict=True, ge=0, le=10080)
    cancel: StrictBool = False


class DeskSchedule(Contract):
    store: UUID
    ref: UUID
    version: int = Field(gt=0)
    at: AwareDatetime
    day: date
    due: AwareDatetime | None
    released: bool


class DeskReservation(Contract):
    store: UUID
    order: UUID
    cancelled: bool
    reservation: DeskSchedule | None


class DeskSlip(Contract):
    id: UUID
    original_id: UUID | None
    kind: Literal["customer", "kitchen", "delivery"]
    action: Literal["original", "correction", "reprint"]
    attempt: int = Field(gt=0)
    version: int = Field(gt=0)
    status: Literal["unknown", "printed", "failed"]


class DeskHistory(Contract):
    store: UUID
    order: UUID
    entries: list[DeskSlip]


class PendingBooking(Contract):
    number: int = Field(gt=0)
    cancelled: bool
    reservation: DeskSchedule


class DeskQueue(Contract):
    store: UUID
    more: bool
    items: list[PendingBooking] = Field(max_length=50)
