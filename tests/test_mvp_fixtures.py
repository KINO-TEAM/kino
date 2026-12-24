"""Offline checks of mock inputs and expected answers, not real provider tests."""

import json
from collections import Counter
from datetime import datetime, time
from pathlib import Path
from uuid import UUID

import pytest
from kino_contracts.orders import OrderCreateRequest
from restaurant.access.public import AuthenticatedUser, Role, StoreContext
from restaurant.integrations.public import PracticeInbox
from restaurant.orders.public import calculate, quote
from restaurant.shared.money import Money

from fixtures.kitchen_rehearsal import Board, Signal

ROOT = Path(__file__).resolve().parents[1] / "fixtures"


def read(name):
    return json.loads((ROOT / "mvp" / name).read_text(encoding="utf-8"))


@pytest.fixture
def shift():
    return read("shift.json")


def test_pos_inputs_match_menu_options_and_quotes(shift):
    seed = json.loads((ROOT / "seed/pizzanews-menu.json").read_text(encoding="utf-8"))
    groups = {g["id"]: g for g in seed["option_groups"]}
    catalog = {
        UUID(m["id"]): {
            **m,
            "price": Money.from_contract(m["price"]),
            "groups": [groups[key] for key in m["option_group_ids"]],
        }
        for m in seed["menu_items"]
    }
    ctx = StoreContext(
        None, UUID(shift["store_id"]), AuthenticatedUser(UUID(int=5)), Role.OWNER, time(0)
    )
    assert set(shift["pos"]) == {"phone", "hall", "courier"}
    for row in shift["pos"].values():
        request = OrderCreateRequest.model_validate(row["request"])
        total = quote(calculate(ctx, row["request"]["items"], catalog))["total"]["amount"]
        assert all(a.kind == "discount" for a in request.adjustments)
        assert total - sum(a.amount for a in request.adjustments) == row["total_krw"]


def test_four_inboxes_isolate_scope_and_deduplicate(shift):
    store, other = UUID(shift["store_id"]), UUID(shift["other_store_id"])
    calls = []

    class Port:
        def create(self, source, operation, order):
            assert source == store
            calls.append(order.channel)
            return UUID(shift["external"][order.channel]["id"])

        def lookup(self, source, operation):
            pytest.fail("confirmed receipt should be reused")

    inbox = PracticeInbox(Port())
    assert set(shift["external"]) == {"baemin", "coupang_eats", "yogiyo", "ddangyo"}
    for channel, row in shift["external"].items():
        raw = row["packet"]
        assert inbox.receive(other, channel, raw).status == "SCOPE"
        assert inbox.receive(store, channel, dict(raw, total=0)).status == "INVALID"
        first = inbox.receive(store, channel, raw)
        assert first.status == "ACCEPTED" and first.order_id == UUID(row["id"])
        assert inbox.receive(store, channel, raw) == first
        assert inbox.receive(other, channel, dict(raw, store_id=str(other))).status == "SCOPE"
        assert inbox.receive(store, channel, dict(raw, version=2)).status == "CONFLICT"
    assert len(calls) == 4


def test_ticket_replay_and_stock(shift):
    store = UUID(shift["store_id"])
    orders = shift["pos"] | shift["external"]
    states = {
        name: UUID(int=i) for i, name in enumerate(("queued", "started", "ready", "cancelled"), 1)
    }
    board = Board(
        store,
        {
            (None, states["queued"]),
            (states["queued"], states["started"]),
            (states["started"], states["ready"]),
            (states["queued"], states["cancelled"]),
        },
    )
    totals = Counter()
    for index, (ref, row) in enumerate(orders.items(), 1):
        for seq, name in enumerate(row["kitchen"], 1):
            sig = Signal(store, UUID(row["id"]), UUID(int=index * 100 + seq), seq, states[name])
            assert board.accept(sig)
            assert not board.accept(sig)
        if "started" in row["kitchen"]:
            for recipe, count in row["recipe_counts"].items():
                for ingredient, amount in shift["recipes_g"][recipe].items():
                    totals[ingredient] += count * amount
        if row.get("completion") in {"ack", "unknown"}:
            assert ref in shift["external"] and row["kitchen"][-1] == "ready"
    assert len(board.snapshot()) == len(orders) == 7
    assert dict(totals) == shift["expected_consumed_g"]


def test_reservation_versions_and_toss_dedup(shift):
    ops = read("operations.json")
    latest = {}
    for r in ops["reservations"]:
        assert r["ref"] in shift["pos"]
        assert r["version"] > latest.get(r["ref"], {}).get("version", 0)
        latest[r["ref"]] = r
    assert [r["job"] for r in latest.values() if r["state"] == "active"] == ops["expected_jobs"]
    matches = {}
    for r in ops["toss"]:
        if r["ref"] in shift["pos"] and r["amount"] == shift["pos"][r["ref"]]["total_krw"]:
            matches[r["transaction"]] = r["ref"]
    assert matches == ops["expected_matches"]


def test_paid_extras_and_old_prices_stay_out_of_quote(shift):
    data = read("operations.json")["price_preview"]
    before = data["before_krw"]
    assert before["combo_l"] == shift["pos"]["hall"]["total_krw"] - before["cheese"]
    expected = {k: v + (1000 if k in {"combo_l", "beef_r"} else 0) for k, v in before.items()}
    assert data["after_krw"] == expected


def test_context_targets_and_label_separation(shift):
    cases = read("intent.json")
    orders = shift["pos"] | shift["external"]
    last = max(orders, key=lambda key: datetime.fromisoformat(orders[key]["accepted_at"]))
    assert last == "ddangyo"
    assert len({c["id"] for c in cases}) == len(cases)
    assert {c["workflow"] for c in cases} == set(range(1, 7))
    for case in cases:
        answer = case["expected"]
        assert "expected" not in case["input"]
        assert answer["action"] in {"read", "ask", "preview", "suggest", "silent", "deny"}
        assert answer.get("order") is None or answer["order"] in orders
        if answer["intent"] == "latest":
            assert answer["order"] == last
        if "correction_of" in case:
            assert case["correction_of"] in {c["id"] for c in cases}


def test_memory_only_uses_live_scoped_references(shift):
    memory = read("memory.json")
    assert memory["as_of"] == shift["as_of"]
    usable = []
    for name, row in memory["entries"].items():
        assert set(row) == {*memory["active"], "ref", "revision", "expires_at"}
        assert row["ref"] in shift["pos"] | shift["external"]
        UUID(shift[row["store"]])
        live = datetime.fromisoformat(row["expires_at"]) > datetime.fromisoformat(memory["as_of"])
        if live and memory["active"].items() <= row.items():
            usable.append(name)
    assert usable == memory["expected_usable"] == ["edit"]


def test_peak_excludes_completed_and_cancelled_tickets(shift):
    load = read("operations.json")["load"]
    pending = {
        k: r
        for k, r in (shift["pos"] | shift["external"]).items()
        if r["kitchen"][-1] in {"queued", "started"}
    }
    assert set(pending) == set(load["orders"])
    pizzas = sum(
        n
        for row in pending.values()
        for k, n in row["recipe_counts"].items()
        if "dough" in shift["recipes_g"][k]
    )
    assert pizzas == load["unfinished_pizzas"]
    now = datetime.fromisoformat(shift["as_of"])
    first = min(datetime.fromisoformat(row["accepted_at"]) for row in pending.values())
    assert (now - first).total_seconds() == 60 * load["oldest_minutes"]
