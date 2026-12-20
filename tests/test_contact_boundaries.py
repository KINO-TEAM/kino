"""CUST-01. Synthetic snapshots only. No production directory or retention policy."""

import logging
import re
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from kino_contracts.orders import ContactInput, OrderCreateRequest

PHONE = "00000000000"
OTHER = "00000000001"
HOME = "synthetic-base"
TEMP = "synthetic-once"


def test_changed_base_never_copies_old_detail_or_mutates_directory():
    book = Sandbox("A")
    source = ContactInput(phone=PHONE, address=HOME, address_detail="old-unit")
    book.register(source, consent=True)
    source.address = "mutable"
    first = book.capture(PHONE)
    changed = book.capture(PHONE, address=TEMP)
    assert changed.address == TEMP and changed.address_detail is None
    assert first.address == HOME and first.address_detail == "old-unit"
    changed.address = HOME
    assert book.orders[1].address == TEMP
    assert book.lookup(PHONE).address == HOME


def test_explicit_registration_is_separate_from_order(caplog):
    caplog.set_level(logging.INFO)
    book = Sandbox("A")
    result = book.capture(OTHER, address=TEMP)
    assert book.lookup(OTHER) is None
    book.register(result, consent=False)
    assert book.lookup(OTHER) is None
    book.register(result, consent=True)
    assert book.lookup(OTHER).address == TEMP
    assert [r.message for r in caplog.records if r.name == __name__] == ["captured", "registered"]
    assert OTHER not in caplog.text and TEMP not in caplog.text


def test_separate_store_views_and_deletion_boundaries():
    a = Sandbox("A")
    b = Sandbox("B", directory=a.directory)
    a.register(ContactInput(phone=PHONE, address=HOME), consent=True)
    assert not b.lookup(PHONE)
    b.register(ContactInput(phone=PHONE, address=TEMP), consent=True)
    a.capture(PHONE)
    b.capture(PHONE)
    a.forget(PHONE)
    assert a.lookup(PHONE) is None and a.orders[0].address == HOME
    assert b.lookup(PHONE).address == TEMP
    b.orders.clear()
    assert b.lookup(PHONE).address == TEMP and a.orders[0].address == HOME


@dataclass
class Sandbox:
    """A single fake store session. Contact lifetime is controlled by test steps only."""

    store: str
    directory: dict[tuple[str, str], ContactInput] = field(default_factory=dict, repr=False)
    orders: list[ContactInput] = field(default_factory=list, repr=False)

    def register(self, contact: ContactInput, *, consent: bool):
        if consent is not True:
            return
        if not isinstance(contact.phone, str):
            raise ValueError("missing phone")
        key = (self.store, contact.phone)
        if key in self.directory:
            raise ValueError("already registered")
        self.directory[key] = contact.model_copy(deep=True)
        logging.getLogger(__name__).info("registered")

    def lookup(self, phone: str):
        contact = self.directory.get((self.store, phone))
        return contact.model_copy(deep=True) if contact else None

    def capture(self, phone: str, *, address: str | None = None):
        fields = (self.lookup(phone) or ContactInput(phone=phone)).model_dump()
        if address is not None and fields.get("address") != address:
            fields.update(address=address, address_detail=None)
        request = OrderCreateRequest(
            items=[{"menu_item_id": uuid4(), "quantity": 1}],
            fulfillment_type="delivery",
            contact=ContactInput(**fields),
        )
        assert isinstance(request.contact, ContactInput)
        self.orders.append(request.contact.model_copy(deep=True))
        logging.getLogger(__name__).info("captured")
        return request.contact

    def forget(self, phone: str):
        self.directory.pop((self.store, phone), None)


@pytest.mark.integration
def test_default_core_rejects_contact_without_directory_write(
    migrated_database, migrator_engine, caplog
):
    """Exercise the default Core router under a synthetic member, without the sandbox."""
    from core_api.main import create_app
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.shared.idempotency import InputHasher
    from sqlalchemy import Engine, event, text

    store, actor = uuid4(), uuid4()
    tokens = DevTokens(SecretStr("a" * 40))
    app = create_app(
        migrated_database, token_verifier=tokens, input_hasher=InputHasher(1, {1: b"h" * 32})
    )
    with migrator_engine.begin() as db:
        db.execute(
            text("INSERT INTO access.stores (id,name,created_at) VALUES (:s,'A',now())"),
            {"s": store},
        )
        db.execute(
            text("INSERT INTO access.users (id,display_name,created_at) VALUES (:a,'A',now())"),
            {"a": actor},
        )
        db.execute(
            text(
                "INSERT INTO access.memberships (user_id,store_id,role,created_at) "
                "VALUES (:a,:s,'owner',now())"
            ),
            {"a": actor, "s": store},
        )

    writes = []

    def capture_tables(conn, cursor, statement, parameters, ctx, many):
        normalized = " ".join(statement.lower().replace('"', "").split())
        # Includes the guard DELETE issued through a CTE. Keep table names only.
        writes.extend(
            re.findall(
                r"\b(?:insert into|update|delete from|merge into) ([a-z_][\w.]*)", normalized
            )
        )

    try:
        caplog.set_level(logging.INFO)
        with TestClient(app) as client:
            event.listen(Engine, "before_cursor_execute", capture_tables)
            try:
                response = client.post(
                    f"/v1/stores/{store}/orders",
                    headers={
                        "Authorization": f"Bearer {tokens.issue(actor)}",
                        "Idempotency-Key": str(uuid4()),
                    },
                    json={
                        "items": [{"menu_item_id": str(uuid4()), "quantity": 1}],
                        "contact": {"phone": PHONE, "address": TEMP},
                    },
                )
            finally:
                event.remove(Engine, "before_cursor_execute", capture_tables)
        assert response.status_code == 422
        assert response.json()["code"] == "ORDER_FIELDS_UNSUPPORTED"
        assert set(writes) == {"shared.idempotency_records", "shared.write_guards"}
        with migrator_engine.connect() as db:
            assert (
                db.scalar(
                    text("SELECT count(*) FROM shared.write_guards WHERE store_id=:s"), {"s": store}
                )
                == 0
            )
            record = db.execute(
                text(
                    "SELECT status, result_body FROM shared.idempotency_records WHERE store_id=:s"
                ),
                {"s": store},
            ).one()
            assert tuple(record) == ("retryable", None)
        assert all(value not in caplog.text + response.text for value in (PHONE, TEMP))
    finally:
        with migrator_engine.begin() as db:
            for table in (
                "shared.idempotency_records",
                "shared.audit_entries",
                "shared.outbox_events",
                "orders.order_item_options",
                "orders.order_adjustments",
                "orders.order_items",
                "orders.orders",
                "access.memberships",
            ):
                db.execute(text(f"DELETE FROM {table} WHERE store_id=:s"), {"s": store})
            db.execute(text("DELETE FROM access.stores WHERE id=:s"), {"s": store})
            db.execute(text("DELETE FROM access.users WHERE id=:a"), {"a": actor})
