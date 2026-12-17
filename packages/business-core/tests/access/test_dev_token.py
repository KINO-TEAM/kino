from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
import pytest
from pydantic import SecretStr
from restaurant.access.public import AuthenticatedUser, DevTokens, UnauthenticatedError

SECRET = "s" * 64
NOW = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
USER = UUID("00000000-0000-4000-8000-00000000a001")


def tokens(secret: str = SECRET, now: datetime = NOW) -> DevTokens:
    return DevTokens(SecretStr(secret), clock=lambda: now)


def forged(algorithm: str = "HS256", key: str = SECRET, **changes) -> str:
    claims = {
        "sub": str(USER),
        "iss": "kino-dev",
        "aud": "kino-core-api",
        "iat": NOW,
        "exp": NOW + timedelta(hours=1),
    } | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm)


def test_issued_token_identifies_the_user():
    assert tokens().verify(tokens().issue(USER)) == AuthenticatedUser(USER)


def test_token_expires():
    token = tokens().issue(USER, valid_for=timedelta(hours=1))
    assert tokens(now=NOW + timedelta(minutes=59)).verify(token)
    with pytest.raises(UnauthenticatedError):
        tokens(now=NOW + timedelta(hours=1)).verify(token)


@pytest.mark.parametrize(
    "token",
    [
        "",
        "dev",
        "a.b.c",
        forged(key="x" * 40),
        forged(algorithm="none", key=""),
        forged(algorithm="HS384"),
        forged(iss="someone-else"),
        forged(aud="other-api"),
        forged(exp=None),
        forged(sub=None),
        forged(sub="not-a-uuid"),
    ],
    ids=[
        "empty",
        "plain",
        "garbage",
        "other-key",
        "alg-none",
        "other-alg",
        "issuer",
        "audience",
        "no-exp",
        "no-sub",
        "bad-sub",
    ],
)
def test_untrusted_tokens_are_rejected_without_details(token):
    with pytest.raises(UnauthenticatedError) as caught:
        tokens().verify(token)
    assert caught.value.__cause__ is None
    assert token == "" or token not in str(caught.value)


@pytest.mark.parametrize(
    "exp",
    [
        float("inf"),
        float("-inf"),
        float("nan"),
        10**400,
        True,
        str(int(NOW.timestamp()) + 3600),
        "soon",
        "",
        [],
        {},
    ],
    ids=["inf", "-inf", "nan", "huge", "bool", "digits", "text", "empty", "list", "object"],
)
def test_expiry_must_be_a_finite_number(exp):
    with pytest.raises(UnauthenticatedError):
        tokens().verify(forged(exp=exp))


@pytest.mark.parametrize("seconds", [3600, 0.5])
def test_numeric_date_expiry_is_accepted(seconds):
    """NumericDate는 정수와 소수를 모두 허용한다(RFC 7519)."""
    assert tokens().verify(forged(exp=NOW.timestamp() + seconds)) == AuthenticatedUser(USER)
    with pytest.raises(UnauthenticatedError):
        tokens().verify(forged(exp=NOW.timestamp() - seconds))


def test_short_secret_is_refused():
    with pytest.raises(ValueError, match="32"):
        tokens(secret="short")
