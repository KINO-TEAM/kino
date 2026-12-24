import re
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

origin = "http://127.0.0.1:47831"


def luminance(rgb):
    def linear(channel):
        v = int(channel) / 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return sum(
        weight * linear(c)
        for weight, c in zip((0.2126, 0.7152, 0.0722), re.findall(r"\d+", rgb), strict=True)
    )


def contrast(page):
    colors = page.locator(".ticket-state,.ticket-note,.ticket-number").evaluate_all(
        """nodes => nodes.map(n => [getComputedStyle(n).color,
        getComputedStyle(n.closest('article')).backgroundColor])"""
    )
    ratios = [(luminance(bg) + 0.05) / (luminance(fg) + 0.05) for fg, bg in colors]
    assert min(ratios) >= 4.5
    print("minimum contrast", round(min(ratios), 2))


def tab(page, name):
    button = page.locator("nav").get_by_role("button", name=name)
    button.tap()
    assert button.get_attribute("aria-pressed") == "true"


with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    context = browser.new_context(has_touch=True, is_mobile=True, locale="ko-KR")
    context.set_default_timeout(15000)
    pages = {"owner": context.new_page(), "kitchen": context.new_page()}
    errors = []
    allowed = {
        "",
        "app.js",
        "app.css",
        "app.webmanifest",
        "worker.js",
        "favicon.svg",
        "kino-192.png",
        "kino-512.png",
    }

    def watch(request):
        if request.url not in {origin + "/" + r + "/" + f for r in pages for f in allowed}:
            errors.append(request.url)

    server = subprocess.Popen(
        ["node", "serve.mjs"], cwd=Path(__file__).parent, stdout=subprocess.PIPE, text=True
    )
    try:
        assert server.stdout.readline().strip() == origin + "/owner/"
        for path in ["/", "/index.html", "/verification/", "/__kino_core", "/owner/?core=1"]:
            assert context.request.get(origin + path).status == 404
        for role, page in pages.items():
            path = "/" + role + "/"
            manifest = context.request.get(origin + path + "app.webmanifest").json()
            assert manifest["id"] == manifest["scope"] == manifest["start_url"] == path
            assert manifest["display"] == "standalone"
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", watch)
            page.goto(origin + path)
            page.get_by_text("미완료 피자").wait_for()
            assert ("점주" if role == "owner" else "주방") in page.title()
            page.wait_for_function("() => !!navigator.serviceWorker.controller")
            assert page.evaluate("navigator.serviceWorker.controller.scriptURL") == (
                origin + path + "worker.js"
            )
            for w, h in [(390, 844), (844, 390), (768, 1024), (1024, 768)]:
                page.set_viewport_size({"width": w, "height": h})
                page.evaluate("document.fonts.ready")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            tab(page, "처리 이력")
            if role == "kitchen":
                assert "분 경과" not in page.locator("main").inner_text()
                contrast(page)
            else:
                tab(page, "예약")
            tab(page, "현재 주문")
            page.remove_listener("request", watch)
            assert page.evaluate("""async () => {
                const other = location.pathname === "/owner/" ? "/kitchen/" : "/owner/";
                for (const url of ["/", "/__kino_core", "/verification/", other, "./app.js?x"]) {
                    if (await fetch(url).then(() => true, () => false)) return false;
                }
                return true;
            }""")
        probe = context.new_page()
        assert probe.goto(origin + "/verification/").status == 404
        assert probe.evaluate("!navigator.serviceWorker.controller")
    finally:
        server.terminate()
        server.wait(timeout=5)
    context.set_offline(True)
    for role, page in pages.items():
        page.close()
        fresh = context.new_page()
        fresh.on("pageerror", lambda error: errors.append(str(error)))
        fresh.on("request", watch)
        fresh.goto(origin + "/" + role + "/")
        fresh.get_by_text("미완료 피자").wait_for()
        assert fresh.locator("h1 img").evaluate("image => image.naturalWidth > 0")
        pages[role] = fresh
    kitchen = pages["kitchen"]
    contrast(kitchen)
    ticket = kitchen.get_by_role("article", name="#43 주문")
    ticket.get_by_role("button", name="조리 시작").tap()
    ticket.get_by_role("button", name="조리 완료").wait_for()
    contrast(kitchen)
    owner = pages["owner"]
    owner.on("dialog", lambda dialog: dialog.accept())
    owner.get_by_role("button", name="#47").first.tap()
    owner.get_by_role("button", name="품절").tap()
    kitchen.get_by_role("article", name="#47 주문").wait_for(state="detached")
    tab(kitchen, "처리 이력")
    kitchen.locator('[data-status="cancelled"]').first.wait_for()
    assert "분 경과" not in kitchen.locator("main").inner_text()
    contrast(kitchen)
    assert not errors, errors
    print("roles, rotation, isolation, offline restart and synthetic action OK")
