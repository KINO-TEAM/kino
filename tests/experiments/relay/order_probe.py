"""Only the generated app login. The caller never passes migration credentials."""

import os
from uuid import UUID

from opentelemetry.trace import get_current_span
from restaurant.access.public import AuthenticatedUser, StoreAccess
from restaurant.shared.db import UnitOfWork, create_db_engine, create_session_factory
from restaurant.workflows.public import OrderService
from sqlalchemy import URL

from tests.db01.domain_replay import place


def check():
    if not __debug__ or any(key.startswith("PG") for key in os.environ):
        raise RuntimeError("Use the disposable runner")
    assert get_current_span().is_recording()
    engine = create_db_engine(
        URL.create(
            "postgresql+psycopg",
            host="127.0.0.1",
            port=int(os.environ["RELAY_PORT"]),
            database="kino_test",
            username="kino_app",
            password=os.environ["RELAY_PASSWORD"],
        )
    )
    try:
        store = UUID(os.environ["RELAY_STORE"])
        user = AuthenticatedUser(UUID(os.environ["RELAY_USER"]))
        service = OrderService(StoreAccess(UnitOfWork(create_session_factory(engine))), user, store)
        item = UUID(os.environ["RELAY_ITEM"])
        created = place(service, item, key="collector-down")
        assert not created.replayed
        replay = place(service, item, key="collector-down")
        assert replay.replayed and replay.body == created.body
        print("CHECK same-process blocked exporter, order committed and replayed")
    finally:
        engine.dispose()
