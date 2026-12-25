"""Read-only comparisons of validated synthetic exports."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from restaurant.access.public import (
    AuthenticatedUser,
    Permission,
    PermissionDeniedError,
    Role,
    StoreAccess,
    StoreNotFoundError,
)

if TYPE_CHECKING:
    from kino_contracts.closing import ClosingRequest, ClosingResult, ClosingSheet


def _total(sheet: ClosingSheet) -> int:
    # limit() has verified that each local order repeats the same total and key.
    return sum({row.local_id: row.total for row in sheet.rows}.values())


def _differences(base: ClosingSheet, other: ClosingSheet) -> list[dict]:
    left = {row.common_key: row.total for row in base.rows if row.common_key is not None}
    right = {row.common_key: row.total for row in other.rows if row.common_key is not None}
    return [
        {
            "common_key": key,
            "base": left.get(key),
            "other": right.get(key),
            "delta": right.get(key, 0) - left.get(key, 0),
        }
        for key in sorted(left.keys() | right.keys())
        if left.get(key) != right.get(key)
    ]


def compare_closing(request: ClosingRequest, authenticated_store: UUID) -> ClosingResult:
    """Caller authorizes the store independently. Never use a sheet as identity."""
    # Revalidate mutable row lists before taking a local comparison snapshot.
    snapshot = request.model_validate(request.model_dump())
    scope = snapshot.limit(authenticated_store)
    if scope == "unavailable":
        return snapshot.check_result(authenticated_store, {"scope": scope, "reason": "scope"})

    base = _total(snapshot.base)
    other = _total(snapshot.other)
    payload: dict[str, object] = {
        "scope": scope,
        "base_total": base,
        "other_total": other,
        "delta": other - base,
    }
    if scope == "orders":
        payload["differences"] = _differences(snapshot.base, snapshot.other)
    return snapshot.check_result(authenticated_store, payload)


def preview_closing(
    access: StoreAccess, user: AuthenticatedUser, store_id: UUID, request: ClosingRequest
) -> ClosingResult:
    """Only a synthetic owner can read both exports in the selected store."""
    with access.open(user, store_id, Permission.ORDER_READ) as context:
        if context.role != Role.OWNER:
            raise PermissionDeniedError
        if request.base.store_id != context.store_id or request.other.store_id != context.store_id:
            raise StoreNotFoundError
        return compare_closing(request, context.store_id)
