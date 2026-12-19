"""쓰기 요청의 동일성, 허용된 저장 형태, 달력 경계."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from restaurant.shared import idempotency as idem
from restaurant.shared.clock import KST


def test_canonical_object_order_but_not_array_order_or_repeated_lines():
    signer = idem.InputHasher(1, {1: bytes(range(32))})
    first = signer.digest({"items": [1, 2, 1], "target": "A"})
    assert first == signer.digest({"target": "A", "items": [1, 2, 1]})
    assert first != signer.digest({"items": [1, 1, 2], "target": "A"})
    assert first != signer.digest({"items": [1, 2], "target": "A"})
    assert first != signer.digest({"items": [1, 2, 1], "target": "B"})
    assert first != signer.digest({"items": [1, 2, 1], "target": "A", "memo": "합성"})
    assert len(first) == 32


def test_old_hash_version_stays_verifiable_without_falling_back():
    old = idem.InputHasher(1, {1: bytes(range(32))})
    rotated = idem.InputHasher(2, {1: bytes(range(32)), 2: bytes(range(1, 33))})
    assert old.digest({}) == rotated.digest({}, version=1)
    assert old.digest({}) != rotated.digest({})
    with pytest.raises(ValueError):
        old.digest({}, version=2)
    with pytest.raises(ValueError):
        idem.InputHasher(1, {1: b"short"})
    assert repr(bytes(range(32))) not in repr(old)


@pytest.mark.parametrize("bad", [{"a": float("nan")}, {"a": {1: "x"}}, {"a": UUID(int=1)}])
def test_reject_ambiguous_non_json_input(bad):
    with pytest.raises(ValueError):
        idem.InputHasher(1, {1: bytes(32)}).digest(bad)


@pytest.mark.parametrize("key", ["", None, "x" * 65, "  ", "a\nb"])
def test_invalid_key(key):
    with pytest.raises(idem.InvalidKey):
        idem.validate_key(key)


def test_valid_keys():
    for key in ("a", "A" * 64):
        idem.validate_key(key)


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ((2023, 11, 30), (2024, 2, 29)),
        ((2024, 11, 30), (2025, 2, 28)),
        ((2025, 1, 31), (2025, 4, 30)),
        ((2025, 3, 1), (2025, 6, 1)),
    ],
)
def test_three_calendar_months_in_seoul_even_when_utc_date_differs(start, end):
    initial = datetime(*start, 0, 1, tzinfo=KST).astimezone(UTC)
    assert idem.expires_at(initial) == datetime(*end, 0, 1, tzinfo=KST)
    with pytest.raises(ValueError):
        idem.expires_at(initial.replace(tzinfo=None))


def test_only_declared_fields_can_cross_the_storage_boundary():
    fields = frozenset({"id", "items.name"})
    body = {"id": 1, "items": [{"name": "A"}]}
    assert idem.checked_body(body, fields) == body
    for unsafe in [
        {**body, "phone": "synthetic"},
        {"items": [{"name": "A", "memo": "synthetic"}]},
        {"id": {"contact": "synthetic"}},
        {"id": "synthetic", "address": None},
        {"items": [], "contact": []},
    ]:
        with pytest.raises(ValueError) as error:
            idem.checked_body(unsafe, fields)
        assert "synthetic" not in str(error.value)


@pytest.mark.parametrize(
    "name",
    [
        "phone",
        "contact",
        "memo",
        "address",
        "customer_name",
        "store_request",
        "rider_request",
        "authorization",
        "token",
        "password",
    ],
)
def test_sensitive_fields_still_fail_if_accidentally_listed(name):
    with pytest.raises(ValueError):
        idem.checked_body({"items": [{name: "synthetic-only"}]}, frozenset({f"items.{name}"}))


def test_menu_created_contract_does_not_expand_with_the_menu():
    allowed = frozenset({"menu_item_id", "name", "price.amount", "price.currency", "sale_status"})
    payload = {
        "menu_item_id": str(UUID(int=1)),
        "name": "예시",
        "price": {"amount": 1, "currency": "KRW"},
        "sale_status": "on_sale",
    }
    assert idem.checked_body(payload, allowed) == payload
    for unexpected in ({"option_group_ids": []}, {"version": 1}, {"description": "free text"}):
        with pytest.raises(ValueError):
            idem.checked_body({**payload, **unexpected}, allowed)


def test_operation_name_decides_whether_a_key_is_required():
    """키가 필요한 업무를 키 없는 경로로, 또는 반대로 선언할 수 없다."""
    fields = frozenset({"id"})
    for keyed in ("orders.order.create", "orders.payment.record"):
        idem.WriteContract(keyed, {1: fields})
        with pytest.raises(ValueError):
            idem.ChangeContract(keyed, fields)
    for keyless in ("catalog.option.update", "catalog.menu_group.delete"):
        idem.ChangeContract(keyless, fields)
        with pytest.raises(ValueError):
            idem.WriteContract(keyless, {1: fields})


def test_current_result_version_must_be_declared():
    for results in ({}, {2: frozenset({"id"})}, {0: frozenset(), 1: frozenset()}):
        with pytest.raises(ValueError):
            idem.WriteContract("probe.create", results)


@pytest.mark.parametrize("version", [None, 0, -1, True, "1"])
def test_versioned_change_needs_a_version(version):
    contract = idem.ChangeContract("probe.update", frozenset({"id"}))
    with pytest.raises(idem.VersionRequired):
        idem.ChangeRequest(contract, version, {}, UUID(int=1))


def test_unversioned_change_cannot_pretend_to_compare():
    contract = idem.ChangeContract(
        "catalog.option.sale_status.update", frozenset({"id"}), versioned=False
    )
    change = {
        "option_group_id": str(UUID(int=2)),
        "option_id": str(UUID(int=3)),
        "sale_status": "sold_out",
    }
    assert idem.ChangeRequest(contract, None, change, UUID(int=1)).expected_version is None
    with pytest.raises(ValueError):
        idem.ChangeRequest(contract, 1, change, UUID(int=1))


def test_field_that_became_sensitive_is_not_replayed(monkeypatch):
    contract = idem.WriteContract("probe.create", {1: frozenset({"id", "nickname"})})
    stored = {"id": "1", "nickname": "synthetic"}
    assert idem.replayed_body(contract, 1, stored) == stored
    monkeypatch.setattr(idem, "_SENSITIVE", idem._SENSITIVE | {"nickname"})
    with pytest.raises(idem.ResultUnavailable) as error:
        idem.replayed_body(contract, 1, stored)
    assert "synthetic" not in str(error.value)


@pytest.mark.parametrize("status", [199, 300, 409])
def test_success_must_be_a_success_status(status):
    with pytest.raises(ValueError):
        idem.WriteSuccess(status, {}, "probe", UUID(int=1))


@pytest.mark.parametrize("operation", ["probe.update", "probe.delete", "catalog.menu_item.update"])
@pytest.mark.parametrize("flag", [False, None, 0, ""])
def test_only_registered_exceptions_can_disable_version_checks(operation, flag):
    with pytest.raises(ValueError):
        idem.ChangeContract(operation, frozenset({"id"}), versioned=flag)


def test_unversioned_exception_rejects_a_different_command():
    contract = idem.ChangeContract(
        "catalog.option.sale_status.update", frozenset({"id"}), versioned=False
    )
    with pytest.raises(ValueError):
        idem.ChangeRequest(contract, None, {"price": 9000}, UUID(int=1))
