"""In-process v1 rehearsal only. No transport or production order writer."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from threading import Lock
from typing import Annotated, Literal, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from . import links as links
from . import ready as ready
from . import toss as toss

type Channel = Literal["baemin", "coupang_eats", "yogiyo", "ddangyo"]
type Money = Annotated[int, Field(strict=True, ge=0, le=2147483647)]
type Quantity = Annotated[int, Field(strict=True, ge=1, le=999)]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class _Named(_Input):
    name: str = Field(min_length=1, max_length=100, strict=True)
    quantity: Quantity

    @field_validator("name")
    @classmethod
    def display_only(cls, value: str) -> str:
        if not value.isprintable() or value.strip() != value:
            raise ValueError("invalid label")
        return value


class Option(_Named):
    amount: Money

    @property
    def option_id(self) -> None:
        return None

    @property
    def price_rule(self) -> Literal["sum"]:
        return "sum"


class Line(_Named):
    unit_price: Money
    options: tuple[Option, ...] = Field(max_length=100)

    @property
    def menu_item_id(self) -> None:
        return None

    @property
    def line_total(self) -> int:
        return self.unit_price * self.quantity

    @model_validator(mode="after")
    def options_included(self):
        if sum(o.amount * o.quantity for o in self.options) > self.unit_price:
            raise ValueError("options exceed unit price")
        return self


class _Envelope(_Input):
    store_id: str = Field(strict=True)
    channel: Channel
    external_id: str = Field(strict=True, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    version: int = Field(strict=True, ge=1)
    occurred_at: str = Field(
        strict=True,
        pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d"
        r"(\.\d{1,6})?(Z|[+-]([01]\d|2[0-3]):[0-5]\d)$",
    )
    items: tuple[Line, ...] = Field(min_length=1, max_length=100)
    total: Money

    @model_validator(mode="after")
    def balanced(self):
        if sum(line.line_total for line in self.items) != self.total:
            raise ValueError("total mismatch")
        return self


@dataclass(frozen=True)
class Snapshot:
    channel: Channel
    occurred_at: datetime
    items: tuple[Line, ...]
    total: int


class FakeOrderPort(Protocol):
    """Test double for the planned public service. Scoped result or no confirmation."""

    def create(self, store: UUID, operation: UUID, order: Snapshot) -> UUID: ...
    def lookup(self, store: UUID, operation: UUID) -> UUID | None: ...


@dataclass(frozen=True)
class Result:
    status: Literal[
        "ACCEPTED", "INVALID", "SCOPE", "STALE", "CONFLICT", "BUSY", "UNKNOWN", "STOPPED"
    ]
    order_id: UUID | None = None


@dataclass
class _Receipt:
    store: UUID
    version: int
    snapshot: Snapshot
    operation: UUID = field(default_factory=uuid4)
    busy: bool = True
    order_id: UUID | None = None


class PracticeInbox:
    """One host shares this ledger across all simulated stores. Status is internal only."""

    def __init__(self, orders: FakeOrderPort):
        self._orders = orders
        self._lock = Lock()
        self._entries: dict[tuple[Channel, str], _Receipt] = {}
        self._linked_orders: set[tuple[UUID, UUID]] = set()
        self._stopped = False

    def stop(self) -> None:
        with self._lock:
            self._stopped = True

    def restart(self) -> "PracticeInbox":
        """Hand off the synthetic ledger in memory, without replaying any creates."""
        with self._lock:
            if self._stopped:
                raise RuntimeError("inbox already stopped")
            restored = PracticeInbox(self._orders)
            # An interrupted callback owns only the old receipt. Its operation
            # stays reserved for lookup, but no callback is busy on the new host.
            restored._entries = {
                key: replace(entry, busy=False) for key, entry in self._entries.items()
            }
            restored._linked_orders = self._linked_orders.copy()
            self._stopped = True
            return restored

    def linked(self, store: UUID, channel: Channel, external_id: str) -> UUID | None:
        with self._lock:
            entry = self._entries.get((channel, external_id))
            return entry.order_id if entry and entry.store == store else None

    def receive(self, store: UUID, channel: Channel, raw: object) -> Result:
        """Store and channel must come from the trusted test host, never from raw."""
        try:
            packet = _Envelope.model_validate(raw)
            source = UUID(packet.store_id)
            at = datetime.fromisoformat(packet.occurred_at).astimezone(UTC)
        except (ValidationError, ValueError, OverflowError):
            return Result("INVALID")
        if source != store or packet.channel != channel:
            return Result("SCOPE")
        snapshot = Snapshot(channel, at, packet.items, packet.total)
        key = (channel, packet.external_id)
        with self._lock:
            if self._stopped:
                return Result("STOPPED")
            entry = self._entries.get(key)
            new = entry is None
            if entry is None:
                entry = self._entries[key] = _Receipt(store, packet.version, snapshot)
            else:
                if store != entry.store:
                    return Result("SCOPE")
                if packet.version < entry.version or at < entry.snapshot.occurred_at:
                    return Result("STALE")
                if snapshot != entry.snapshot or packet.version != entry.version:
                    return Result("CONFLICT")
                if entry.busy:
                    return Result("BUSY")
                if entry.order_id is not None:
                    return Result("ACCEPTED", entry.order_id)
                entry.busy = True

        # Never hold the ledger lock across a callback. Even an unexpected failure
        # leaves the operation reserved, so the next delivery can only reconcile.
        confirmed = None
        try:
            if new:
                confirmed = self._orders.create(store, entry.operation, snapshot)
            else:
                confirmed = self._orders.lookup(store, entry.operation)
        except (TimeoutError, ConnectionError):
            pass
        finally:
            result = self._finish(entry, confirmed)
        return result

    def _finish(self, entry: _Receipt, confirmed: UUID | None) -> Result:
        with self._lock:
            entry.busy = False
            if self._stopped:
                return Result("STOPPED")
            if not isinstance(confirmed, UUID):
                return Result("UNKNOWN")
            key = (entry.store, confirmed)
            if key in self._linked_orders:
                return Result("CONFLICT")
            self._linked_orders.add(key)
            entry.order_id = confirmed
            return Result("ACCEPTED", confirmed)
