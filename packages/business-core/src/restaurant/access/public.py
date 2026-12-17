"""access 모듈의 공개 계약."""

from restaurant.access.domain.errors import (
    AccessError,
    PermissionDeniedError,
    StoreNotFoundError,
    UnauthenticatedError,
)
from restaurant.access.domain.permissions import Permission, Role, require_permission
from restaurant.access.domain.ports import AuthenticatedUser, TokenVerifier
from restaurant.access.service.dev_auth import DevTokens, dev_token_verifier, dev_tokens
from restaurant.access.service.store_access import StoreAccess, StoreContext
from restaurant.access.service.writes import run_change, run_write

__all__ = [
    "AccessError",
    "AuthenticatedUser",
    "DevTokens",
    "Permission",
    "PermissionDeniedError",
    "Role",
    "StoreAccess",
    "StoreContext",
    "StoreNotFoundError",
    "TokenVerifier",
    "UnauthenticatedError",
    "dev_token_verifier",
    "dev_tokens",
    "require_permission",
    "run_change",
    "run_write",
]
