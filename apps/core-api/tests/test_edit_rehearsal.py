"""ORD-04 테스트 앱 전용. 실제 DB, 정책, 운영 REST는 변경하지 않는다.

docs/decisions/open-questions.md D02의 일부 결정만 검사한다.
- ADR-014-order-edits-and-contacts.md 13~14행과 20행. 기존 수량은 접수 단가를
  유지하고 추가·교체 수량만 현재가로 분리한다. 연습용 수금 완료 주문의 합계 변경을 막는다.
- ADR-016-local-validation.md의 테스트 경계. 조리 전 미수 합성 주문 한 건의
  편집 허용 판정은 테스트 입력이다. 운영 권한·조리 후 변경·환불 규칙을 정의하지 않는다.
- docs/contracts/menu-orders-v1-draft.md 주문 수정 부록. If-Match는 동시 수정 방지용이다.
  같은 멱등 키로 재요청하는 운영 쓰기는 별도 검증 대상이다.
"""

from dataclasses import dataclass, replace
from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from kino_contracts.orders import (
    Order,
    OrderEditQuote,
    OrderEditQuoteRequest,
    OrderPatch,
    OrderUpdated,
)
from pydantic import MISSING


def test_unsaved_restore_keeps_two_historical_prices_and_adds_one_current_copy(shop):
    before = shop.detail()
    assert before["total"]["amount"] == 72700
    more = shop.more()
    first = shop.quote(more)
    assert [x["line_total"]["amount"] for x in first["items"]] == [47800, 50800]
    assert first["total"]["amount"] == 98600
    cheese = shop.cheese()
    changed = shop.quote(cheese)
    assert changed["total"]["amount"] == 104600
    assert changed["items"][1]["selected_options"][0]["name"] == "치즈크러스트"
    assert shop.quote(more) == first
    assert shop.detail() == before
    saved = shop.patch(more, 98600)
    assert saved.status_code == 200 and saved.json() == {"id": before["id"], "version": 2}
    after = shop.detail()
    for key in ("id", "order_no", "ordered_at", "business_date", "adjustments"):
        assert after[key] == before[key]
    assert after["items"][:2] == before["items"]
    assert len({x["id"] for x in after["items"]}) == 3
    assert after["items"][2]["unit_price"]["amount"] == 25900
    assert after["total"] == first["total"]


def test_cheese_replaces_only_one_pizza(shop):
    lines = shop.cheese()
    assert shop.quote(lines)["total"]["amount"] == 104600
    assert shop.patch(lines, 104600).status_code == 200
    saved = shop.detail()
    assert [i["unit_price"]["amount"] for i in saved["items"]] == [23900, 29900, 24900, 25900]
    assert [i["quantity"] for i in saved["items"]] == [1, 1, 1, 1]
    assert saved["total"]["amount"] == 104600


@pytest.mark.parametrize("decision", [None, False, 1, "unknown"])
def test_no_edit_without_explicit_fixture_permission(shop, decision):
    lines = shop.more()
    shop.quote(lines)
    before = shop.detail()
    shop.allowed = decision
    assert shop.preview(lines).status_code == 403
    assert shop.patch(lines, 98600).status_code == 403
    assert shop.detail() == before


def test_paid_or_changed_price_blocks_commit(shop):
    lines = shop.more()
    shop.quote(lines)
    shop.current += 500
    assert shop.patch(lines, 98600).json()["detail"] == "QUOTE_CHANGED"
    shop.mark_paid()
    before = shop.detail()
    assert shop.patch(lines, 99100).json()["detail"] == "PAID_TOTAL_CHANGED"
    assert shop.detail() == before


def test_store_order_and_line_identity_are_not_interchangeable(shop):
    before = shop.detail()
    for url in [
        shop.path.replace(str(shop.store), str(uuid4())),
        shop.path.replace(before["id"], str(uuid4())),
    ]:
        assert shop.client.get(url).status_code == 404
        assert shop.patch(shop.more(), 98600, url=url).status_code == 404
    other = Shop()
    with TestClient(other.app()) as client:
        other.client = client
        untouched = other.detail()
        assert shop.client.get(other.path).status_code == 404
        assert shop.patch(shop.more(), 98600, url=other.path).status_code == 404
        assert other.detail() == untouched
    foreign, second = shop.more()
    for bad in [
        dict(foreign, order_item_id=str(other.original[0].id)),
        second,
        dict(foreign, unit_price=0),
        dict(foreign, menu_item_id=str(uuid4())),
    ]:
        assert shop.preview([bad, second]).status_code == 422
        assert shop.patch([bad, second], 98600).status_code == 422
    assert shop.detail() == before


def test_stale_missing_and_ambiguous_versions_fail_closed(shop):
    before = shop.detail()
    for version in ("0", "2", "*", "01"):
        assert shop.preview(shop.more(), version).status_code == 412
        assert shop.patch(shop.more(), 98600, version).status_code == 412
    missing = shop.client.patch(shop.path, json={"items": shop.more(), "expected_total": 98600})
    assert 400 <= missing.status_code < 500
    duplicate = shop.client.patch(
        shop.path,
        headers=[("If-Match", "1"), ("If-Match", "1")],
        json={"items": shop.more(), "expected_total": 98600},
    )
    assert duplicate.status_code == 412
    assert shop.detail() == before


