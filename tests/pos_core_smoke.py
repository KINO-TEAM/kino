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
    submissions = []
    lookups = []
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
            if path == PREFIX + "1/orders" and not submissions:
                submissions.append((req.headers.get("idempotency-key"), req.post_data))
                result = route.fetch(max_redirects=0)
                assert result.status == 201
                receipts.append(result.json())
                return route.abort()
            if path == PREFIX + "1/orders/recover" and receipts and not lookups:
                lookups.append((req.headers.get("idempotency-key"), req.post_data))
                assert lookups == submissions and all(lookups[0])
                return route.continue_()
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
    p.get_by_text("접수 결과 미확인", exact=False).wait_for()
    assert not lookups
    with p.expect_response(
        lambda r: r.url == PREFIX + "1/orders/recover" and r.request.method == "POST"
    ) as recovery:
        p.get_by_role("button", name="접수 결과 조회", exact=False).click()
    assert recovery.value.status == 200
    assert recovery.value.headers.get("cache-control") == "no-store"
    original = recovery.value.json()
    assert all(original[k] == v for k, v in receipts[0].items())
    assert original["total"]["amount"] == 24900
    p.get_by_role("button", name=f"{original['order_no']}번 주문 열기").click()
    expect(p.locator(".receipt__turn")).to_have_text(f"#{original['order_no']}")
    assert len(submissions) == len(lookups) == 1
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
            print("PASS: local POS order recovery, reopen and store isolation")
        finally:
            browser.close()
