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
    device_status: Literal["queued", "held", "unknown", "waiting", "printed", "failed"] | None = (
        None
    )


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


class PreparationEstimate(Contract):
    base_minutes: int = Field(strict=True, ge=1, le=10080)
    unfinished_pies: int = Field(strict=True, ge=0)
    extra_minutes: Literal[0, 5, 10, 15]


class ReminderBooking(PendingBooking):
    order_version: int | None = Field(default=None, strict=True, gt=0)
    preparation: PreparationEstimate | None = None


class DeskReminders(Contract):
    store: UUID
    more: bool
    items: list[ReminderBooking] = Field(max_length=50)
    observed_at: AwareDatetime


class CollectionLine(Contract):
    method: Literal["cash", "external_card"]
    amount: int = Field(gt=0)
    collected: date
    corrected: bool
    effective: bool


class ReadyStatus(Contract):
    version: int = Field(gt=0)
    state: Literal["none", "queued", "sending", "confirmed", "retry", "unknown", "manual"]
    attempts: int = Field(ge=0, le=4)


class ReminderStatus(Contract):
    version: int = Field(gt=0)
    state: Literal[
        "waiting",
        "cancelled",
        "unavailable",
        "queued",
        "sending",
        "confirmed",
        "retry",
        "unknown",
        "manual",
    ]
    received_at: AwareDatetime | None


class OrderEvidence(Contract):
    store: UUID
    order: UUID
    version: int = Field(gt=0)
    order_day: date
    total: int = Field(ge=0)
    collection: Literal["unpaid", "partial", "confirmed", "app_prepaid"]
    collection_version: int = Field(gt=0)
    outstanding: int = Field(ge=0)
    history: list[CollectionLine]
    ready: ReadyStatus
    reminder: ReminderStatus | None


class OrderTrailItem(Contract):
    version: int = Field(ge=2)
    at: AwareDatetime
    action: Literal["edit", "partial_cancel", "cancel"]
    before_total: int = Field(ge=0)
    after_total: int = Field(ge=0)
    before_quantity: int = Field(gt=0)
    after_quantity: int = Field(ge=0)
    staff_done: bool
    waste: bool | None


class OrderTrail(Contract):
    store: UUID
    order: UUID
    version: int = Field(gt=0)
    items: list[OrderTrailItem]
