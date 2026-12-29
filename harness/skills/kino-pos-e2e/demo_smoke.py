"""Synthetic demo only. Start a private Vite server and intercept every browser request."""

import re
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[3] / "apps/web"
ORIGIN = "http://127.0.0.1:5197/"
SERVER = """
import {createServer} from "vite";
import {writeFileSync} from "node:fs";
const app=await createServer({server:{
  host:"127.0.0.1",port:Number(process.argv[1]),strictPort:true,hmr:false,open:false
}});
await app.listen();
writeFileSync(process.argv[2],String(app.httpServer.address().port));
"""
MOCK = """
const api="http://127.0.0.1:8197/v1/stores/00000000-0000-0000-0000-000000000001/";
let server;
const other="00000000-0000-4000-8000-00000000d002";
const original=window.fetch.bind(window);
const checks=window.demoChecks={writes:0,posts:0,quotes:0,reads:[],denied:[],other:false};
window.fetch=async (url,init)=>{
  if(typeof url!=="string"||!url.startsWith(api))return original(url,init);
  const path=url.slice(api.length);
  if((init.method??"GET")!=="GET")checks.writes++;
  if(path==="orders"&&init.method==="POST")checks.posts++;
  const auth=new Headers(init.headers).get("Authorization");
  if(auth!=="Bearer synthetic-only"){
    checks.denied.push(401);
    return new Response(null,{status:401});
  }
  server??=import("/src/shared/api/mock/server.ts").then(m=>[m.createMockServer(),m.MOCK_STORE_ID]);
  const [mock,store]=await server;
  const detail=/^orders\\/[a-f0-9-]+$/.test(path);
  const foreign=detail&&checks.other;
  const response=await mock.fetch("/v1/stores/"+(foreign?other:store)+"/"+path,init);
  if(foreign)checks.denied.push(response.status);
  if(path==="orders/quote"&&response.ok)checks.quotes++;
  if(path==="orders"&&init.method==="POST"){
    const order=await response.clone().json();
    checks.id=order.id;
    checks.amount=order.total.amount;
  }
  if(detail&&response.ok){
    const order=await response.clone().json();
    checks.reads.push([order.id,order.total.amount]);
  }
  return response;
};
"""


