import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

root = Path(sys.argv[1])
root.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    context = browser.new_context(has_touch=True, is_mobile=True, locale="ko-KR")
    owner, kitchen = context.new_page(), context.new_page()
    url = "http://127.0.0.1:5167/companion.html?practice="
    owner.clock.install()
    errors = []
    for page, name in [(owner, "owner"), (kitchen, "kitchen")]:
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: (
                errors.append(r.url)
                if "127.0.0.1:5167" not in r.url or "__kino_core" in r.url
                else None
            ),
        )
        page.goto(url + name)
        page.get_by_text("미완료 피자").wait_for(timeout=4500)

    def shot(page, w, h, name):
        page.set_viewport_size(dict(width=w, height=h))
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(200)
        page.screenshot(path=root / (name + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name

    def tap(page, text):
        page.get_by_role("button", name=text).first.tap(timeout=3000)

    shot(owner, 390, 844, "owner")
    shot(owner, 844, 390, "landscape")
    shot(kitchen, 768, 1024, "portrait")
    shot(kitchen, 1024, 768, "kitchen")
    shot(kitchen, 1920, 1080, "wide")
    shot(kitchen, 1280, 800, "pos")

    owner.set_viewport_size(dict(width=390, height=844))
    kitchen.set_viewport_size(dict(width=1024, height=768))
    kitchen.on("dialog", lambda d: d.accept())
    owner.on("dialog", lambda d: d.accept())

    def card(n):
        return kitchen.get_by_role("article", name="#" + str(n) + " 주문")

    assert not kitchen.get_by_text("주문 취소", exact=False).count()
    tap(owner, "#43")
    shot(owner, 390, 844, "owner")
    # Queue both real taps behind one lock so the kitchen always commits first.
    kitchen.evaluate("""() => new Promise(held => {
        navigator.locks.request("kino.companions.practice.v1", () =>
            new Promise(resolve => {window.releasePractice = resolve; held()}))
    })""")
    tap(card(43), "조리 시작")
    card(43).locator("button:disabled").wait_for(timeout=3000)
    tap(owner, "품절")
    owner.wait_for_function("document.querySelector('article button')?.disabled", timeout=3000)
    kitchen.evaluate("window.releasePractice()")

    owner.get_by_role("alert").wait_for(timeout=3000)
    owner.get_by_text("조리를 시작해", exact=False).wait_for(timeout=3000)
    assert not owner.get_by_role("button", name="품절").count()
    tap(owner, "재동기화")
    owner.get_by_role("article").get_by_text("조리 중", exact=False).first.wait_for(timeout=3500)
    shot(owner, 390, 844, "detail")
    tap(card(43), "조리 완료")
    tap(owner, "#47")
    tap(owner, "중복 접수")
    card(47).wait_for(state="detached", timeout=3000)
    tap(kitchen, "처리 이력 6")
    card(47).get_by_text("취소 사유 · 중복 접수", exact=False).wait_for(timeout=3000)
    shot(kitchen, 1024, 768, "cancelled")
    owner.reload()
    tap(owner, "처리 이력 6")
    tap(owner, "#43")
    assert "처리 종료" in owner.locator("body").inner_text()
    tap(owner, "예약 알림")
    tap(owner, "읽음 처리")
    tap(owner, "10분 뒤로 변경")
    tap(owner, "예약 취소")
    shot(owner, 390, 844, "booking")
    owner.reload()
    tap(owner, "예약 1")
    assert "예약 취소됨" in owner.locator("body").inner_text()
    tap(kitchen, "연습 초기화")
    tap(owner, "예약 알림")
    tap(owner, "읽음 처리")

    owner.clock.fast_forward(61000)
    owner.get_by_text("예약 알림 1건 · #43 확인하기").wait_for(timeout=3000)
    kitchen.evaluate("""() => new Promise((resolve,reject)=>{
        const open=indexedDB.open("kino.companions.practice.v1")
        open.onsuccess=()=>{
            const tx=open.result.transaction("practice","readwrite")
            tx.objectStore("practice").put("{","state")
            tx.oncomplete=()=>{open.result.close();resolve()}
            tx.onabort=reject
        }
    })""")
    tap(owner, "재동기화")
    owner.get_by_role("alert").wait_for(timeout=3000)
    shot(owner, 390, 844, "recovery")
    tap(owner, "연습 초기화")
    tap(kitchen, "재동기화")
    card(43).wait_for(timeout=3000)
    kitchen.evaluate("() => { IDBObjectStore.prototype.put=()=>{throw Error('quota')} }")
    tap(card(43), "조리 시작")
    kitchen.get_by_role("alert").wait_for(timeout=3000)
    assert "조리 대기" in card(43).inner_text()
    kitchen.reload()
    tap(card(43), "조리 시작")
    card(43).get_by_role("button", name="조리 완료").wait_for(timeout=3000)
    kitchen.goto(url + "owner&core=1")
    assert not kitchen.locator("main").count()
    assert not errors, errors
    print("touch sync persistence alert reset recovery guard OK")
