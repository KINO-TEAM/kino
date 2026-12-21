"""Local-only practice POS smoke test. Run with the Playwright Python package."""

import argparse

from playwright.sync_api import Route, expect, sync_playwright

ORIGIN = "http://127.0.0.1:5139"


def local_only(route: Route) -> None:
    request = route.request
    if request.method == "GET" and request.url.startswith(ORIGIN + "/"):
        route.continue_()
    else:
        route.abort()


def smoke(chromium: bool) -> None:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=None if chromium else "chrome")
        context = browser.new_context(
            viewport={"width": 1280, "height": 800}, service_workers="block"
        )
        context.route("**/*", local_only)
        page = context.new_page()
        page.set_default_timeout(7000)
        page.goto(ORIGIN)
        expect(page.get_by_role("button", name="연습 모드", exact=True)).to_be_visible()
        page.get_by_role("button", name="주문·판매").click()
        ledger = page.get_by_role("region", name="주문 목록")
        ledger.locator("tr[aria-selected]").first.click()
        detail = page.get_by_role("dialog", name="주문 상세", exact=True)
        dialog = page.get_by_role("dialog", name="주문 수정")
        queue = page.get_by_role("complementary", name="오더 대기창")
        memo = dialog.get_by_label("주문 메모", exact=True)
        original = memo.input_value()
        memo.fill("KINO 연습 주문 수정 취소")
        dialog.get_by_role("button", name="수정 취소").click()
        expect(detail).to_be_hidden()
        queue.get_by_role("button", name="번 주문").first.click()
        expect(memo).to_have_value(original)
        dialog.get_by_role("button", name="수정창 닫기").click()
        expect(detail).to_be_hidden()
        expect(queue).to_be_visible()
        page.get_by_role("button", name="키노 비서 열기").click()
        prompt = page.get_by_label("키노에게 명령")
        expect(prompt).to_be_visible()
        page.get_by_role("button", name="비서 창 닫기").click()
        expect(prompt).to_be_hidden()
        browser.close()
        print("PASS  1280×800 연습 모드 · 주문 수정 취소 · 비서 창 열기/닫기")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--chromium", action="store_true")
    smoke(parser.parse_args().chromium)
