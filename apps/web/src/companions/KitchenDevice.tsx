import { isCanonicalUuid } from "../shared/uuid";
import { useEffect, useState } from "react";
import { CountSheet } from "../shared/stock/CountSheet";
import { ConnectedKitchen } from "./ConnectedKitchen";
import type { KitchenChannel } from "./kitchenChannel";
import "./kitchen-device.css";
import { decodeShift, type ReadShift, ShiftSummary } from "./ShiftSummary";

type Identity = {
  store: string;
  session: string;
  device: string;
  epoch: number;
  use: "pos" | "kitchen" | "display";
  expires_at: string;
};

function identity(input: unknown): Identity {
  const value = input as Identity;
  if (
    !value ||
    typeof value !== "object" ||
    Object.keys(value).length !== 6 ||
    !isCanonicalUuid(value.device) ||
    !isCanonicalUuid(value.store) ||
    !isCanonicalUuid(value.session) ||
    !Number.isSafeInteger(value.epoch) ||
    value.epoch < 0 ||
    !["pos", "kitchen", "display"].includes(value.use) ||
    typeof value.expires_at !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(value.expires_at) ||
    !(Date.parse(value.expires_at) > Date.now())
  )
    throw new Error("invalid session");
  return value;
}

type Stock = {
  name: string;
  unit: string;
  opening: number;
  reserved: number;
  consumed: number;
  available: number;
  count?: {
    store: string;
    session: string;
    day: string;
    expected: number;
    wasted: number;
    generation: number;
  };
};
function sameIdentity(a: Identity, b: Identity) {
  return (
    a.store === b.store &&
    a.device === b.device &&
    a.epoch === b.epoch &&
    a.session === b.session &&
    a.use === b.use &&
    a.expires_at === b.expires_at
  );
}

function inventory(rows: unknown, verified: Identity): Stock[] | null {
  if (
    !Array.isArray(rows) ||
    rows.some(
      (row) =>
        !row ||
        typeof row.name !== "string" ||
        !row.name ||
        typeof row.unit !== "string" ||
        !["g", "ml", "개"].includes(row.unit) ||
        ![row.opening, row.reserved, row.consumed, row.available].every(Number.isSafeInteger),
    )
  )
    return null;
  const sheet = rows[0]?.count?.day;
  const seen = new Set<string>();
  for (const row of rows) {
    const id = JSON.stringify([row.name, row.unit]);
    if (seen.has(id) || row.opening < 0 || row.reserved < 0 || row.consumed < 0) return null;
    seen.add(id);
    const summary = row.count;
    if (summary === undefined && sheet === undefined) continue;
    if (
      !summary ||
      summary.store !== verified.store ||
      summary.session !== verified.session ||
      typeof sheet !== "string" ||
      !/^\d{4}-\d\d-\d\d$/.test(sheet) ||
      !Number.isFinite(Date.parse(sheet)) ||
      !new Date(sheet).toISOString().startsWith(sheet) ||
      summary.day !== sheet ||
      !Number.isSafeInteger(summary.expected) ||
      summary.expected !== row.available + row.reserved ||
      ![summary.wasted, summary.generation].every((n) => Number.isSafeInteger(n) && n >= 0)
    )
      return null;
  }
  return rows;
}

