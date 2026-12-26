const { app, BrowserWindow, protocol, session, safeStorage } = require("electron");
const fs = require("node:fs"),
  path = require("node:path");
const client = process.env.KINO_POS_CLIENT;
const store = process.env.KINO_POS_STORE;
const socketPath = process.env.KINO_POS_SOCKET;
if (
  !client ||
  !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(store) ||
  !fs.statSync(socketPath).isSocket()
)
  throw Error("KINO POS connection missing");
const origin = "kinoaws://pos";
// Lock on a stable, private directory before selecting the disposable browser profile.
if (process.platform !== "darwin") throw Error("macOS development only");
const directory = path.join(app.getPath("appData"), "KINO AWS POS Drafts");
fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
const info = fs.lstatSync(directory);
if (!info.isDirectory() || info.uid !== process.getuid() || info.mode & 0o077)
  throw Error("Private draft directory required");
app.setPath("userData", directory);
if (!app.requestSingleInstanceLock()) {
  app.quit();
  return;
}
app.setPath("userData", path.dirname(socketPath));
app.setPath("sessionData", path.dirname(socketPath));
app.commandLine.appendSwitch("disable-background-networking");
app.commandLine.appendSwitch("disable-sync");
protocol.registerSchemesAsPrivileged([
  {
    scheme: "kinoaws",
    privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true },
  },
]);
const { createSession } = require("./session.cjs");
const { createVault } = require("./drafts.cjs");
app.whenReady().then(() => {
  const drafts = createVault(directory, safeStorage);
  const { handle, clear } = createSession({ client, store, socketPath, drafts });
  const ses = session.fromPartition("kinoaws", { cache: false });
  ses.protocol.handle("kinoaws", handle);
  ses.setPermissionRequestHandler((_w, _p, cb) => cb(false));
  ses.setPermissionCheckHandler(() => false);
  ses.on("will-download", (e) => e.preventDefault());
  ses.webRequest.onBeforeRequest((d, cb) =>
    cb({ cancel: !d.url.startsWith(origin + "/") && !d.url.startsWith("data:") }),
  );
  const win = new BrowserWindow({
    title: "KINO AWS POS",
    width: 1400,
    height: 900,
    minWidth: 1160,
    minHeight: 740,
    webPreferences: {
      session: ses,
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      spellcheck: false,
      webSecurity: true,
      devTools: false,
    },
  });
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (e) => e.preventDefault());
  win.webContents.on("did-start-navigation", (_e, _u, sameDoc, main) => {
    if (main && !sameDoc) clear();
  });
  win.on("closed", () => {
    clear();
    app.quit();
  });
  win.loadURL(origin + "/");
});
