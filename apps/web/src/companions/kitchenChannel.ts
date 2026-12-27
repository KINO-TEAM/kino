import type { components } from "../../../../packages/api-client/schema";

type Change = components["schemas"]["KitchenChangedFrame"];
export type KitchenChannel = Readonly<{
  enabled: boolean;
  controls?: boolean;
  onDenied?: () => void;
  expiresAt?: number;
  origin: string;
  store: string;
  epoch: number;
  logout: AbortSignal;
  pollMs: number;
  reconnectMs: number;
  timeoutMs: number;
}>;

export const uuid = (v: unknown): v is string =>
  typeof v === "string" && /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(v);
const positive = (v: unknown): v is number =>
  typeof v === "number" && Number.isSafeInteger(v) && v > 0;
function exact(v: unknown, ...keys: string[]): v is Record<string, unknown> {
  return (
    !!v &&
    typeof v === "object" &&
    !Array.isArray(v) &&
    Object.keys(v).length === keys.length &&
    keys.every((k) => Object.hasOwn(v, k))
  );
}

function hint(data: unknown): Change["payload"] | null {
  if (typeof data !== "string") return null;
  let frame: unknown;
  try {
    frame = JSON.parse(data);
  } catch {
    return null;
  }
  if (
    !exact(frame, "schema_version", "message_id", "type", "payload") ||
    frame.schema_version !== "1.0" ||
    frame.type !== "kitchen.changed" ||
    !uuid(frame.message_id)
  )
    return null;
  const p = frame.payload;
  if (
    !exact(p, "entity_id", "event_id", "version", "occurred_at") ||
    !uuid(p.entity_id) ||
    !uuid(p.event_id) ||
    !positive(p.version) ||
    typeof p.occurred_at !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(p.occurred_at) ||
    !Number.isFinite(Date.parse(p.occurred_at))
  )
    return null;
  return {
    entity_id: p.entity_id,
    event_id: p.event_id,
    version: p.version,
    occurred_at: p.occurred_at,
  };
}

// Project only the existing subscription.Ticket fields into the read-only board.
type Row = { id: string; number: number; channel: string; version: number; status: string };
export type Board = { rows: Row[]; connected: boolean; checked: Date };
function decode(data: unknown, store: string) {
  if (!Array.isArray(data)) return null;
  const rows = new Map<string, Row>();
  for (const t of data) {
    if (
      !exact(t, "store", "order", "number", "channel", "version", "status") ||
      t.store !== store ||
      !uuid(t.order) ||
      !positive(t.number) ||
      !positive(t.version) ||
      typeof t.channel !== "string" ||
      !t.channel ||
      typeof t.status !== "string" ||
      !t.status ||
      rows.has(t.order)
    )
      return null;
    rows.set(t.order, {
      id: t.order,
      number: t.number,
      channel: t.channel,
      version: t.version,
      status: t.status,
    });
  }
  return rows;
}

export function connectKitchen(
  config: KitchenChannel,
  show: (value: Board | null) => void,
  confirmed = new Map<string, Row>(),
) {
  const { enabled, origin, store, epoch, logout, pollMs, reconnectMs, timeoutMs } = config;
  if (
    enabled !== true ||
    origin !== location.origin ||
    location.protocol !== "https:" ||
    !uuid(store) ||
    !Number.isSafeInteger(epoch) ||
    epoch < 0 ||
    !logout ||
    logout.aborted ||
    ![pollMs, reconnectMs, timeoutMs].every((v) => positive(v) && v <= 2147483647)
  )
    return;
  const url = origin + "/v1/stores/" + store + "/kitchen/" + epoch;
  const minimum = new Map<string, number>();
  for (const row of confirmed.values()) minimum.set(row.id, row.version);
  let socket: WebSocket | undefined;
  let request: AbortController | undefined;
  let retry: number, handshake: number, poll: number;
  let stopped = false,
    connected = false;

  function disconnect() {
    clearTimeout(handshake);
    const old = socket;
    socket = undefined;
    connected = false;
    old?.close();
  }
  function stop() {
    stopped = true;
    logout.removeEventListener("abort", revoke);
    clearTimeout(retry);
    clearInterval(poll);
    request?.abort();
    disconnect();
  }
  function revoke() {
    stop();
    confirmed.clear();
    show(null);
    if (!logout.aborted) config.onDenied?.();
  }

  async function refresh() {
    if (stopped || request) return;
    const current = new AbortController();
    request = current;
    const deadline = window.setTimeout(() => {
      current.abort();
      if (request === current && !stopped) {
        request = undefined;
        show(null);
      }
    }, timeoutMs);
    current.signal.addEventListener("abort", () => clearTimeout(deadline), { once: true });
    try {
      // A hint arriving during a scan may describe a row absent from that response.
      for (let pass = 0; pass < 2; pass++) {
        const before = new Map(minimum);
        const response = await fetch(url, {
          credentials: "same-origin",
          mode: "same-origin",
          redirect: "error",
          cache: "no-store",
          signal: current.signal,
        });
        if (current.signal.aborted) return;
        if (response.status === 401 || response.status === 403) return revoke();
        if (response.status !== 200) break;
        const rows = decode(await response.json(), store);
        if (current.signal.aborted) return;
        if (!rows) break;
        const gap = Array.from(minimum).some(([id, version]) => {
          const row = rows.get(id);
          if (!row) return before.get(id) !== version;
          const last = confirmed.get(id);
          return (
            row.version < version ||
            (row.version === last?.version &&
              (row.status !== last.status ||
                row.channel !== last.channel ||
                row.number !== last.number))
          );
        });
        if (gap) continue;
        confirmed.clear();
        minimum.clear();
        for (const row of rows.values()) {
          confirmed.set(row.id, row);
          minimum.set(row.id, row.version);
        }
        show({ rows: [...rows.values()], connected, checked: new Date() });
        return;
      }
    } catch {
      // The next independent full scan can recover without replaying a command.
    } finally {
      clearTimeout(deadline);
      if (request === current) request = undefined;
    }
    if (!current.signal.aborted) show(null);
  }

  function resync() {
    request?.abort();
    request = undefined;
    show(null);
    void refresh();
  }
  function fallback() {
    const wasConnected = connected;
    disconnect();
    if (wasConnected) resync();
    else void refresh();
    retry = window.setTimeout(connect, reconnectMs);
  }
  function connect() {
    if (stopped) return;
    let ws: WebSocket;
    try {
      ws = new WebSocket(url.replace(/^https:/, "wss:"));
    } catch {
      fallback();
      return;
    }
    socket = ws;
    handshake = window.setTimeout(fallback, timeoutMs);
    ws.addEventListener("open", () => {
      if (socket !== ws) return;
      clearTimeout(handshake);
      connected = true;
      resync();
    });
    ws.addEventListener("message", ({ data }) => {
      if (socket !== ws || !connected) return;
      const change = hint(data);
      if (!change) return;
      const { entity_id: id, version } = change;
      const floor = minimum.get(id) ?? 0;
      if (
        version < floor ||
        (version === floor && (request || confirmed.get(id)?.version === version))
      )
        return;
      minimum.set(id, version);
      show(null);
      void refresh();
    });
    ws.addEventListener("error", () => {
      if (socket === ws) fallback();
    });
    ws.addEventListener("close", ({ code }) => {
      if (socket !== ws) return;
      if (code === 1008) revoke();
      else fallback();
    });
  }
  logout.addEventListener("abort", revoke);
  poll = window.setInterval(() => {
    if (connected || !socket) void refresh();
  }, pollMs);
  connect();
  return stop;
}
