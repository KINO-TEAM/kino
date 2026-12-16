"""migration과 통합 테스트가 로컬 DB로만 가게 막는다(ADR-003).

운영 DB에 migration을 적용하는 방법은 아직 없다. D06에서 배포 방식을 정할 때 함께 정한다.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from sqlalchemy import Connection

from restaurant.shared.db.settings import ConnectionSettings

LOOPBACK_ADDRESSES = ("127.0.0.1", "::1")

# libpq가 host 설정보다 우선하거나 다른 서버로 돌릴 수 있는 변수.
REDIRECTING_VARIABLES = ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE", "PGSYSCONFDIR")


class NotLocalDatabaseError(RuntimeError):
    """접속 대상이 이 컴퓨터의 로컬 개발 DB가 아니다."""


def require_local_target(
    settings: ConnectionSettings, environ: Mapping[str, str] = os.environ
) -> None:
    """접속하기 전에 부른다. 비밀번호가 다른 서버로 나가기 전에 멈춘다."""
    if settings.host not in (*LOOPBACK_ADDRESSES, "localhost"):
        raise NotLocalDatabaseError("KINO_DB_HOST가 로컬 주소가 아니에요.")
    redirecting = [name for name in REDIRECTING_VARIABLES if environ.get(name)]
    if redirecting:
        raise NotLocalDatabaseError(f"접속 대상을 바꾸는 변수를 지우세요: {', '.join(redirecting)}")


def require_local_connection(connection: Connection) -> None:
    """접속한 뒤 실제 주소로 한 번 더 확인한다."""
    driver = connection.connection.driver_connection
    if driver is None or driver.info.hostaddr not in LOOPBACK_ADDRESSES:
        raise NotLocalDatabaseError("실제로 연결된 주소가 로컬이 아니에요.")
