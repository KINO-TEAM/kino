"""CUST-01. Test-only examples under ADR-016, not a real directory or a retention decision.

docs/decisions/ADR-014-order-edits-and-contacts.md explicitly requires separate opt-in
registration, per-order copying and dropping stale detail when the base address changes.
D09 does not decide deletion propagation. Here only cross-store effects are checked.
"""

import logging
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
    assert a.lookup(PHONE) is None
    assert b.lookup(PHONE).address == TEMP
    assert b.orders[0].address == TEMP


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


@pytest.fixture
def synthetic_owner(migrator_engine):
    from sqlalchemy import text

    store, actor = uuid4(), uuid4()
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
    yield store, actor
    # Only synthetic rows of this test in the disposable kino_test database.
    with migrator_engine.begin() as db:
        db.execute(text("DELETE FROM shared.idempotency_records WHERE store_id=:s"), {"s": store})
        db.execute(text("DELETE FROM access.memberships WHERE store_id=:s"), {"s": store})
        db.execute(text("DELETE FROM access.stores WHERE id=:s"), {"s": store})
        db.execute(text("DELETE FROM access.users WHERE id=:a"), {"a": actor})


@pytest.mark.integration
def test_default_core_rejects_contact_without_directory_write(
    migrated_database, migrator_engine, synthetic_owner, caplog, monkeypatch
):
    """Observe SQLAlchemy DML on the default router's test engine, without a fake directory."""
    from core_api import main
    from fastapi.testclient import TestClient
    from pydantic import SecretStr
    from restaurant.access.public import DevTokens
    from restaurant.shared.idempotency import InputHasher
    from sqlalchemy import event, text
    from sqlalchemy.sql import visitors

    store, actor = synthetic_owner
    tokens = DevTokens(SecretStr("a" * 40))
    create_engine = main.create_db_engine
    writes = set()

    def capture_tables(conn, clause, multiparams, params, execution_options):
        for node in visitors.iterate(clause):
            if getattr(node, "is_dml", False):
                writes.add(node.table.fullname)

    def observed_engine(*args, **kwargs):
        engine = create_engine(*args, **kwargs)
        event.listen(engine, "before_execute", capture_tables)
        return engine

    monkeypatch.setattr(main, "create_db_engine", observed_engine)
    app = main.create_app(
        migrated_database, token_verifier=tokens, input_hasher=InputHasher(1, {1: b"h" * 32})
    )
    caplog.set_level(logging.INFO)
    path = f"/v1/stores/{store}/orders"
    body = {"items": [{"menu_item_id": str(uuid4()), "quantity": 1}]}
    with TestClient(app) as client:
        client.headers["Authorization"] = f"Bearer {tokens.issue(actor)}"
        control = client.post(path, headers={"Idempotency-Key": str(uuid4())}, json=body)
        assert control.status_code == 422 and control.json()["code"] == "MENU_ITEM_NOT_FOUND"
        writes.clear()
        response = client.post(
            path,
            headers={"Idempotency-Key": str(uuid4())},
            json=dict(body, contact={"phone": PHONE, "address": TEMP}),
        )
        assert response.status_code == 422
        assert response.json()["code"] == "ORDER_FIELDS_UNSUPPORTED"
        assert "shared.idempotency_records" in writes
        assert writes <= {"shared.idempotency_records", "shared.write_guards"}
        assert all(value not in caplog.text + response.text for value in (PHONE, TEMP))
    with migrator_engine.connect() as db:
        count = text("SELECT count(*) FROM shared.write_guards WHERE store_id=:s")
        assert db.scalar(count, {"s": store}) == 0
        records = db.execute(
            text("SELECT status, result_body FROM shared.idempotency_records WHERE store_id=:s"),
            {"s": store},
        ).all()
        assert len(records) == 2 and all(tuple(row) == ("retryable", None) for row in records)
