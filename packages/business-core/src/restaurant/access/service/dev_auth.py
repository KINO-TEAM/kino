"""개발용 인증. 실제 로그인 제공자(D06)가 정해지기 전까지 로컬에서만 쓴다."""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from datetime import timedelta
from uuid import UUID

import jwt
from pydantic import SecretStr

from restaurant.access.domain.errors import UnauthenticatedError
from restaurant.access.domain.ports import AuthenticatedUser
from restaurant.shared.clock import Clock, utc_now
from restaurant.shared.db import SettingsError
from restaurant.shared.db.local_only import require_local_target
from restaurant.shared.db.settings import ConnectionSettings

ALGORITHM = "HS256"
ISSUER = "kino-dev"
AUDIENCE = "kino-core-api"
MIN_SECRET_BYTES = 32
DEFAULT_LIFETIME = timedelta(hours=12)


class DevTokens:
    """로컬 비밀키로 서명한 토큰을 발급하고 확인한다(TokenVerifier 구현)."""

    def __init__(self, secret: SecretStr, *, clock: Clock = utc_now) -> None:
        if len(secret.get_secret_value().encode()) < MIN_SECRET_BYTES:
            raise ValueError(f"비밀키는 {MIN_SECRET_BYTES}바이트 이상이어야 해요.")
        self._secret = secret
        self._clock = clock

    def issue(self, user_id: UUID, *, valid_for: timedelta = DEFAULT_LIFETIME) -> str:
        claims = {
            "sub": str(user_id),
            "iss": ISSUER,
            "aud": AUDIENCE,
            "exp": self._clock() + valid_for,
        }
        return jwt.encode(claims, self._secret.get_secret_value(), algorithm=ALGORITHM)

    def verify(self, token: str) -> AuthenticatedUser:
        user_id = self._trusted_user_id(token)
        # except 밖에서 던져 토큰 내용이 담긴 원래 오류가 로그로 따라가지 않게 한다.
        if user_id is None:
            raise UnauthenticatedError
        return AuthenticatedUser(user_id)

    def _trusted_user_id(self, token: str) -> UUID | None:
        try:
            claims = jwt.decode(
                token,
                self._secret.get_secret_value(),
                algorithms=[ALGORITHM],
                issuer=ISSUER,
                audience=AUDIENCE,
                # 만료는 주입받은 시계로 아래에서 확인한다.
                options={"require": ["sub", "exp"], "verify_exp": False},
            )
            exp = claims["exp"]
            # bool은 int의 하위 타입이라 따로 거른다. isfinite는 너무 큰 정수에서 OverflowError다.
            if isinstance(exp, bool) or not isinstance(exp, int | float) or not math.isfinite(exp):
                return None
            if exp <= self._clock().timestamp():
                return None
            return UUID(claims["sub"])
        except (jwt.InvalidTokenError, ValueError, TypeError, OverflowError):
            return None


def dev_tokens(environ: Mapping[str, str] = os.environ) -> DevTokens | None:
    """KINO_ENV=development일 때만 준다. 환경변수만 보고 .env 파일은 읽지 않는다.

    토큰 발급은 DB에 접속하지 않으므로 DB 설정을 요구하지 않는다.
    """
    if environ.get("KINO_ENV") != "development":
        return None
    secret = environ.get("KINO_DEV_AUTH_SECRET", "")
    if len(secret.encode()) < MIN_SECRET_BYTES:
        raise SettingsError(f"KINO_DEV_AUTH_SECRET은 {MIN_SECRET_BYTES}바이트 이상이어야 해요.")
    return DevTokens(SecretStr(secret))


def dev_token_verifier(
    database: ConnectionSettings, environ: Mapping[str, str] = os.environ
) -> DevTokens | None:
    """로컬 개발 서버(scripts/dev_api.py)용. DB가 로컬이 아니면 서버가 시작하지 않는다."""
    tokens = dev_tokens(environ)
    if tokens is not None:
        require_local_target(database, environ)
    return tokens
