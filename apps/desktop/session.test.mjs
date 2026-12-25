import test from "node:test";
import assert from "node:assert/strict";
import shift from "../../fixtures/mvp/shift.json" with { type: "json" };
import { practice, authorize, fit, allowed } from "./session.mjs";
const {
  store_id: store,
  other_store_id: other,
  pos: {
    phone: { id },
  },
} = shift;
test("공유 조회, 편집 단일 소유, 취소와 충돌, 한 번만 발행", () => {
  const events = [];
  const s = practice(shift, (e) => events.push(e));
  const original = s.read(store);
  assert.equal(original.length, 7);
  assert.throws(() => s.read(other));
  assert.throws(() => s.acquire(other, id, 1));
  assert.throws(() => s.acquire(store, "bogus", 1));
  assert.equal(s.acquire(store, id, 1), 1);
  assert.equal(s.acquire(store, id, 2), 1);
  const update = { store, id, version: 0, note: "", rider: "", memo: "포장 변경" };
  assert.throws(() => s.save(2, update));
  assert.throws(() => s.save(1, { ...update, store: other }));
  assert.throws(() => s.save(1, { ...update, memo: [] }));
  s.release(1);
  assert.deepEqual(s.read(store), original);
  assert.equal(s.acquire(store, id, 2), 2);
  s.save(2, update);
  assert.throws(() => s.save(2, update));
  assert.equal(s.read(store)[0].memo, update.memo);
  s.acquire(store, id, 3);
  assert.throws(() => s.save(3, update));
  assert.equal(events.length, 1);
  s.acquire(store, null, 4);
  const fresh = {
    store,
    id: null,
    version: 0,
    note: "",
    rider: "",
    memo: "신규",
    template: s.catalog()[0].key,
  };
  s.save(4, fresh);
  assert.throws(() => s.save(4, fresh));
  assert.equal(s.read(store).length, 8);
  assert.equal(events.length, 2);
});
test("등록 창과 프레임·경로·권한을 모두 대조", () => {
  const frame = { url: "kino://practice/ledger" },
    sender = { mainFrame: frame };
  const win = { webContents: sender, role: "ledger" };
  const e = { sender, senderFrame: frame };
  authorize(win, e, "edit");
  for (const op of ["save", "unknown", "constructor"]) assert.throws(() => authorize(win, e, op));
  assert.throws(() => authorize(undefined, e, "edit"));
  assert.throws(() => authorize(win, { ...e, sender: {} }, "edit"));
  assert.throws(() => authorize(win, { ...e, senderFrame: { ...frame } }, "edit"));
  for (const url of [
    "https://localhost",
    "kino://practice/order",
    "kino://practice/ledger?dev",
    "file:///x",
  ]) {
    frame.url = url;
    assert.throws(() => authorize(win, e, "edit"));
  }
  assert.equal(allowed("http://127.0.0.1:9123/"), false);
});
test("보조 화면 제거·축소와 음수 좌표", () => {
  const a = { x: 0, y: 20, width: 800, height: 580 },
    b = { ...a, x: -800 };
  assert.deepEqual(fit(b, [a, b]), b);
  assert.deepEqual(fit({ ...b, height: 900 }, [a]), a);
});
test("선결제 합성 주문을 미수로 세지 않는다", () => {
  const rows = practice(shift, () => {}).read(store);
  assert.deepEqual(
    rows.slice(0, 3).map((r) => r.paid),
    [false, true, false],
  );
});
test("비서 이미지 두 개만 허용", () => {
  assert.equal(allowed("kino://practice/buddies/kino-pizza.png"), true);
  assert.equal(allowed("kino://practice/buddies/other.png"), false);
});
test("장부 원본 7건과 대기 3건, 완료·취소 잠금, 미확인 금액", () => {
  const copy = structuredClone(shift);
  delete copy.external.baemin.packet.total;
  const s = practice(copy, () => {});
  const rows = s.read(store);
  assert.deepEqual(
    rows.map((r) => r.no),
    [41, 42, 43, 44, 45, 46, 47],
  );
  assert.deepEqual(
    rows.map((r) => r.total),
    [35800, 26900, 28900, null, 19900, 23900, 26900],
  );
  assert.deepEqual(
    rows.filter((r) => r.active).map((r) => r.no),
    [41, 43, 47],
  );
  assert.deepEqual(
    rows.map((r) => r.channel),
    ["phone", "counter", "phone", "baemin", "coupang_eats", "yogiyo", "ddangyo"],
  );
  for (const r of rows.filter((r) => !r.active)) assert.throws(() => s.acquire(store, r.id, 5));
  assert.equal(rows[2].rider, shift.pos.courier.request.rider_request);
  copy.external.baemin.packet.store_id = other;
  assert.throws(() => practice(copy, () => {}));
});
test("신규에는 웹 견적만 허용하고 기존 할인 금액은 유지", () => {
  const s = practice(shift, () => {});
  const preset = s.catalog()[0];
  assert.equal(preset.total, 19900);
  s.acquire(store, null, 4);
  const body = { store, id: null, version: 0, memo: "", rider: "", note: "", template: preset.key };
  assert.throws(() => s.save(4, { ...body, total: 1 }));
  assert.throws(() => s.save(4, { ...body, template: "unknown" }));
  s.save(4, body);
  assert.equal(s.read(store).at(-1).total, 19900);
  assert.equal(s.read(store)[0].total, 35800);
});
test("창별로 필요한 데이터만 반환하고 누락 금액을 합계로 만들지 않는다", () => {
  const s = practice(shift, () => {});
  assert.deepEqual(
    s.view("queue").rows.map((r) => r.no),
    [41, 43, 47],
  );
  assert.equal(s.view("phone").rows.length, 0);
  assert.equal(s.view("order", id).rows.length, 1);
  assert.equal(s.view("assistant").rows.length, 0);
  assert.equal(s.view("assistant").summary.total.amount, 91600);
  assert.equal(s.view("assistant").summary.unpaid.total.amount, 64700);
  const missing = structuredClone(shift);
  delete missing.pos.phone.total_krw;
  assert.equal(practice(missing, () => {}).view("assistant").summary, null);
  assert.throws(() => s.view("unknown"));
});