def test_same_total_different_composition_does_not_prove_success(shop):
    before = shop.detail()
    more = shop.more()
    preview = shop.quote(more)
    shop.lose = True
    assert shop.patch(more, 98600).status_code == 503
    shop.lines = (*shop.lines[:2], replace(shop.lines[2], cheese=True))
    assert shop.detail()["total"] == preview["total"]
    assert shop.reconcile(before, more, preview) == "MANUAL"
    assert len(shop.history) == 1


def test_lost_response_reconcile_detail_first_and_reject_stale_edit(shop):
    lines = shop.more()
    preview = shop.quote(lines)
    before = shop.detail()
    shop.lose = True
    assert shop.patch(lines, 98600).status_code == 503
    assert shop.reconcile(before, lines, preview) == "MATCH_ONLY"
    assert shop.trace[-2:] == ["PATCH", "GET"]
    assert shop.reconcile(before, shop.cheese(), preview) == "MANUAL"
    # A separate stale submission, not a replay of an idempotency key.
    assert shop.patch(lines, 98600).status_code == 412
    assert shop.history == [(shop.actor, shop.store, shop.order, 2, shop.lines)]
    assert shop.detail()["version"] == 2
    assert len(shop.history) == 1


@pytest.mark.integration
def test_default_order_routes_do_not_expose_synthetic_editor(catalog):
    client, root = catalog
    url = root + "/orders/" + str(uuid4())
    assert 400 <= client.patch(url, json={}).status_code < 500
    assert 400 <= client.post(url + "/quote", json={}).status_code < 500
    for path, verbs in client.app.openapi()["paths"].items():
        if "/orders/{" in path:
            assert "patch" not in verbs and not path.endswith("/quote")


@pytest.fixture
def shop():
    instance = Shop()
    instance.allowed = True  # Explicit input: this synthetic order is still editable.
    with TestClient(instance.app()) as instance.client:
        yield instance


def money(amount):
    return {"currency": "KRW", "amount": amount}


@dataclass(frozen=True)
class Line:
    id: UUID
    qty: int
    unit: int
    cheese: bool = False