@contextmanager
def private_web():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    if port in {5197, 8197}:
        raise RuntimeError("Unexpected reserved port")
    with TemporaryDirectory() as tmp:
        ready = Path(tmp) / "ready"
        process = subprocess.Popen(
            ["node", "--input-type=module", "-e", SERVER, str(port), str(ready)], cwd=WEB
        )
        try:
            deadline = time.monotonic() + 25
            while not ready.exists():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Private Vite did not start")
                time.sleep(0.1)
            if ready.read_text() != str(port):
                raise RuntimeError("Unexpected Vite port")
            yield f"http://127.0.0.1:{port}/"
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def exercise(page):
    def button(pattern, scope=page):
        return scope.get_by_role("button", name=re.compile(pattern))

    field = page.locator('input[name="demo-session"]')

    def login(value):
        field.fill(value)
        field.press("Enter")

    page.goto(ORIGIN)
    expect(button("^연습 모드$")).to_be_visible()
    expect(field).to_have_count(0)
    page.goto(ORIGIN + "?core")
    expect(page.get_by_role("heading", name="개발용 매장 연결")).to_be_visible()
    expect(field).to_have_count(0)
    page.goto(ORIGIN + "?demo")
    expect(field).to_have_value("")
    field.press("Enter")
    expect(field).to_be_visible()
    assert page.evaluate("window.demoChecks.denied.length") == 0
    login("no-session")
    expect(page.get_by_role("alert")).to_be_visible()
    expect(field).to_have_value("")
    login("synthetic-only")
    button("^새 주문$").click()
    button("R 레귤러").click()
    button(r"^반반피자\(R\)").first.click()
    sheet = page.get_by_role("dialog")
    for group, choice in [
        ("음료 변경", "^코카콜라500ml 변경"),
        ("R도우&엣지 선택", "^팬"),
        ("반반피자메뉴 선택", "^불고기"),
        ("반반피자메뉴 선택", "^콤비네이션"),
    ]:
        button(choice, sheet.get_by_role("region", name=group, exact=True)).click()
    button("20,900원 담기$", sheet).click()
    submit = button("주문 접수")
    expect(submit).to_be_enabled(timeout=10000)
    expect(page.get_by_role("complementary", name="현재 주문")).to_contain_text("20,900원")
    submit.click()
    expect(page.get_by_role("region", name="주문서 창")).to_have_count(0)
    saved = page.evaluate("window.demoChecks")
    assert saved["quotes"] > 0 and saved["amount"] == 20900 and saved["id"]
    row = page.locator("#ledger-row-" + saved["id"])
    expect(row).to_contain_text("20,900")
    button("오더 대기창 크게 보기").click()
    ticket = page.locator(".demo-queue__rows button[aria-pressed]")
    expect(ticket).to_have_count(1)
    ticket.click()
    receipt = page.get_by_role("article", name="포장 주문 상세")
    for name in ("반반피자", "콤비네이션", "불고기", "코카콜라500ml 변경"):
        expect(receipt).to_contain_text(name)
    assert page.evaluate("window.demoChecks.reads.at(-1)") == [saved["id"], 20900]
    button("연결 종료").click()
    expect(field).to_have_value("")
    expect(receipt).to_have_count(0)
    login("synthetic-only")
    expect(row).to_contain_text("20,900")
    previous = page.evaluate("window.demoChecks.reads.length")
    row.click()
    detail = page.locator('[aria-label="주문 상세"]')
    for name in ("20,900", "콤비네이션", "불고기", "코카콜라500ml 변경"):
        expect(detail).to_contain_text(name)
    assert page.evaluate("window.demoChecks.reads.at(-1)") == [saved["id"], 20900]
    button("주문 상세 닫기").click()
    before = page.evaluate("window.demoChecks.writes")
    button("^업무 시연$").click()
    lab = page.get_by_role("dialog", name="매장 업무 시연")
    button("포장 .*번 복사", lab).click()
    local = lab.get_by_role("article", name="시연 주문 상세")
    expect(local).to_contain_text("코카콜라500ml 변경")
    button("수량 늘리기", lab).click()
    button("47,800원 시연 접수", lab).click()
    expect(lab.get_by_label("변경 단가 (원)")).to_have_count(0)
    button("관리자로 전환", lab).click()
    lab.get_by_label("변경 단가 (원)").fill("25900")
    button("가격 적용", lab).click()
    button(r"^\+1개", local).click()
    expect(local).to_contain_text("73,700원")
    button("1개 부분 취소", local).first.click()
    expect(local).to_contain_text("49,800원")
    button("카드 수금 확인", local).click()
    expect(local).to_contain_text("카드 수금 기록 완료")
    button("주방·예약", lab).click()
    kitchen = lab.get_by_role("article", name="주방 주문")
    expect(kitchen.get_by_label("몇 분 전에 알릴까요?")).to_have_value("30")
    button("예약 저장", kitchen).click()
    expect(kitchen).to_contain_text("예약 임박")
    kitchen.get_by_label("몇 분 전에 알릴까요?").fill("5")
    button("예약 변경", kitchen).click()
    expect(kitchen).not_to_contain_text("예약 임박")
    button("예약 해제", kitchen).click()
    stock = lab.get_by_role("region", name="예상 재료 사용량")
    dough = stock.get_by_role("row").filter(has_text="도우").locator("td")
    expect(dough).to_have_text(["830", "0"])
    button("조리 시작", kitchen).click()
    expect(button("조리 완료", kitchen)).to_be_visible()
    expect(dough).to_have_text(["830", "0"])
    button("조리 완료", kitchen).click()
    expect(kitchen).to_contain_text("완료")
    expect(dough).to_have_text(["0", "830"])
    button("배달앱·마감", lab).click()
    apps = lab.get_by_role("region", name="모의 배달앱")
    for channel in ("땡겨요", "쿠팡이츠", "요기요", "배민"):
        button(channel + " 수신", apps).click()
    button("배민 재수신", apps).click()
    expect(apps).to_contain_text("시연 마감 · 6건")
    expect(apps).to_contain_text("166,300원")
    slip = lab.get_by_role("article", name="전표 미리보기")
    expect(slip).to_contain_text("배민 042")
    expect(slip).to_contain_text("선결제")
    button("주문·수금", lab).click()
    expect(button("카드 수금 확인", lab)).to_have_count(0)
    button("주방·예약", lab).click()
    button("조리 시작", kitchen).click()
    button("조리 완료", kitchen).click()
    button("배달앱·마감", lab).click()
    button("전송 실패 재현", slip).click()
    expect(slip).to_contain_text("모의 전송 · 실패")
    button("모의 재시도", slip).click()
    expect(slip).to_contain_text("모의 전송 · 전송됨")
    expect(apps).to_contain_text("166,300원")
    button("시연 종료", lab).click()
    expect(row).to_contain_text("20,900")
    assert page.evaluate("window.demoChecks.writes") == before
    page.evaluate("window.demoChecks.other=true")
    button("오더 대기창 크게 보기").click()
    ticket.click()
    expect(receipt.get_by_role("alert")).to_be_visible()
    expect(receipt).not_to_contain_text("불고기")
    checks = page.evaluate("window.demoChecks")
    # StrictMode may repeat detail reads. Order creation must happen exactly once.
    assert checks["posts"] == 1 and checks["denied"][0] == 401
    assert set(checks["denied"][1:]) == {404}
    assert len(checks["reads"]) > previous and all(
        item == [saved["id"], 20900] for item in checks["reads"]
    )


def smoke():
    with private_web() as origin, sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 1366, "height": 768}, service_workers="block"
            )
            page.set_default_timeout(12000)

            def route(request):
                url = request.request.url
                if not url.startswith(ORIGIN) or request.request.method != "GET":
                    return request.abort()
                request.fulfill(
                    response=request.fetch(url=origin + url[len(ORIGIN) :], max_redirects=0)
                )

            page.route_web_socket("**/*", lambda ws: None)
            page.route("**/*", route)
            page.add_init_script(MOCK)
            exercise(page)
        finally:
            browser.close()
    print("PASS  합성 포장 주문 1건 · 대기창과 재접속 장부 · 401/404")


if __name__ == "__main__":
    smoke()
