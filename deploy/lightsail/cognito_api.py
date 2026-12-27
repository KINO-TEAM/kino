"""KINO Lightsail development entry point. No fallback to local token verification."""

import os
import re
from uuid import UUID

import jwt
from core_api.main import create_app
from fastapi import HTTPException
from restaurant.access.public import AuthenticatedUser, UnauthenticatedError
from restaurant.shared.idempotency import InputHasher


class Cognito:
    def __init__(self):
        self.client_id = os.environ["KINO_CLIENT_ID"]
        pool = os.environ["KINO_POOL"]
        if not self.client_id.strip() or not re.fullmatch(r"ap-northeast-2_[a-zA-Z0-9]+", pool):
            raise ValueError("Invalid Cognito configuration")
        self.issuer = "https://cognito-idp.ap-northeast-2.amazonaws.com/" + pool
        self.jwks = jwt.PyJWKClient(self.issuer + "/.well-known/jwks.json", timeout=4)

    def verify(self, token: str) -> AuthenticatedUser:
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str) or not kid.strip():
                raise UnauthenticatedError
            key = self.jwks.get_signing_key(kid)
            claims = jwt.decode(
                token,
                key.key,
                algorithms=["RS256"],
                issuer=self.issuer,
                options={"require": ["sub", "iat", "exp", "iss", "token_use", "client_id"]},
            )
            if claims["token_use"] != "access" or claims["client_id"] != self.client_id:
                raise UnauthenticatedError
            return AuthenticatedUser(id=UUID(claims["sub"]))
        except (jwt.exceptions.PyJWKClientConnectionError, OSError):
            # A key service outage must not invalidate a POS session or authorize the request.
            raise HTTPException(status_code=503) from None
        except (jwt.PyJWTError, TypeError, ValueError):
            raise UnauthenticatedError from None


def build():
    secret = bytes.fromhex(os.environ["KINO_INPUT_KEY"])
    if len(secret) != 32:
        raise RuntimeError("Missing input key")
    app = create_app(token_verifier=Cognito(), input_hasher=InputHasher(active=1, keys={1: secret}))
    if "KINO_STORE_PROFILE" in os.environ:
        from core_api.store_install import install_store
        from core_api.store_profile import load_profile

        install_store(app, load_profile(os.environ["KINO_STORE_PROFILE"]))
    return app
