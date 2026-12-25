const assert = require("node:assert/strict");
const fs = require("node:fs");
const { createServer } = require("node:http");
const delay = (ms) => new Promise((done) => setTimeout(done, ms));
async function until(fn) {
  for (let n = 0; n < 100; n++) {
    if (await fn()) return;
    await delay(50);
  }
  throw Error("timeout " + fn);
}
module.exports = async ({ open, windows, testLoopback, stats }) => {
  const run = (w, code) => w.webContents.executeJavaScript(code);
  const click = (w, selector) => run(w, `document.querySelector('${selector}').click()`);
  const practice = require("electron").session.fromPartition("practice");
  assert.equal(practice.isSpellCheckerEnabled(), false, "창 생성 전 맞춤법 검사 비활성화");
  const ledger = open("ledger"),
    queue = open("queue"),
    phone = open("phone"),
    assistant = open("assistant");
  for (const w of windows.values())
    w.webContents.on("console-message", (d) => {
      if (d.level === "error") console.error(w.role, d.message);
    });
  const row = '[data-no="41"]';
  for (const w of windows.values()) {
    await w.loaded;
    await until(() => run(w, "!!document.querySelector('nav')"));
    assert.equal(await run(w, "typeof require + typeof process"), "undefinedundefined");
  }
  await until(() => run(ledger, `!!document.querySelector('${row}')`));
  assert.equal(stats.blocked, 0);
  assert.throws(() => open("order", "invalid"));
  assert.equal(windows.size, 4);
  assert.equal(require("electron").BrowserWindow.getAllWindows().length, 4);
  const { screen } = require("electron");
  const calls = [];
  const original = ledger.setBounds;
  ledger.setBounds = (box) => calls.push(box);
  for (const [state, event] of [
    ["isMinimized", "restore"],
    ["isMaximized", "unmaximize"],
  ]) {
    const saved = ledger[state];
    ledger[state] = () => true;
    screen.emit("display-metrics-changed");
    assert.equal(calls.length, 0);
    ledger[state] = saved;
    ledger.emit(event);
    await delay(60);
    assert.equal(calls.length, 1);
    calls.length = 0;
  }
  screen.emit("display-removed");
  assert.equal(calls.length, 1);
  ledger.setBounds = original;
  const numbers = (w) =>
    run(w, "Array.from(document.querySelectorAll('[data-no]'),b=>Number(b.dataset.no))");
  assert.deepEqual(await numbers(ledger), [41, 42, 43, 44, 45, 46, 47]);
  assert.deepEqual(await numbers(queue), [41, 43, 47]);
  assert.equal(await run(ledger, "document.querySelectorAll('[data-no]:disabled').length"), 4);
  await assert.rejects(run(ledger, "desk.read().then(d=>desk.edit(d.rows[1].id))"));
  await click(phone, ".phone-list header button");
  await until(() => run(phone, "document.body.innerText.includes('미등록')"));
  await click(assistant, ".dock-quick button");
  await until(() => run(assistant, "document.body.innerText.includes('미수 2건')"));
  await assert.rejects(run(ledger, "desk.save({})"));
  await assert.rejects(run(queue, "desk.edit('invalid')"));
  await Promise.all([click(ledger, row), click(queue, row)]);
  const editors = () => [...windows.values()].filter((w) => w.role === "order");
  await until(() => editors().length === 1);
  const editor = editors()[0];
  await editor.loaded;
  await until(() => run(editor, "!!document.querySelector('textarea')"));
  assert.equal(windows.size, 5);
  for (const win of windows.values()) {
    assert.equal(win.webContents.session, practice);
    assert.equal(win.webContents.session.isSpellCheckerEnabled(), false);
  }
  const capture = async (w, name) => {
    await delay(200);
    const img = await w.webContents.capturePage(undefined, { stayHidden: true });
    fs.writeFileSync(__dirname + "/dist/" + name + ".png", img.toPNG());
  };
  for (const w of windows.values()) {
    w.setSize(w === ledger ? 920 : w === queue ? 640 : w === phone ? 720 : 540, 760);
    await capture(w, w.role);
  }
  for (const w of [ledger, queue, editor]) {
    const old = w.getBounds();
    w.setSize(420, 720);
    await capture(w, w.role + "-narrow");
    assert.equal(
      await run(
        w,
        "document.querySelector('.desk').scrollWidth<=document.querySelector('.desk').clientWidth",
      ),
      true,
    );
    w.setBounds(old);
  }
  const bounds = editor.getBounds();
  await run(
    editor,
    `const t=document.querySelector('textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'한글 포장 변경');t.dispatchEvent(new Event('input',{bubbles:true}))`,
  );
  await click(editor, "[data-save]");
  await until(() => editors().length === 0);
  for (const w of [ledger, queue])
    await until(() =>
      run(w, `document.querySelector('${row}').innerText.includes('한글 포장 변경')`),
    );
  assert.equal(stats.published, 1);
  await click(queue, row);
  await until(() => editors().length === 1);
  const second = editors()[0];
  await second.loaded;
  assert.deepEqual(second.getBounds(), bounds);
  await until(() => run(second, "document.querySelector('textarea')?.value==='한글 포장 변경'"));
  await run(second, "void desk.cancel()");
  await until(() => editors().length === 0);
  assert.equal(stats.published, 1);
  await click(ledger, "[data-role=order]");
  await until(() => editors().length === 1);
  const fresh = editors()[0];
  await fresh.loaded;
  await until(() => run(fresh, "!!document.querySelector('select')"));
  await click(fresh, ".stepper button:last-child");
  await until(() => run(fresh, "document.body.innerText.includes('39,800원')"));
  await capture(fresh, "new");
  await click(fresh, "[data-save]");
  await until(async () => (await numbers(queue)).includes(48));
  assert.equal(stats.published, 2);
  assert.equal(
    await run(ledger, "(async()=> (await desk.read()).rows[0].memo)()"),
    "한글 포장 변경",
  );
  const crash = open("order", (await run(ledger, "desk.read()")).rows[0].id);
  await crash.loaded;
  crash.webContents.forcefullyCrashRenderer();
  await until(() => editors().length === 0);
  await click(queue, row);
  await until(() => editors().length === 1);
  await editors()[0].loaded;
  await run(editors()[0], "void desk.cancel()");
  await until(() => editors().length === 0);
  assert.equal(stats.published, 2);
  let received = 0;
  const server = createServer((_, res) => {
    received++;
    res.end("ok");
  });
  await new Promise((done) => server.listen(0, "127.0.0.1", done));
  try {
    const url = "http://127.0.0.1:" + server.address().port + "/";
    await fetch(url);
    assert.equal(received, 1);
    const proof = await testLoopback(ledger, url);
    assert.equal(proof.sessionRejected, true);
    assert.equal(proof.sessionBlocked, 1);
    assert.equal(proof.rendererRejected, true);
    assert.equal(proof.connectSrcViolation, true);
    assert.equal(proof.rendererBlocked, 0);
    assert.equal(await run(ledger, `window.open('${url}')===null`), true);
    await run(ledger, `location.href='${url}';true`);
    await delay(350);
    assert.equal(ledger.webContents.getURL(), "kino://practice/ledger");

    assert.equal(received, 1);
    console.log(
      JSON.stringify({
        electron: process.versions.electron,
        windows: 5,
        received,
        ...stats,
        proof,
      }),
    );
  } finally {
    server.close();
  }
};
