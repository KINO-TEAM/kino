// @vitest-environment-options { "url": "https://store.invalid/" }
import { expect, it, vi } from "vitest";
import { createApiClient } from "./client";

function setup() {
  const end = new AbortController();
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
    Response.json({ items: [], next_cursor: null }),
  );
  const api = createApiClient({
    baseUrl: "",
    local: true,
    storeId: crypto.randomUUID(),
    token: "test",
    fetch,
    registered: { session: crypto.randomUUID(), expiresAt: Date.now() + 60000, logout: end.signal },
  });
  return { api, fetch, end, connection: api.connection! };
}
it("단절 중 쓰기를 차단하고 수동 재연결은 메뉴만 읽는다", async () => {
  const { api, fetch, end, connection } = setup();
  await connection.refresh();
  const menu = connection.snapshot().menu;
  expect(menu?.updatedAt).toBeTruthy();
  fetch.mockRejectedValueOnce(new TypeError());
  await expect(api.listOrders()).rejects.toThrow();
  expect(connection.snapshot().menu).toBe(menu);
  expect(setup().connection.snapshot().menu).toBeNull();
  fetch.mockClear();
  await expect(api.createMenuGroup("test", "key")).rejects.toThrow();
  await expect(api.createOrder({ items: [] }, "key")).rejects.toThrow();
  expect(fetch).not.toHaveBeenCalled();
  await connection.refresh();
  expect(fetch.mock.calls.map(([, init]) => init?.method ?? "GET")).toEqual(["GET", "GET"]);
  expect(connection.snapshot().status).toBe("online");
  end.abort();
  expect(connection.snapshot().menu).toBeNull();
});

it("예약, 취소, 가격 변경도 전송하지 않고 재연결 실패 시 이전 메뉴를 유지한다", async () => {
  const { api, fetch, connection, end } = setup();
  await connection.refresh();
  const menu = connection.snapshot().menu;
  const id = crypto.randomUUID();
  const signal = new AbortController().signal;
  fetch.mockRejectedValueOnce(new TypeError());
  await expect(api.desk!.reservation(id, signal)).rejects.toThrow();
  fetch.mockClear();
  await expect(
    api.desk!.save(id, signal, { at: new Date().toISOString(), version: 1, cancel: true }),
  ).rejects.toThrow();
  await expect(
    api.updateMenuItem(id, 1, { price: { amount: 100, currency: "KRW" } }),
  ).rejects.toThrow();
  await expect(api.updateOrder(id, 1, { memo: "변경" })).rejects.toThrow();
  expect(fetch).not.toHaveBeenCalled();
  fetch.mockRejectedValueOnce(new TypeError());
  await connection.refresh();
  expect(connection.snapshot()).toEqual({ status: "offline", menu });
  end.abort();
});

it("만료 뒤 늦은 조회로 메뉴를 되살리지 않는다", async () => {
  vi.useFakeTimers();
  try {
    const { connection, fetch } = setup();
    await connection.refresh();
    let finish!: (value: Response) => void;
    const late = new Promise<Response>((resolve) => {
      finish = resolve;
    });
    fetch.mockReturnValueOnce(late);
    const read = connection.refresh();
    vi.advanceTimersByTime(60001);
    finish(Response.json({ items: [], next_cursor: null }));
    await read;
    expect(connection.snapshot()).toEqual({ status: "expired", menu: null });
  } finally {
    vi.useRealTimers();
  }
});
