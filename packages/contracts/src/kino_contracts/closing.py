"""Synthetic CLOSE-01 wire shapes. Validate the response against its inputs."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, RootModel, StringConstraints, model_validator

from .common import Contract
from .orders import BusinessDate, OrderChannel

# Keep every integer exactly representable in the generated JavaScript client.
_MAX = 2**53 - 1
Won = Annotated[int, Field(strict=True, ge=0, le=_MAX)]
Delta = Annotated[int, Field(strict=True, ge=-_MAX, le=_MAX)]
DemoKey = Literal["synthetic-S01", "synthetic-S02", "synthetic-S03"]
Scope = Literal["unavailable", "totals", "orders"]


class _ClosingContract(Contract):
    model_config = ConfigDict(hide_input_in_errors=True)


class ClosingRow(_ClosingContract):
    """local_id groups repeated order totals within just one document."""

    local_id: Annotated[int, Field(strict=True, gt=0, le=_MAX)]
    common_key: DemoKey | None = None
    total: Won


class ClosingSheet(_ClosingContract):
    source: Literal["synthetic-pos", "synthetic-channel"]
    store_id: UUID
    business_date: BusinessDate
    cutoff: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")]
    channel: OrderChannel
    currency: Literal["KRW"]
    basis: Literal["order_total", "settlement"]
    discounts: Literal["no_discount", "after_store_discount", "after_platform_coupon"]
    cancellations: Literal[
        "no_cancellation",
        "partial_on_order_day",
        "partial_on_cancel_day",
    ]
    row_unit: Literal["order", "item"]
    rows: Annotated[list[ClosingRow], Field(min_length=1)]

    def coverage(self) -> Scope:
        """Reject ambiguous groups or a total outside the client integer range."""
        groups: dict[int, ClosingRow] = {}
        keys: set[str] = set()
        for row in self.rows:
            if row.local_id in groups:
                if self.row_unit == "order" or groups[row.local_id] != row:
                    return "unavailable"
                continue
            groups[row.local_id] = row
            if row.common_key is not None:
                if row.common_key in keys:
                    return "unavailable"
                keys.add(row.common_key)
        if sum(row.total for row in groups.values()) > _MAX:
            return "unavailable"
        return "orders" if len(keys) == len(groups) else "totals"


class ClosingUnavailable(_ClosingContract):
    scope: Literal["unavailable"]
    reason: Literal["scope", "source", "basis", "duplicate", "inconsistent", "unverified"]


class ClosingDifference(_ClosingContract):
    common_key: DemoKey
    base: Won | None
    other: Won | None
    delta: Delta

    @model_validator(mode="after")
    def validate_difference(self) -> Self:
        # Null denotes a missing order on one side, not a recorded zero-won sale.
        if self.base == self.other or self.delta != (self.other or 0) - (self.base or 0):
            raise ValueError("expected one unmatched order or a signed difference")
        return self


class _Totals(_ClosingContract):
    base_total: Won
    other_total: Won
    delta: Delta

    @model_validator(mode="after")
    def validate_delta(self) -> Self:
        if self.delta != self.other_total - self.base_total:
            raise ValueError("expected other_total minus base_total")
        return self


class ClosingTotals(_Totals):
    scope: Literal["totals"]


class ClosingOrders(_Totals):
    scope: Literal["orders"]
    differences: list[ClosingDifference]

    @model_validator(mode="after")
    def validate_details(self) -> Self:
        if (
            len({d.common_key for d in self.differences}) != len(self.differences)
            or sum(d.delta for d in self.differences) != self.delta
            or sum(d.base or 0 for d in self.differences) > self.base_total
            or sum(d.other or 0 for d in self.differences) > self.other_total
        ):
            raise ValueError("inconsistent difference rows")
        return self


class ClosingResult(
    RootModel[
        Annotated[ClosingUnavailable | ClosingTotals | ClosingOrders, Field(discriminator="scope")]
    ]
):
    """Only unavailable results omit amounts. Only order results carry keys."""

    model_config = ConfigDict(hide_input_in_errors=True)


class ClosingRequest(_ClosingContract):
    base: ClosingSheet
    other: ClosingSheet

    def limit(self, authenticated_store: UUID) -> Scope:
        """Maximum disclosure. Never infer store authorization from the two sheets."""
        a, b = self.base, self.other
        if not (
            a.store_id == b.store_id == authenticated_store
            and a.source == "synthetic-pos"
            and b.source == "synthetic-channel"
            and a.business_date == b.business_date
            and a.cutoff == b.cutoff
            and a.channel == b.channel
            and a.basis == b.basis == "order_total"
            and a.discounts == b.discounts
            and a.cancellations == b.cancellations
        ):
            return "unavailable"
        scopes = {a.coverage(), b.coverage()}
        if "unavailable" in scopes:
            return "unavailable"
        return "totals" if "totals" in scopes else "orders"

    def check_result(self, authenticated_store: UUID, payload: object) -> ClosingResult:
        """Validate a serialized result at the service boundary before exposing it."""
        if not isinstance(payload, dict):
            raise ValueError("expected serialized result fields")
        result = ClosingResult.model_validate(payload)
        scope = self.limit(authenticated_store)
        body = result.root
        if isinstance(body, ClosingUnavailable):
            return result
        if body.scope != scope:
            raise ValueError("incompatible comparison scope")
        # limit() already rejected conflicting groups. An item export repeats each
        # order total, so the invariant is over local orders, not exported rows.
        for sheet, total in ((self.base, body.base_total), (self.other, body.other_total)):
            if sum({r.local_id: r.total for r in sheet.rows}.values()) != total:
                raise ValueError("total does not match source")
        if isinstance(body, ClosingOrders):
            left = {r.common_key: r.total for r in self.base.rows}
            right = {r.common_key: r.total for r in self.other.rows}
            # The unchanged portions must match exactly, even if both totals balance.
            for row in body.differences:
                if (
                    left.pop(row.common_key, None) != row.base
                    or right.pop(row.common_key, None) != row.other
                ):
                    raise ValueError("unexpected difference")
            if left != right:
                raise ValueError("missing differences")
        return result
