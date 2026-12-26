import type { OrderCreateRequest } from "../shared/api/types";

export const lifetime = 24 * 60 * 60 * 1000;
const encoder = new TextEncoder();
export const uuid = (v: unknown): v is string =>
  typeof v === "string" && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(v);
type Stamp = { id: string; scope: string; created: number; revision: number };
type Contents = { body: OrderCreateRequest; key: string | null };
export type SavedDraft = Stamp & Contents & { clockSkew?: boolean };
export type DraftRow = Stamp & {
  seen?: number;
  clockSkew?: boolean;
  key: CryptoKey;
  iv: Uint8Array<ArrayBuffer>;
  cipher: ArrayBuffer;
};
export type Transaction = <T>(change: (rows: Map<string, DraftRow>) => T) => Promise<T>;

// Crypto runs outside the transaction. Check the previous revision and commit in one
// readwrite transaction shared by all windows. Resolve only after the commit.
let cleanupTimer: number | undefined;
const indexed: Transaction = <T>(change: (rows: Map<string, DraftRow>) => T) =>
  new Promise<T>((resolve, reject) => {
    const open = indexedDB.open("kino-takeout", 1);
    let blocked = false;
    open.onupgradeneeded = () => open.result.createObjectStore("sheets", { keyPath: "id" });
    open.onblocked = () => {
      blocked = true;
      reject(Error("blocked"));
    };
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      try {
        if (blocked) return;
        const tx = db.transaction("sheets", "readwrite", { durability: "strict" });
        const store = tx.objectStore("sheets");
        const read = store.getAll();
        let value: T;
        tx.onabort = () => reject(Error("storage"));
        let nextExpiry = Infinity;
        tx.oncomplete = () => {
          // Closing a sheet must not cancel deletion while this page remains alive.
          clearTimeout(cleanupTimer);
          if (Number.isFinite(nextExpiry)) {
            cleanupTimer = window.setTimeout(
              () => {
                void indexed((rows) => {
                  for (const [id, row] of rows)
                    if (row.created + lifetime <= Date.now()) rows.delete(id);
                }).catch(() => {
                  /* Retry on next access. */
                });
              },
              Math.min(lifetime, Math.max(0, nextExpiry - Date.now())),
            );
          }
          resolve(value);
        };
        read.onsuccess = () => {
          try {
            const before = new Map((read.result as DraftRow[]).map((row) => [row.id, row]));
            const rows = new Map(before);
            value = change(rows);
            for (const id of before.keys()) if (!rows.has(id)) store.delete(id);
            for (const [id, row] of rows) {
              nextExpiry = Math.min(nextExpiry, row.created + lifetime);
              if (row !== before.get(id)) store.put(row);
            }
          } catch {
            tx.abort();
          }
        };
      } catch (error) {
        reject(error);
      } finally {
        db.close();
      }
    };
  });

function only(value: object, ...keys: string[]) {
  return Object.keys(value).every((k) => keys.includes(k));
}
const quantity = (n: number) => Number.isSafeInteger(n) && n > 0;
function validate({ body, key }: Contents) {
  if (
    (key !== null && !uuid(key)) ||
    !only(body, "items", "fulfillment_type", "payment_status") ||
    (body.fulfillment_type !== undefined && body.fulfillment_type !== "takeout") ||
    (body.payment_status !== undefined && body.payment_status !== "unpaid") ||
    !Array.isArray(body.items) ||
    !body.items.length ||
    !body.items.every(
      (i) =>
        only(i, "menu_item_id", "quantity", "options") &&
        uuid(i.menu_item_id) &&
        quantity(i.quantity) &&
        (i.options === undefined ||
          (Array.isArray(i.options) &&
            i.options.every(
              (o) =>
                only(o, "option_id", "quantity") &&
                uuid(o.option_id) &&
                (o.quantity === undefined || quantity(o.quantity)),
            ))),
    )
  )
    throw Error("unsupported draft");
}
function aad({ scope, id, created, revision }: Stamp) {
  return encoder.encode(JSON.stringify(["takeout-v1", scope, id, created, revision]));
}
async function seal(stamp: Stamp, data: Contents): Promise<DraftRow> {
  validate(data);
  const bytes = encoder.encode(JSON.stringify(data));
  const key = await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, [
    "encrypt",
    "decrypt",
  ]);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const cipher = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: aad(stamp) },
    key,
    bytes,
  );
  return { ...stamp, iv, key, cipher };
}
async function unseal(row: DraftRow): Promise<SavedDraft> {
  const { id, scope, created, revision, key, iv, cipher } = row;
  const bytes = await crypto.subtle.decrypt(
    { name: "AES-GCM", iv, additionalData: aad(row) },
    key,
    cipher,
  );
  const data: Contents = JSON.parse(new TextDecoder().decode(bytes));
  validate(data);
  return { id, scope, created, revision, body: data.body, key: data.key };
}

