"""DB 접속 설정. 앱은 DatabaseSettings만 쓰고, migration 계정은 migrations/env.py만 읽는다."""

from __future__ import annotations

from typing import Any

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from restaurant.shared.db.engine import IDLE_IN_TRANSACTION_SECONDS


class SettingsError(ValueError):
    """설정이 없거나 잘못됐다. 어떤 이름이 문제인지만 담고 값은 담지 않는다."""


class ConnectionSettings(BaseSettings):
    """KINO_DB_* 환경변수. 로컬에서는 저장소 루트의 .env도 읽는다(환경변수가 우선)."""

    model_config = SettingsConfigDict(
        env_prefix="KINO_DB_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    host: str = "127.0.0.1"
    port: int = 54329
    name: str = "kino_dev"

    def __init__(self, **values: Any) -> None:
        # Pydantic 오류는 errors()·json()에 .env의 다른 값까지 담으므로 밖으로 내보내지 않는다.
        # except 밖에서 던져야 원래 오류가 __context__로도 따라가지 않는다.
        problems = None
        try:
            super().__init__(**values)
        except ValidationError as error:
            problems = ", ".join(
                f"{'.'.join(map(str, item['loc']))}: {item['type']}"
                for item in error.errors(include_input=False, include_context=False)
            )
        if problems:
            raise SettingsError(f"KINO_DB_* 설정을 확인하세요 ({problems})")

    def url_for(self, user: str, password: SecretStr) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=user,
            password=password.get_secret_value(),
            host=self.host,
            port=self.port,
            database=self.name,
        )


class DatabaseSettings(ConnectionSettings):
    """앱 실행 계정."""

    app_user: str = "kino_app"
    app_password: SecretStr
    # 실측값이 아닌 초기값이다. 0(제한 없음)은 받지 않는다(ADR-010).
    idle_in_transaction_seconds: int = Field(IDLE_IN_TRANSACTION_SECONDS, ge=5, le=300)

    @property
    def url(self) -> URL:
        return self.url_for(self.app_user, self.app_password)
