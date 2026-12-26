// macOS development only. The main process owns the file and serializes changes
// synchronously under the app's single-instance lock. No browser profile is reused.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const day = 86400000;
const uuid = (v) =>
  typeof v === "string" && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(v);
const only = (v, keys) => v && Object.keys(v).every((k) => keys.includes(k));
const count = (n) => Number.isSafeInteger(n) && n > 0;

// Allow-list again at the native boundary. Never persist a request or session object.
function allowed({ body, key }) {
  return (
    (key === null || uuid(key)) &&
    only(body, ["items", "fulfillment_type", "payment_status"]) &&
    (body.fulfillment_type === undefined || body.fulfillment_type === "takeout") &&
    (body.payment_status === undefined || body.payment_status === "unpaid") &&
    Array.isArray(body.items) &&
    body.items.length > 0 &&
    body.items.every(
      (i) =>
        only(i, ["menu_item_id", "quantity", "options"]) &&
        uuid(i.menu_item_id) &&
        count(i.quantity) &&
        (i.options === undefined ||
          (Array.isArray(i.options) &&
            i.options.every(
              (o) =>
                only(o, ["option_id", "quantity"]) &&
                uuid(o.option_id) &&
                (o.quantity === undefined || count(o.quantity)),
            ))),
    )
  );
}

function createVault(directory, safeStorage, now = Date.now) {
  const file = path.join(directory, "takeout-v1");
  const temp = file + ".new";
  let timer;
  let corrupt = false;

  function read() {
    if (!safeStorage.isEncryptionAvailable()) throw Error("no secure storage");
    if (!fs.existsSync(file)) return { seen: 0, rows: [] };
    const encrypted = fs.readFileSync(file, "utf8");
    let accessingKeychain = false;
    try {
      const { wrapped, iv, tag, ciphertext } = JSON.parse(encrypted);
      const sealed = Buffer.from(wrapped, "base64");
      accessingKeychain = true;
      const key = Buffer.from(safeStorage.decryptString(sealed), "base64");
      if (key.length !== 32) throw Error("key unavailable");
      accessingKeychain = false;
      const aes = crypto.createDecipheriv("aes-256-gcm", key, Buffer.from(iv, "base64"));
      aes.setAuthTag(Buffer.from(tag, "base64"));
      const data = JSON.parse(
        Buffer.concat([aes.update(Buffer.from(ciphertext, "base64")), aes.final()]).toString(),
      );
      if (
        !Number.isSafeInteger(data.seen) ||
        !Array.isArray(data.rows) ||
        !data.rows.every(
          (row) => allowed(row) && uuid(row.id) && count(row.created) && count(row.revision),
        )
      )
        throw Error("invalid vault");
      return data;
    } catch {
      // A locked OS key store says nothing about the integrity of an outstanding order.
      if (accessingKeychain) throw Error("key unavailable");
      const quarantine = fs.existsSync(file + ".corrupt")
        ? file + "." + crypto.randomUUID() + ".corrupt"
        : file + ".corrupt";
      fs.renameSync(file, quarantine);
      corrupt = true;
      return { seen: 0, rows: [] };
    }
  }
  function save(rows, seen) {
    clearTimeout(timer);
    if (!rows.length) {
      fs.rmSync(file, { force: true });
      return;
    }
    const key = crypto.randomBytes(32);
    const iv = crypto.randomBytes(12);
    const aes = crypto.createCipheriv("aes-256-gcm", key, iv);
    const ciphertext = Buffer.concat([aes.update(JSON.stringify({ seen, rows })), aes.final()]);
    const envelope = JSON.stringify({
      wrapped: safeStorage.encryptString(key.toString("base64")).toString("base64"),
      iv: iv.toString("base64"),
      tag: aes.getAuthTag().toString("base64"),
      ciphertext: ciphertext.toString("base64"),
    });
    try {
      fs.writeFileSync(temp, envelope, { flag: "wx", mode: 0o600, flush: true });
      fs.renameSync(temp, file);
    } finally {
      fs.rmSync(temp, { force: true });
    }
    const expiry = Math.min(...rows.map((r) => r.created + day));
    timer = setTimeout(clean, Math.min(day, Math.max(0, expiry - now())));
    timer.unref();
  }
  function active() {
    const { seen, rows } = read();
    const time = now();
    const live = rows.filter((r) => {
      if (time >= r.created + day) return false;
      if (time < seen || time < r.created) {
        if (!r.key) return false;
        r.clockSkew = true;
      }
      return true;
    });
    if (live.length !== rows.length) save(live, time);
    return { live, time };
  }
  function clean() {
    try {
      const { live, time } = active();
      if (live.length) save(live, time);
    } catch {
      // No plaintext fallback. Retry on the next authenticated access.
    }
  }
  function apply({ client, store, actor }, command) {
    if (!uuid(store) || !uuid(actor)) throw Error("identity");
    const scope = crypto
      .createHash("sha256")
      .update(JSON.stringify([client, store, actor]))
      .digest("hex");
    const { live, time } = active();
    const { op, id, created, revision, body, key } = command;
    if (corrupt) {
      corrupt = false;
      return { corrupt: true };
    }
    if (op === "list") {
      if (live.length) save(live, time);
      return live.filter((row) => row.scope === scope).map(({ scope: _scope, ...row }) => row);
    }
    const prior = live.find((row) => row.id === id && row.scope === scope);
    if (
      !uuid(id) ||
      !count(revision) ||
      !count(created) ||
      ((created > time || prior?.clockSkew) && !(prior?.key && op === "remove")) ||
      created + day <= time ||
      (prior
        ? prior.revision + 1 !== revision || prior.created !== created
        : revision !== 1 || op !== "put")
    )
      throw Error("stale");
    if (op === "put") {
      if (
        !allowed(command) ||
        (key && (!prior || prior.key)) ||
        ((key || prior?.key) && JSON.stringify(prior.body) !== JSON.stringify(body))
      )
        throw Error("invalid");
      const next = { scope, id, created, revision, body, key };
      if (prior) Object.assign(prior, next);
      else live.push(next);
    } else if (op === "remove") live.splice(live.indexOf(prior), 1);
    else if (op !== "check") throw Error("operation");
    save(live, time);
    return true;
  }
  apply.close = () => clearTimeout(timer);
  fs.rmSync(temp, { force: true });
  clean();
  return apply;
}
module.exports = { createVault };
