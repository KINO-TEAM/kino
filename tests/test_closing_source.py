import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from restaurant.access.public import Role

from fixtures.atomic import Store
from fixtures.closing.field import STORE
from fixtures.closing.ledgers import ITEMS, ORDERS
from fixtures.closing.source import OwnerCheck, Source, preview_csv, sample_csv

OWNER, OTHER, B = (UUID(int=n) for n in range(1, 4))
NOW = datetime(2026, 1, 3, tzinfo=UTC)
DAY = date(2026, 1, 2)
PIN = OwnerCheck(STORE, OWNER, 7, DAY, NOW + timedelta(minutes=1), True)
POS = Source(ORDERS.origin, "orders", True, True, False, True)
CHANNEL = replace(POS, origin=ITEMS.origin)


def setup_pair(check=PIN, pos=POS, channel=CHANNEL, role=Role.OWNER):
    db = Store({(STORE, OWNER), (B, OWNER), (STORE, OTHER)}, NOW)
    db.save(STORE, "role", OWNER, role)
    db.save(STORE, "closing-approval", OWNER, check)
    db.save(STORE, "closing-sources", DAY, (pos, channel))
    return db, db.session(STORE, OWNER)


def read(session, **kwargs):
    return preview_csv(session, 7, sample_csv(ORDERS), sample_csv(ITEMS), **kwargs).root


def test_same_session_concurrent_reads_are_pure_and_recheck_grants():
    db, session = setup_pair()
    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(read, (session, session))
    assert a == b
    assert a.scope == "orders" and a.base_total == a.other_total == 13000
    assert [r.delta for r in a.differences] == [100, -100]
    assert not db.keys and not db.audit and not db.events
    db.grants.clear()
    with pytest.raises(PermissionError):
        read(session)


@pytest.mark.parametrize(
    "patch",
    [
        {"verified": False},
        {"verified": 1},
        {"epoch": 8},
        {"actor": OTHER},
        {"store": B},
        {"day": date(2026, 1, 3)},
        {"expires_at": NOW},
    ],
)
def test_wrong_pin_binding_fails_before_decode(patch):
    _, session = setup_pair(replace(PIN, **patch))
    with pytest.raises(PermissionError):
        preview_csv(session, 7, b"invalid", b"invalid")


def test_relogin_cannot_reuse_another_account_or_store_confirmation():
    db, session = setup_pair()
    for store, actor in ((STORE, OTHER), (B, OWNER)):
        with pytest.raises(PermissionError):
            read(db.session(store, actor))
    db.save(STORE, "role", OWNER, Role.STAFF)
    with pytest.raises(PermissionError):
        read(session)
    db.save(STORE, "role", OWNER, Role.OWNER)
    db.now = PIN.expires_at
    with pytest.raises(PermissionError):
        read(session)
    db.save(
        STORE,
        "closing-approval",
        OWNER,
        replace(PIN, epoch=8, expires_at=db.now + timedelta(minutes=1)),
    )
    with pytest.raises(PermissionError):
        read(session)
    assert preview_csv(session, 8, sample_csv(ORDERS), sample_csv(ITEMS)).root.scope == "orders"


@pytest.mark.parametrize(
    "patch",
    [
        {"origin": POS.origin},
        {"permission": None},
        {"independent": None},
        {"route_verified": False},
        {"requires_reentry": True},
        {"requires_reentry": None},
    ],
)
def test_both_sources_must_be_authorized_and_independent(patch):
    _, session = setup_pair(channel=replace(CHANNEL, **patch))
    with pytest.raises(PermissionError):
        read(session)


def test_totals_permission_accepts_only_aggregate_csv_without_order_fields():
    _, session = setup_pair(pos=replace(POS, permission="totals"))
    with pytest.raises(ValueError):
        read(session)
    raw = [sample_csv(book, totals=True) for book in (ORDERS, ITEMS)]
    assert all(b"synthetic-S" not in csv and b"key" not in csv for csv in raw)
    result = preview_csv(session, 7, *raw)
    assert result.root.scope == "totals" and result.root.base_total == 13000
    assert "key" not in result.model_dump_json()


def test_missing_or_unconfirmed_key_never_links_orders():
    _, session = setup_pair(channel=replace(CHANNEL, key_verified=None))
    assert read(session).scope == "totals"
    _, session = setup_pair()
    pos = sample_csv(ORDERS).replace(b"synthetic-S01", b"")
    result = preview_csv(session, 7, pos, sample_csv(ITEMS)).root
    assert result.scope == "totals" and result.other_total == 13000


@pytest.mark.parametrize(
    "old,new",
    [
        (b"key", b"phone"),
        (b"order_total", b"settlement"),
        (b"04:00,", b"03:00,"),
        (b"after_store_discount", b"no_discount"),
        (b"partial_on_order_day", b"unknown"),
        (b"baemin", b"yogiyo"),
        (b"2026-01-02,", b"2026-01-03,"),
        (str(STORE).encode(), str(B).encode()),
        (b"synthetic-S02", b"synthetic-S01"),
        (b"6000", b"=6000"),
        (b"6000", b"-1"),
        (b"6000", b"\xff"),
        (b"90,2,", b"90,1,"),
    ],
)
def test_bad_input_discloses_no_cells_and_can_retry(old, new):
    _, session = setup_pair()
    raw = sample_csv(ITEMS)
    assert old in raw
    with pytest.raises(ValueError, match="^invalid synthetic CSV$"):
        preview_csv(session, 7, sample_csv(ORDERS), raw.replace(old, new))
    assert read(session).scope == "orders"


def test_excel_is_rejected_before_parsing():
    _, session = setup_pair()
    with pytest.raises(ValueError, match="Excel"):
        preview_csv(session, 7, b"", b"", format="xlsx")


@pytest.mark.parametrize("limit", ["orders", "totals"])
def test_simulated_csv_matches_web_example(limit):
    examples = Path(__file__).resolve().parents[1] / "fixtures/closing/comparison.json"
    totals_only = limit == "totals"
    _, active = setup_pair(pos=replace(POS, permission=limit))
    result = preview_csv(
        active,
        PIN.epoch,
        sample_csv(ORDERS, totals=totals_only),
        sample_csv(ITEMS, totals=totals_only),
    )
    assert result.model_dump(mode="json") == json.loads(examples.read_text(encoding="utf8"))[limit]
