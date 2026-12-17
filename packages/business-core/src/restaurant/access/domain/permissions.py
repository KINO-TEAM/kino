"""매장 역할과 권한표(ADR-008)."""

from __future__ import annotations

from enum import StrEnum

from restaurant.access.domain.errors import PermissionDeniedError


class Role(StrEnum):
    """매장 안의 역할. 늘리려면 access.memberships의 CHECK도 migration으로 바꾼다."""

    OWNER = "owner"
    STAFF = "staff"


class Permission(StrEnum):
    MENU_READ = "menu_read"
    MENU_WRITE = "menu_write"
    ORDER_READ = "order_read"
    ORDER_CREATE = "order_create"
    STORE_SETTINGS = "store_settings"


# 여기에 없는 권한은 거부한다. 새 권한은 직원에게 저절로 열리지 않는다.
ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(Permission),
    Role.STAFF: frozenset({Permission.MENU_READ, Permission.ORDER_READ, Permission.ORDER_CREATE}),
}


def require_permission(role: Role, permission: Permission) -> None:
    if permission not in ROLE_PERMISSIONS.get(role, frozenset()):
        raise PermissionDeniedError
