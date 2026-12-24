const {
  app,
  BrowserWindow,
  dialog,
  ipcMain,
  protocol,
  screen,
  session,
  Menu,
} = require("electron");
const fs = require("node:fs"),
  path = require("node:path");
const { origin, roles, allowed, authorize, practice, fit, check } = require("./session.mjs");
const args = process.argv.slice(1);
const probe = args.find((arg) => /^--kino-loopback=[0-9a-f]{32}$/.test(arg));
const runId = probe?.split("=")[1];
if (app.isPackaged) {
  const expired = new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10) >= "2027-04-27";
  if (expired || (args.length > 0 && (args.length !== 1 || !probe))) {
    console.error(expired ? "연습 시험 기간 만료" : "허용되지 않은 기동 인수");
    return app.exit(1);
  }
}
const smoke = !app.isPackaged && process.argv.includes("--kino-smoke");
const profile = smoke
  ? fs.mkdtempSync(path.join(__dirname, "dist/smoke-"))
  : path.join(app.getPath("appData"), "Kino-Practice");
fs.mkdirSync(profile, { recursive: true });
app.setPath("userData", profile);
app.setPath("sessionData", profile);
if (!smoke && !app.requestSingleInstanceLock()) return app.exit(probe ? 2 : 0);
app.on("second-instance", () => {
  if (app.isReady() && ses) open("ledger");
});