import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import * as policy from "./session.mjs";
import path from "node:path";

// 패키지 초기화 경계만 실행한다. 앱 종료 이후 초기화가 계속되어도 실패한다.
function startup(args, now, lock = true) {
  const exits = [];
  const app = {
    isPackaged: true,
    exit: (code) => exits.push(code),
    getPath: () => "/fixture",
    setPath() {},
    requestSingleInstanceLock: () => lock,
  };
  const modules = {
    electron: { app, dialog: { showErrorBox() {} } },
    "./session.mjs": policy,
    "node:path": path,
    "node:fs": { mkdirSync() {} },
  };
  runInNewContext(
    "(function(){" + readFileSync(new URL("./main.cjs", import.meta.url), "utf8") + "})()",
    {
      require: (name) => modules[name],
      process: { argv: ["KinoPractice.exe", ...args] },
      Date: class extends Date {
        static now() {
          return Date.parse(now);
        }
      },
    },
  );
  return exits;
}
test("만료 경계와 불허 인수는 초기화 전에 비정상 종료", () => {
  assert.deepEqual(startup([], "2027-04-26T15:00:00Z"), [1]);
  assert.deepEqual(startup(["--unknown"], "2026-12-25"), [1]);
});
test("루프백 잠금 실패는 비정상 종료, 일반 중복 기동만 정상 종료", () => {
  assert.deepEqual(startup(["--kino-loopback=" + "a".repeat(32)], "2026-12-25", false), [2]);
  assert.deepEqual(startup([], "2026-12-25", false), [0]);
});
