import type { FetchLike } from "./client";
import type { Registration } from "./desk";
import type { MenuGroup, MenuItem, MenuItemDetail } from "./types";

type Menu = { groups: MenuGroup[]; items: MenuItem[] };
type State = {
  status: "online" | "offline" | "checking" | "expired";
  menu: (Menu & { updatedAt: number }) | null;
};
export type Connection = Pick<
  ReturnType<typeof createConnection>,
  "key" | "refresh" | "snapshot" | "subscribe"
>;

export function createConnection(
  reg: Registration,
  transport: FetchLike,
  read: () => Promise<Menu>,
) {
  let state: State = { status: "online", menu: null };
  const listeners = new Set<() => void>();
  const details = new Map<string, MenuItemDetail>();
  let generation = 0;
  let timer: number | undefined;
  function publish(status: State["status"], menu = state.menu) {
    state = { status, menu };
    listeners.forEach((fn) => fn());
  }
  function expire() {
    if (state.status === "expired") return;
    clearTimeout(timer);
    generation++;
    details.clear();
    publish("expired", null);
  }
  function active() {
    if (reg.logout.aborted || Date.now() >= reg.expiresAt) expire();
    return state.status !== "expired";
  }
  function schedule() {
    if (active())
      timer = window.setTimeout(schedule, Math.min(2147483647, reg.expiresAt - Date.now()));
  }
  reg.logout.addEventListener("abort", expire, { once: true });
  schedule();

  function disconnect() {
    if (state.status === "online" || state.status === "checking") {
      generation++;
      publish("offline");
    }
  }
  const fetch: FetchLike = async (url, init) => {
    if (
      !active() ||
      state.status === "offline" ||
      (state.status === "checking" && (init?.method ?? "GET") !== "GET")
    )
      throw new Error("Core 연결 필요");
    const id = generation;
    let response: Response;
    try {
      response = await transport(url, { ...init, cache: "no-store" });
    } catch (error) {
      if (
        id === generation &&
        (!init?.signal?.aborted || init.signal.reason?.name === "TimeoutError")
      )
        disconnect();
      throw error;
    }
    if (
      response.status === 401 ||
      (response.status === 403 && /\/menu-(groups|items)[?]/.test(url))
    )
      expire();
    if (!active()) throw new Error("세션 종료");
    if (id === generation && [502, 503, 504].includes(response.status)) disconnect();
    return response;
  };
  let loading: Promise<void> | undefined;
  function refresh() {
    if (!active()) return Promise.resolve();
    if (loading && state.status !== "offline") return loading;
    if (state.status === "offline") publish("checking");
    const id = generation;
    const current = read()
      .then((menu) => {
        if (active() && id === generation) {
          details.clear();
          publish("online", { ...menu, updatedAt: Date.now() });
        }
      })
      .catch(() => {
        if (id === generation) disconnect();
      })
      .finally(() => {
        if (loading === current) loading = undefined;
      });
    loading = current;
    return current;
  }
  async function detail(key: string, load: () => Promise<MenuItemDetail>) {
    if (!active()) throw new Error("세션 종료");
    const cached = details.get(key);
    if (state.status !== "online" && cached) return cached;
    const menu = state.menu;
    try {
      const item = await load();
      if (!active() || menu !== state.menu) throw new Error("메뉴가 변경되었습니다.");
      if (item.id === key) details.set(key, item);
      return item;
    } catch (error) {
      if (active() && menu === state.menu && state.status === "offline" && cached) return cached;
      throw error;
    }
  }
  return {
    key: crypto.randomUUID(),
    fetch,
    refresh,
    detail,
    disconnect,
    snapshot: () => state,
    subscribe: (fn: () => void) => {
      listeners.add(fn);
      return () => {
        listeners.delete(fn);
      };
    },
  };
}