app.commandLine.appendSwitch("disable-background-networking");
app.commandLine.appendSwitch("disable-component-update");
app.commandLine.appendSwitch("disable-sync");
protocol.registerSchemesAsPrivileged([
  { scheme: "kino", privileges: { standard: true, secure: true } },
]);
const windows = new Map();
const shift = require("./dist/shift.json");
const store = shift.store_id;
const stats = { published: 0, blocked: 0 };
const mock = practice(shift, (change) => {
  stats.published++;
  for (const win of windows.values())
    if (
      ["ledger", "queue"].includes(win.role) &&
      !win.isDestroyed() &&
      !win.webContents.isDestroyed()
    )
      win.webContents.send("changed", change);
});
const file = path.join(profile, "bounds.json");
let boxes = {};
try {
  const data = JSON.parse(fs.readFileSync(file, "utf8"));
  for (const role of roles)
    if (["width", "height", "x", "y"].every((k) => Number.isSafeInteger(data[role]?.[k])))
      boxes[role] = data[role];
} catch {
  /* 첫 기동 또는 손상된 좌표 */
}
function areas() {
  return [screen.getPrimaryDisplay(), ...screen.getAllDisplays()].map((d) => d.workArea);
}
function correctBounds(win) {
  if (win.isDestroyed() || win.isMinimized() || win.isMaximized() || win.isFullScreen()) return;
  win.setBounds(fit(win.getNormalBounds(), areas()));
  remember(win);
}
function remember(win) {
  if (win.isDestroyed() || win.isMinimized() || win.isMaximized()) return;
  boxes[win.role] = win.getBounds();
  try {
    fs.writeFileSync(file, JSON.stringify(boxes));
  } catch {
    console.error("창 위치 저장 실패");
  }
}
let ses;
async function testLoopback(ledger, url) {
  check(/^http:\/\/127\.0\.0\.1:\d+\/$/.test(url));
  const before = stats.blocked;
  const sessionRejected = await ses.fetch(url).then(
    () => false,
    () => true,
  );
  const afterSession = stats.blocked;
  const renderer = await ledger.webContents.executeJavaScript(`(async()=>{
    const url=${JSON.stringify(url)}
    const violation=new Promise(resolve=>{
      const timer=setTimeout(()=>resolve(false),2500)
      document.addEventListener('securitypolicyviolation',event=>{
        clearTimeout(timer)
        resolve(event.effectiveDirective==='connect-src' && event.blockedURI===url && event.disposition==='enforce')
      },{once:true})
    })
    const rendererRejected=await fetch(url).then(()=>false,()=>true)
    return {rendererRejected,connectSrcViolation:await violation}
  })()`);
  return {
    time: new Date().toISOString(),
    sessionRejected,
    sessionBlocked: afterSession - before,
    ...renderer,
    rendererBlocked: stats.blocked - afterSession,
  };
}
function open(role, target = null) {
  check(roles.includes(role));
  const old = [...windows.values()].find((w) => w.role === role && w.target === target);
  if (old) {
    if (!smoke) {
      old.show();
      old.focus();
    }
    return old;
  }
  const i = roles.indexOf(role);
  const bounds = fit(
    boxes[role] ?? {
      x: 40 + i * 52,
      y: 52 + i * 40,
      width: [900, 660, 550, 720, 520][i],
      height: 590,
    },
    areas(),
  );
  const win = new BrowserWindow({
    ...bounds,
    show: false,
    minWidth: Math.min(400, bounds.width),
    minHeight: Math.min(340, bounds.height),
    backgroundColor: "#ffffff",
    webPreferences: {
      session: ses,
      spellcheck: false,
      preload: path.join(__dirname, "preload.cjs"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: true,
      devTools: false,
      webviewTag: false,
      disableDialogs: true,
    },
  });
  win.role = role;
  win.target = target;
  const wc = win.webContents,
    id = wc.id;
  try {
    if (role === "order") check(mock.acquire(store, target, id) === id);
  } catch (error) {
    mock.release(id);
    win.destroy();
    throw error;
  }
  windows.set(id, win);
  wc.setWindowOpenHandler(() => ({ action: "deny" }));
  for (const name of [
    "will-navigate",
    "will-frame-navigate",
    "will-redirect",
    "will-attach-webview",
  ])
    wc.on(name, (e) => e.preventDefault());
  wc.on("before-input-event", (event, key) => {
    if (key.key === "F5" || ((key.control || key.meta) && key.key.toLowerCase() === "r"))
      event.preventDefault();
  });
  win.on("close", (e) => {
    if (
      win.dirty &&
      dialog.showMessageBoxSync(win, {
        message: "저장하지 않은 연습 주문을 버릴까요?",
        buttons: ["계속 작성", "버리기"],
        cancelId: 0,
      }) !== 1
    )
      e.preventDefault();
    remember(win);
  });
  for (const name of ["restore", "unmaximize", "leave-full-screen"])
    win.on(name, () => setImmediate(() => correctBounds(win)));
  for (const name of ["moved", "resized"]) win.on(name, () => remember(win));
  win.on("closed", () => {
    windows.delete(id);
    mock.release(id);
  });
  wc.on("render-process-gone", () => {
    win.destroy();
    if (!smoke)
      dialog.showErrorBox(
        "연습 창 종료",
        "저장하지 않은 내용은 유실될 수 있습니다. 장부를 다시 확인하세요.",
      );
  });
  win.once("ready-to-show", () => {
    if (!smoke && !win.isDestroyed()) win.show();
  });
  win.loaded = win.loadURL(origin + role);
  win.loaded.catch(() => {
    if (!win.isDestroyed()) win.destroy();
  });
  return win;
}
for (const op of ["read", "open", "edit", "save", "dirty", "cancel"]) {
  ipcMain.handle("practice:" + op, (e, data, ...extra) => {
    const win = windows.get(e.sender.id);
    authorize(win, e, op);
    check(!extra.length);
    if (op === "open") {
      open(data);
      return;
    }
    if (op === "edit") {
      check(typeof data === "string" && mock.read(store).some((r) => r.id === data && r.active));
      open("order", data);
      return;
    }
    if (op === "save") {
      check(data?.id === win.target);
      const id = mock.save(e.sender.id, data);
      win.dirty = false;
      setImmediate(() => {
        if (!win.isDestroyed()) win.close();
      });
      return id;
    }
    check(data === undefined);
    if (op === "read") return mock.view(win.role, win.target);
    if (op === "dirty") win.dirty = true;
    if (op === "cancel") {
      win.dirty = false;
      win.close();
    }
  });
}
app
  .whenReady()
  .then(async () => {
    check(process.versions.electron === "45.8.2");
    Menu.setApplicationMenu(null);
    ses = session.fromPartition("practice", { cache: false });
    ses.setSpellCheckerEnabled(false);
    ses.setPermissionRequestHandler((_wc, _p, reply) => reply(false));
    ses.setPermissionCheckHandler(() => false);
    ses.on("will-download", (e) => e.preventDefault());
    ses.webRequest.onBeforeRequest((d, reply) => {
      const cancel = !allowed(d.url);
      if (cancel) {
        stats.blocked++;
        console.warn("연습 세션 연결 거부", d.resourceType);
      }
      reply({ cancel });
    });
    ses.protocol.handle("kino", async (req) => {
      if (!allowed(req.url) || req.method !== "GET") return new Response(null, { status: 403 });
      const asset = req.url.slice(origin.length).replace("buddies/", "assets/");
      const name = roles.includes(asset) ? "index.html" : asset;
      const type = {
        ".html": "text/html; charset=utf-8",
        ".js": "text/javascript",
        ".css": "text/css",
        ".woff2": "font/woff2",
        ".svg": "image/svg+xml",
        ".png": "image/png",
      }[path.extname(name)];
      try {
        return new Response(await fs.promises.readFile(path.join(__dirname, "dist/ui", name)), {
          headers: {
            "Content-Type": type,
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy":
              "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'",
          },
        });
      } catch {
        return new Response(null, { status: 404 });
      }
    });
    for (const event of ["display-removed", "display-metrics-changed", "display-added"])
      screen.on(event, () => {
        for (const win of windows.values()) correctBounds(win);
      });
    if (probe) {
      const ledger = open("ledger");
      await ledger.loaded;
      const url = "http://127.0.0.1:48731/";
      const result = await testLoopback(ledger, url);
      fs.writeFileSync(
        path.join(profile, `loopback-${runId}.json`),
        JSON.stringify({ runId, ...result }),
        { flag: "wx" },
      );
      check(
        result.sessionRejected &&
          result.sessionBlocked === 1 &&
          result.rendererRejected &&
          result.connectSrcViolation &&
          result.rendererBlocked === 0,
      );
      app.exit(0);
    } else if (smoke) {
      await require("./smoke.cjs")({ open, windows, testLoopback, stats });
      app.exit(0);
    } else for (const role of roles) if (role !== "order") open(role);
  })
  .catch((err) => {
    console.error(err);
    app.exit(1);
  });
app.on("window-all-closed", () => (probe ? app.exit(1) : app.quit()));