export function createDraftBook(
  store: string,
  actor: string,
  transaction: Transaction = indexed,
  now = Date.now,
  desktop = globalThis.location?.protocol === "kinoaws:",
) {
  async function native(command: object) {
    const response = await fetch("/drafts", {
      method: "POST",
      credentials: "omit",
      cache: "no-store",
      redirect: "error",
      body: JSON.stringify({ store, actor, ...command }),
    });
    if (!response.ok) throw Error("draft storage");
    const result = await response.json();
    if (result?.corrupt === true) corrupt = true;
    return result;
  }
  const unexpired = (r: Stamp) => Number.isSafeInteger(r.created) && now() < r.created + lifetime;
  let corrupt = false;
  async function scopeId() {
    if (!uuid(store) || !uuid(actor)) throw Error("identity");
    const hash = await crypto.subtle.digest(
      "SHA-256",
      encoder.encode(JSON.stringify([store, actor])),
    );
    return btoa(String.fromCharCode(...new Uint8Array(hash)));
  }
  function prune(rows: Map<string, DraftRow>) {
    const time = now();
    for (const [id, row] of rows) {
      if (!unexpired(row)) rows.delete(id);
      // The submission key is encrypted. Only the scoped list can tell if it is safe to drop.
      else if (time < (row.seen ?? row.created)) rows.set(id, { ...row, clockSkew: true });
      else if (time !== row.seen) rows.set(id, { ...row, seen: time });
    }
  }
  function matches(row: Stamp | undefined, stamp: Stamp) {
    return (
      row?.scope === stamp.scope && row.created === stamp.created && row.revision === stamp.revision
    );
  }
  async function list() {
    const scope = await scopeId();
    if (desktop) {
      const result = await native({ op: "list" });
      if (result?.corrupt === true) return [];
      const saved: Omit<SavedDraft, "scope">[] = result;
      return saved.map((row) => {
        validate(row);
        if (
          !uuid(row.id) ||
          !unexpired({ ...row, scope }) ||
          (row.created > now() && !(row.clockSkew && row.key)) ||
          !quantity(row.revision)
        )
          throw Error("invalid draft");
        return { ...row, scope };
      });
    }
    const rows = await transaction((rows) => {
      prune(rows);
      return [...rows.values()].filter((row) => row.scope === scope);
    });
    const drafts = await Promise.all(rows.map(unseal));
    if (!drafts.length) return [];
    return transaction((rows) => {
      prune(rows);
      return drafts.filter((d) => {
        const row = rows.get(d.id);
        if (!matches(row, d)) return false;
        if (row?.clockSkew) {
          if (!d.key) {
            rows.delete(d.id);
            return false;
          }
          d.clockSkew = true;
        }
        return true;
      });
    });
  }
  function sheet(initial?: SavedDraft) {
    let current = initial;
    let finished = false;
    let tail = Promise.resolve();
    function queue<T>(fn: () => Promise<T>) {
      const next = tail.then(fn);
      tail = next.then(
        () => {},
        () => {},
      );
      return next;
    }
    async function change(data: Contents | null, checkOnly = false) {
      const scope = await scopeId();
      const previous = current;
      if (!previous && !data) return;
      const stamp = {
        scope,
        id: previous?.id ?? crypto.randomUUID(),
        created: previous?.created ?? now(),
        revision: (previous?.revision ?? 0) + 1,
      };
      if (desktop) {
        if (previous && previous.scope !== scope) throw Error("identity");
        if (data) validate(data);
        const { id, created, revision } = stamp;
        const ok = await native({
          op: checkOnly ? "check" : data ? "put" : "remove",
          id,
          created,
          revision,
          ...data,
        });
        if (
          ok !== true ||
          !unexpired(stamp) ||
          (stamp.created > now() && !(previous?.key && !data))
        )
          throw Error("stale draft");
        if (!checkOnly) current = data ? { ...stamp, ...data } : undefined;
        return;
      }
      const encrypted = data ? await seal(stamp, data) : null;
      const committed = await transaction((rows) => {
        prune(rows);
        const stored = rows.get(stamp.id);
        if (
          !unexpired(stamp) ||
          ((stored?.clockSkew || stamp.created > now()) && !(previous?.key && !data)) ||
          (previous ? previous.scope !== scope || !matches(stored, previous) : !!stored)
        )
          return false;
        if (!checkOnly) {
          if (encrypted) rows.set(stamp.id, { ...encrypted, seen: now() });
          else rows.delete(stamp.id);
        }
        return true;
      });
      if (!committed) throw Error("stale draft");
      if (!checkOnly) current = data ? { ...stamp, ...data } : undefined;
    }
    function requirePending() {
      if (!current?.key) throw Error("missing submission");
      return { body: current.body, key: current.key };
    }
    return {
      clockSkew: () => !!current?.clockSkew,
      expires: () => (current ? current.created + lifetime : null),
      edit: (body: OrderCreateRequest | null) =>
        queue(async () => {
          if (finished || current?.key) throw Error("closed or pending");
          if (JSON.stringify(current?.body) === JSON.stringify(body)) return change(null, true);
          await change(body ? { body, key: null } : null);
        }),
      begin: (body: OrderCreateRequest, key: string) =>
        queue(async () => {
          if (current?.key || !current || JSON.stringify(current.body) !== JSON.stringify(body))
            throw Error("draft changed");
          await change({ body, key });
        }),
      pending: () =>
        queue(async () => {
          const expected = requirePending();
          const snapshot = current!;
          const saved = (await list()).find((row) => row.id === snapshot.id);
          if (
            !saved ||
            !matches(saved, snapshot) ||
            saved.key !== expected.key ||
            JSON.stringify(saved.body) !== JSON.stringify(expected.body)
          )
            throw Error("stale submission");
          current = saved;
          return { body: saved.body, key: saved.key };
        }),
      reject: () => queue(() => change({ body: requirePending().body, key: null })),
      confirm: () =>
        queue(async () => {
          requirePending();
          await change(null);
          finished = true;
        }),
    };
  }
  return {
    store,
    actor,
    list,
    sheet,
    corrupt: () => corrupt,
    clean: () => (desktop ? native({ op: "list" }) : transaction(prune)),
  };
}
export type DraftDevice = {
  book: ReturnType<typeof createDraftBook>;
  restored: SavedDraft[];
  epoch: () => number | null;
  failed?: boolean;
};
