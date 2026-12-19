"""Local development only. Adds one synthetic menu and order to the local Core seed."""

import argparse
import subprocess
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import Route, expect, sync_playwright

ORIGIN = "http://127.0.0.1:5139"
ROOT = Path(__file__).resolve().parents[1]
PREFIX = ORIGIN + "/__kino_core/v1/stores/00000000-0000-4000-8000-00000000d00"


def run(browser):
    name = "검증피자" + uuid4().hex[:9]
    keys = []
    receipts = []
    unexpected = []

    def local(route: Route):
        req = route.request
        path = req.url.split("?")[0]
        if not path.startswith(ORIGIN + "/") or "/agent" in path or "/mcp" in path:
            unexpected.append(req.method)
            return route.abort()
        if req.method == "GET":
            return route.continue_()
        if req.method == "POST":
            if path in {PREFIX + "1/menu-items", PREFIX + "1/orders/quote"}:
                return route.continue_()
            if path == PREFIX + "1/orders" and len(keys) < 2:
                keys.append(req.headers.get("idempotency-key"))
                result = route.fetch(max_redirects=0)
                assert result.status == 201
                receipts.append(result.json())
                if len(keys) == 1:
                    return route.abort()
                assert result.headers.get("idempotent-replayed") == "true"
                return route.fulfill(response=result)
        unexpected.append(req.method)
        return route.abort()

    def login(store):
        page = browser.new_page(viewport={"width": 1280, "height": 800}, service_workers="block")
        page.set_default_timeout(9000)
        page.route("**/*", local)
        page.goto(ORIGIN + "/?core")
        page.get_by_role("button", name="매장 " + store, exact=True).click()
        role = "owner" if store == "A" else "other-owner"
        secret = subprocess.check_output(
            [str(ROOT / "kino"), "token", role],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=20,
        ).strip()
        try:
            page.get_by_label("개발용 토큰").fill(secret)
        except Exception:
            raise RuntimeError("개발용 토큰 입력 실패") from None
        finally:
            del secret
        expected = PREFIX + ("1" if store == "A" else "2") + "/orders?limit=100"
        with page.expect_response(
            lambda r: r.url == expected and r.request.method == "GET"
        ) as listing:
            page.get_by_role("button", name="매장 열기").click()
        assert listing.value.status == 200
        if store == "B":
            assert all(row["id"] != receipts[0]["id"] for row in listing.value.json()["items"])
        page.get_by_text("로컬 Core · 매장 " + store, exact=True).wait_for()
        return page

    p = login("A")
    p.get_by_role("button", name="메뉴 관리").click()
    p.get_by_role("button", name="메뉴 추가").click()
    p.locator(".cnew__input").nth(0).fill(name)
    p.locator(".cnew__input").nth(1).fill("24900")
    with p.expect_response(
        lambda r: r.request.method == "POST" and r.url.endswith("/menu-items")
    ) as created:
        p.get_by_role("button", name="등록", exact=True).click()
    assert created.value.status == 201
    p.get_by_role("button", name="새 주문", exact=True).click()
    p.locator(".menu-key").filter(has_text=name).click()
    p.locator("button.go").click()
    p.get_by_text("연결이 끊겨 저장", exact=False).wait_for()
    with p.expect_response(
        lambda r: r.url.endswith("/orders") and r.request.method == "POST"
    ) as retry:
        p.locator("button.go").click()
    assert retry.value.status == 201
    assert len(keys) == 2 and keys[0] and keys[0] == keys[1]
    assert receipts[0] == receipts[1] and receipts[0]["total"]["amount"] == 24900
    p.close()
    p = login("A")
    row = p.get_by_role("row").filter(has_text=name)
    expect(row).to_have_count(1)
    with p.expect_response(lambda r: r.url.endswith("/orders/" + receipts[0]["id"])) as detail:
        row.click()
    stored = detail.value.json()
    assert all(stored[k] == v for k, v in receipts[0].items())
    expect(p.get_by_role("button", name="주문 수정", exact=True)).to_be_disabled()
    p.get_by_role("link", name="매장 변경").click()
    expect(p.locator("#local-token")).to_have_value("")
    p.close()
    p = login("B")
    expect(p.get_by_text(name, exact=True)).to_have_count(0)
    assert not unexpected
    p.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-local-fixtures", action="store_true", required=True)
    parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        try:
            run(browser)
            print("PASS: local POS order replay, reopen and store isolation")
        finally:
            browser.close()
