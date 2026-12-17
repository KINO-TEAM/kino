"""인증 Port. 실제 로그인 제공자는 D06에서 정하고 이 모양의 Adapter로 붙인다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    """누구인지만 확인된 사용자. 어느 매장에서 무엇을 할 수 있는지는 아직 모른다."""

    id: UUID


class TokenVerifier(Protocol):
    def verify(self, token: str) -> AuthenticatedUser:
        """믿을 수 없는 토큰이면 UnauthenticatedError."""
        ...
