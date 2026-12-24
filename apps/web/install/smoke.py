import subprocess
from contextlib import contextmanager
from pathlib import Path
from shutil import copytree
from time import monotonic, sleep

from contrast import minimum_contrast
from playwright.sync_api import sync_playwright
from trial import trial_build

origin = "http://127.0.0.1:47831"


def contrast(page):
    colors = page.locator(".ticket-state,.ticket-note,.ticket-number").evaluate_all(
        """nodes => nodes.map(n => {
            const colors = [getComputedStyle(n).color];
            for (; n; n = n.parentElement) colors.push(getComputedStyle(n).backgroundColor);
            return colors;
        })"""
    )
    ratio = minimum_contrast(colors)
    assert ratio >= 4.5, f"티켓 최소 대비 {ratio:.2f}:1"
    print("minimum contrast", round(ratio, 2))


def tab(page, name):
    button = page.locator("nav").get_by_role("button", name=name)
    button.tap()
    assert button.get_attribute("aria-pressed") == "true"


@contextmanager
def serve(directory):
    server = subprocess.Popen(
        ["node", "serve.mjs"], cwd=directory, stdout=subprocess.PIPE, text=True
    )
    try:
        assert server.stdout.readline().strip() == origin + "/owner/"
        yield
    finally:
        server.terminate()
        server.wait(timeout=5)


def update(page):
    return page.evaluate("""async () => {
        const reg = await navigator.serviceWorker.ready;
        return new Promise((resolve, reject) => {
            const timeout = setTimeout(() => reject(Error("워커 갱신 시간 초과")), 15000);
            reg.onupdatefound = () => {
                const next = reg.installing;
                next.onstatechange = () => {
                    if (["installed", "redundant"].includes(next.state)) {
                        clearTimeout(timeout);
                        resolve(next.state);
                    }
                };
            };
            reg.update().catch(reject);
        });
    }""")


def check_replacement(owner, kitchen):
    old = set(kitchen.evaluate("caches.keys()"))
    previous = next(key for key in old if "/owner/" in key)
    other = next(key for key in old if "/kitchen/" in key)
    with trial_build() as (directory, dist):
        with (directory / "safe.css").open("a") as css:
            css.write("\nbody { --trial-version: updated; }")
        subprocess.run(["node", "build.mjs"], cwd=directory, check=True)
        # Keep kitchen bytes unchanged even if Chrome checks both registrations.
        current = Path(__file__).resolve().parents[3] / ".tools/companion/dist"
        copytree(current / "kitchen", dist / "kitchen", dirs_exist_ok=True)
        icon = dist / "owner/favicon.svg"
        original = icon.read_bytes()
        icon.write_bytes(original + b"<!-- changed after build -->")
        with serve(directory):
            assert update(owner) == "redundant"
            assert set(kitchen.evaluate("caches.keys()")) == old
            owner.reload()
            owner.get_by_text("미완료 피자").wait_for()
            assert owner.locator("h1 img").evaluate("n => n.naturalWidth > 0")
        icon.write_bytes(original)
        with serve(directory):
            assert update(owner) == "installed"
            owner.close()
            deadline = monotonic() + 15
            while previous in (keys := set(kitchen.evaluate("caches.keys()"))):
                assert monotonic() < deadline, "이전 점주 캐시가 남아 있습니다."
                sleep(0.1)
            assert other in keys and len(keys) == 2, (old, keys)
            assert any("/owner/" in key for key in keys)
            fresh = kitchen.context.new_page()
            fresh.goto(origin + "/owner/")
            fresh.get_by_text("미완료 피자").wait_for()
            assert (
                fresh.evaluate(
                    "getComputedStyle(document.body).getPropertyValue('--trial-version').trim()"
                )
                == "updated"
            )
            print("integrity refusal, cache replacement and kitchen isolation OK")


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

    with serve(Path(__file__).parent):
        conflict = subprocess.run(
            ["node", "serve.mjs"],
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert conflict.returncode and "47831 포트가 사용 중" in conflict.stderr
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
    context.set_offline(False)
    check_replacement(owner, kitchen)