class Shop:
    """One synthetic takeout order and one menu item. Only the fixture grants editability."""

    def __init__(self):
        self.store, self.order, self.menu, self.crust, self.group, self.actor = [
            uuid4() for _ in range(6)
        ]
        self.path = f"/v1/stores/{self.store}/orders/{self.order}"
        self.original = (Line(uuid4(), 2, 23900), Line(uuid4(), 1, 24900))
        self.lines = self.original
        self.version = 1
        self.allowed = None
        self.paid = False
        self.current = 25900
        self.lose = False
        self.lock = Lock()
        self.trace = []
        self.history = []

    def mark_paid(self):
        self.paid = True

    def more(self):
        return [
            {"menu_item_id": str(self.menu), "order_item_id": str(x.id), "quantity": 2}
            for x in self.original
        ]

    def cheese(self):
        first, second = self.more()
        return [
            dict(first, quantity=1),
            {
                "menu_item_id": str(self.menu),
                "quantity": 1,
                "options": [{"option_id": str(self.crust)}],
            },
            second,
        ]

    def detail(self):
        r = self.client.get(self.path)
        assert r.status_code == 200
        return r.json()

    def preview(self, lines, version="1"):
        return self.client.post(
            self.path + "/quote", headers={"If-Match": version}, json={"items": lines}
        )

    def quote(self, lines):
        r = self.preview(lines)
        assert r.status_code == 200
        return r.json()

    def patch(self, lines, total, version="1", url=None):
        return self.client.patch(
            url or self.path,
            headers={"If-Match": version},
            json={"items": lines, "expected_total": total},
        )

    def reconcile(self, before, lines, preview):
        # This rehearsal checks an increase of the second line by one pizza only.
        # A matching detail never proves which operation produced it.
        after = self.detail()
        for k in ("id", "order_no", "ordered_at", "business_date", "adjustments", "payment_status"):
            if after[k] != before[k]:
                return "MANUAL"
        if after["version"] != before["version"] + 1 or after["total"] != preview["total"]:
            return "MANUAL"
        original = before["items"]
        if len(original) != 2 or len(lines) != 2 or len(preview["items"]) != 2:
            return "MANUAL"
        if len(after["items"]) != 3 or original != after["items"][:2]:
            return "MANUAL"
        for i, (item, request) in enumerate(zip(original, lines, strict=True)):
            if request != {
                "order_item_id": item["id"],
                "menu_item_id": item["menu_item_id"],
                "quantity": item["quantity"] + i,
            }:
                return "MANUAL"
        added = after["items"][2]
        if added["id"] in {row["id"] for row in original}:
            return "MANUAL"
        quoted = preview["items"][1]
        extra = quoted["line_total"]["amount"] - original[1]["line_total"]["amount"]
        expected = {
            "menu_item_id": original[1]["menu_item_id"],
            "quantity": 1,
            "selected_options": quoted["selected_options"],
            "name": quoted["name"],
            "unit_price": money(extra),
            "line_total": money(extra),
        }
        return "MATCH_ONLY" if all(added[k] == v for k, v in expected.items()) else "MANUAL"

    def options(self, cheese):
        if not cheese:
            return []
        return [
            dict(
                option_group_id=self.group,
                option_group_name="도우",
                price_rule="sum",
                option_id=self.crust,
                name="치즈크러스트",
                price_delta=money(4000),
                quantity=1,
            )
        ]

    def snapshot(self):
        items = [
            dict(
                id=x.id,
                menu_item_id=self.menu,
                name="불고기피자",
                quantity=x.qty,
                selected_options=self.options(x.cheese),
                unit_price=money(x.unit),
                line_total=money(x.qty * x.unit),
            )
            for x in self.lines
        ]
        total = money(sum(row["line_total"]["amount"] for row in items))
        return Order(
            id=self.order,
            order_no=45,
            version=self.version,
            items=items,
            status="accepted",
            channel="pos",
            fulfillment_type="takeout",
            table_label=None,
            customer_id=None,
            payment_method=None,
            payment_status="paid" if self.paid else "unpaid",
            ordered_at="2026-12-20T12:00:00+09:00",
            business_date="2026-12-20",
            contact=None,
            store_request=None,
            rider_request=None,
            utensils_needed=False,
            paid_at="2026-12-20T12:01:00+09:00" if self.paid else None,
            memo=None,
            created_by={"actor_type": "user", "actor_id": self.actor},
            items_total=total,
            adjustments=[],
            total=total,
        )

    def price(self, items):
        sources = {x.id: x for x in self.lines}
        saved = []
        quoted = []
        for row in items:
            if row.menu_item_id != self.menu or any(
                o.option_id != self.crust or o.quantity != 1 for o in row.options
            ):
                raise HTTPException(422, "UNKNOWN_SELECTION")
            original = None
            if row.order_item_id is not MISSING:
                original = sources.get(row.order_item_id)
                if original is None:
                    raise HTTPException(422, "UNKNOWN_LINE")
            cheese = bool(row.options)
            keep = 0
            subtotal = 0
            if original and original.cheese == cheese:
                keep = min(original.qty, row.quantity)
                saved.append(replace(original, qty=keep))
                subtotal = keep * original.unit
            extra = row.quantity - keep
            if extra:
                unit = self.current + (4000 if cheese else 0)
                saved.append(Line(uuid4(), extra, unit, cheese))
                subtotal += extra * unit
            quoted.append(
                dict(
                    name="불고기피자",
                    selected_options=self.options(cheese),
                    line_total=money(subtotal),
                )
            )
        total = sum(x.qty * x.unit for x in saved)
        return OrderEditQuote(items=quoted, total=money(total)), tuple(saved)

    def check(self, store_id, order_id, version=None):
        if (store_id, order_id) != (self.store, self.order):
            raise HTTPException(404, "NOT_FOUND")
        if version is None:
            return
        if version != [str(self.version)]:
            raise HTTPException(412, "VERSION_CONFLICT")
        if self.allowed is not True:
            raise HTTPException(403, "EDIT_NOT_CONFIRMED")

    def app(self):
        app = FastAPI()
        path = "/v1/stores/{store_id}/orders/{order_id}"

        @app.get(path, response_model=Order)
        def get(store_id: UUID, order_id: UUID):
            with self.lock:
                self.check(store_id, order_id)
                self.trace.append("GET")
                return self.snapshot()

        @app.post(path + "/quote", response_model=OrderEditQuote)
        def quote(
            store_id: UUID,
            order_id: UUID,
            data: OrderEditQuoteRequest,
            if_match: Annotated[list[str], Header()],
        ):
            with self.lock:
                self.check(store_id, order_id, if_match)
                if self.paid:
                    raise HTTPException(403, "NOT_UNPAID")
                return self.price(data.items)[0]

        @app.patch(path, response_model=OrderUpdated)
        def edit(
            store_id: UUID,
            order_id: UUID,
            data: OrderPatch,
            if_match: Annotated[list[str], Header()],
        ):
            with self.lock:
                self.check(store_id, order_id, if_match)
                if data.model_fields_set != {"items", "expected_total"}:
                    raise HTTPException(422, "MENU_ONLY")
                quote, lines = self.price(data.items)
                if self.paid:
                    if quote.total != self.snapshot().total:
                        raise HTTPException(409, "PAID_TOTAL_CHANGED")
                    raise HTTPException(403, "NOT_UNPAID")
                if quote.total.amount != data.expected_total:
                    raise HTTPException(409, "QUOTE_CHANGED")
                self.lines = lines
                self.version += 1
                self.history.append((self.actor, self.store, self.order, self.version, lines))
                self.trace.append("PATCH")
                if self.lose:
                    raise HTTPException(503, "SIMULATED_LOST_RESPONSE")
                return OrderUpdated(id=self.order, version=self.version)

        return app