function StockTable({ rows }: { rows: Stock[] | null }) {
  return (
    <section className="device-stock" aria-label="재고 현황">
      <header>
        <h2>재고 현황</h2>
        {rows?.[0]?.count && (
          <CountSheet
            day={rows[0].count.day}
            lines={rows.map(({ name, unit, reserved, count }) => ({
              name,
              unit,
              reserved,
              expected: count!.expected,
              wasted: count!.wasted,
              generation: count!.generation,
            }))}
          />
        )}
      </header>
      {!rows ? (
        <p>재고를 확인할 수 없어요.</p>
      ) : !rows.length ? (
        <p>등록된 재료가 없어요.</p>
      ) : (
        <div>
          <table>
            <thead>
              <tr>
                <th>재료</th>
                <th>기초</th>
                <th>예약</th>
                <th>사용</th>
                <th>사용 가능</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  <th scope="row">
                    {row.name} ({row.unit})
                  </th>
                  <td>{row.opening}</td>
                  <td>{row.reserved}</td>
                  <td>{row.consumed}</td>
                  <td>
                    <strong>{row.available}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function KitchenDevice() {
  const [channel, setChannel] = useState<(KitchenChannel & { readShift?: ReadShift }) | null>();
  const [stock, setStock] = useState<Stock[] | null>(null);
  const [connected, setConnected] = useState(false);
  useEffect(() => {
    if (
      location.protocol !== "https:" ||
      location.pathname !== "/kitchen.html" ||
      location.search ||
      location.hash
    ) {
      setChannel(null);
      return;
    }
    const life = new AbortController();
    let next: number, expiry: number;
    let active: Identity | undefined;
    const stop = () => {
      clearTimeout(next);
      clearTimeout(expiry);
      life.abort();
      window.removeEventListener("pagehide", lock);
    };
    const lock = () => {
      if (life.signal.aborted) return;
      stop();
      setStock(null);
      setChannel(null);
    };
    const get = (path: string, signal?: AbortSignal) =>
      fetch(path, {
        credentials: "same-origin",
        mode: "same-origin",
        redirect: "error",
        cache: "no-store",
        signal: AbortSignal.any([
          life.signal,
          AbortSignal.timeout(4000),
          ...(signal ? [signal] : []),
        ]),
      });
    async function currentSession(signal?: AbortSignal) {
      const reply = await get("/v1/store/session", signal);
      if (reply.status !== 200) throw new Error("session denied");
      return identity(await reply.json());
    }
    function shiftReader(verified: Identity): ReadShift {
      return async (signal) => {
        const response = await get(
          location.origin + "/v1/stores/" + verified.store + "/devices/shift",
          signal,
        );
        const data: unknown = response.status === 200 ? await response.json() : null;
        signal.throwIfAborted();
        life.signal.throwIfAborted();
        const session =
          response.status === 401 ? null : await currentSession(signal).catch(() => null);
        signal.throwIfAborted();
        life.signal.throwIfAborted();
        if (!session || !sameIdentity(verified, session)) {
          lock();
          throw new Error("session denied");
        }
        return decodeShift(data, verified.store, verified.session);
      };
    }
    async function refresh() {
      try {
        const verified = await currentSession();
        if (life.signal.aborted) return;
        if (active) {
          if (!sameIdentity(active, verified)) return lock();
        } else {
          active = verified;
          const expiresAt = Date.parse(verified.expires_at);
          expiry = window.setTimeout(lock, Math.min(2147483647, expiresAt - Date.now()));
          setChannel({
            enabled: true,
            readShift: verified.use === "pos" ? shiftReader(verified) : undefined,
            origin: location.origin,
            store: verified.store,
            epoch: verified.epoch,
            controls: verified.use !== "display",
            logout: life.signal,
            onDenied: lock,
            expiresAt,
            pollMs: 5000,
            reconnectMs: 3000,
            timeoutMs: 4000,
          });
        }
        if (verified.use === "pos") {
          const result = await get(
            location.origin + "/v1/stores/" + verified.store + "/devices/stock",
          ).catch(() => null);
          if (life.signal.aborted) return;
          if (result?.status === 401) return lock();
          if (result?.status === 403) {
            // Stock requires owner access. A live POS may still use the kitchen.
            setStock(null);
            if (!sameIdentity(verified, await currentSession())) return lock();
          } else {
            const rows =
              result?.status === 200
                ? inventory(await result.json().catch(() => null), verified)
                : null;
            if (rows?.[0]?.count && !sameIdentity(verified, await currentSession())) return lock();
            if (!life.signal.aborted) setStock(rows);
          }
        }
        if (!life.signal.aborted) next = window.setTimeout(refresh, 5000);
      } catch {
        lock();
      }
    }
    window.addEventListener("pagehide", lock);
    void refresh();
    return stop;
  }, []);
  if (!channel)
    return (
      <main>
        <h1>KINO 주방</h1>
        <p role="status">
          {channel === null ? "기기 인증을 다시 확인해 주세요." : "기기 확인 중…"}
        </p>
        {channel === null && <a href="/kitchen.html">다시 연결</a>}
      </main>
    );
  return (
    <>
      <ConnectedKitchen channel={channel} onConnection={setConnected} />
      {channel.readShift && stock && (
        <ShiftSummary read={channel.readShift} connected={connected} />
      )}
      {channel.readShift && <StockTable rows={stock} />}
    </>
  );
}
