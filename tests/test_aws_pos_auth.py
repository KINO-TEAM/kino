"""Cognito adapter contract. Tests use no AWS account or network."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import jwt
import pytest
from fastapi import HTTPException
from restaurant.access.public import UnauthenticatedError

from deploy.lightsail.cognito_api import Cognito


@pytest.fixture
def auth(monkeypatch):
    monkeypatch.setenv("KINO_CLIENT_ID", "desktop")
    monkeypatch.setenv("KINO_POOL", "ap-northeast-2_Demo")
    verifier = Cognito()
    assert verifier.issuer == "https://cognito-idp.ap-northeast-2.amazonaws.com/ap-northeast-2_Demo"
    verifier.jwks = Mock()
    verifier.jwks.get_signing_key.return_value = SimpleNamespace(key=object())
    monkeypatch.setattr(jwt, "get_unverified_header", lambda _: {"alg": "RS256", "kid": "key"})
    claims = {"token_use": "access", "client_id": "desktop", "sub": str(uuid4())}
    monkeypatch.setattr(jwt, "decode", Mock(return_value=claims))
    return verifier, claims


def test_only_verified_subject_is_forwarded(auth):
    verifier, claims = auth
    assert str(verifier.verify("example").id) == claims["sub"]
    verifier.jwks.get_signing_key.assert_called_once_with("key")
    options = jwt.decode.call_args.kwargs
    assert options["issuer"] == verifier.issuer
    assert options["algorithms"] == ["RS256"]
    assert {"exp", "iat", "iss", "sub", "client_id", "token_use"} <= set(
        options["options"]["require"]
    )


@pytest.mark.parametrize("change", [{"token_use": "id"}, {"client_id": "other"}, {"sub": "bad"}])
def test_reject_foreign_claims(auth, change):
    verifier, claims = auth
    claims.update(change)
    with pytest.raises(UnauthenticatedError):
        verifier.verify("example")


def test_reject_expired(auth):
    verifier, _ = auth
    jwt.decode.side_effect = jwt.ExpiredSignatureError()
    with pytest.raises(UnauthenticatedError):
        verifier.verify("example")


@pytest.mark.parametrize("error", [OSError(), jwt.exceptions.PyJWKClientConnectionError("offline")])
def test_key_service_failure_preserves_session(auth, error):
    verifier, _ = auth
    verifier.jwks.get_signing_key.side_effect = error
    with pytest.raises(HTTPException) as exc:
        verifier.verify("example")
    assert exc.value.status_code == 503
    jwt.decode.assert_not_called()


def test_reject_non_rsa_before_key_lookup(auth, monkeypatch):
    verifier, _ = auth
    monkeypatch.setattr(jwt, "get_unverified_header", lambda _: {"alg": "HS256", "kid": "key"})
    with pytest.raises(UnauthenticatedError):
        verifier.verify("example")
    verifier.jwks.get_signing_key.assert_not_called()


@pytest.mark.parametrize("kid", [None, "", " "])
def test_reject_missing_key_id_before_any_network(auth, monkeypatch, kid):
    verifier, _ = auth
    monkeypatch.setattr(jwt, "get_unverified_header", lambda _: {"alg": "RS256", "kid": kid})
    with pytest.raises(UnauthenticatedError):
        verifier.verify("example")
    verifier.jwks.get_signing_key.assert_not_called()


def test_optional_store_never_silently_downgrades(auth, monkeypatch, tmp_path):
    from deploy.lightsail.cognito_api import build

    monkeypatch.setenv("KINO_INPUT_KEY", "23" * 32)
    monkeypatch.setenv("KINO_DB_APP_PASSWORD", "local")
    monkeypatch.delenv("KINO_STORE_PROFILE", raising=False)
    assert not getattr(build().state, "runtime_installed", False)
    file = tmp_path / "device.json"
    file.write_text('{"pin_hash": "not-for-logs"}')
    monkeypatch.setenv("KINO_STORE_PROFILE", str(file))
    with pytest.raises(RuntimeError) as error:
        build()
    assert "not-for-logs" not in str(error.value)
    assert error.value.__context__ is None
