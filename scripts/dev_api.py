"""개발용 토큰을 받는 로컬 API 서버. ./kino api가 실행한다.

개발용 인증은 이 파일로 띄운 서버에서만 켜진다. core_api.main은 환경변수로 켜지지 않으므로
.env가 셸이나 서버 환경에 통째로 들어가도 영향을 받지 않는다(ADR-008).
"""

import os

from core_api.main import create_app
from fastapi import FastAPI
from restaurant.access.public import dev_token_verifier
from restaurant.shared.db import DatabaseSettings, SettingsError
from restaurant.shared.idempotency import InputHasher


def create_dev_app() -> FastAPI:
    database = DatabaseSettings()
    verifier = dev_token_verifier(database)
    if verifier is None:
        raise SettingsError("KINO_ENV=development가 아니에요. ./kino api로 실행하세요.")
    raw = os.environ.get("KINO_DEV_INPUT_SECRET", "").encode()
    if len(raw) < 32 or raw == os.environ.get("KINO_DEV_AUTH_SECRET", "").encode():
        raise SettingsError("개발용 입력 해시에는 독립된 32바이트 이상 키가 필요해요.")
    return create_app(
        database,
        token_verifier=verifier,
        input_hasher=InputHasher(active=1, keys={1: raw}),
        order_recovery=database.host == "127.0.0.1" and database.name in {"kino_dev", "kino_test"},
    )
