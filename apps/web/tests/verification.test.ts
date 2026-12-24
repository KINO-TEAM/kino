import { expect, it, vi } from "vitest";
import { createApiClient, type FetchLike } from "../src/shared/api/client";

// 격리 시험 전용. 매장 증명 헤더와 합성 주소는 운영 계약이 아니다.
const origin = "https://ledger.invalid";
function rehearsal(send: FetchLike) {
  const ledger = document.createElement("main");
  let generation = 0;
  async function open(store: string, address = origin) {
    const current = ++generation;
    ledger.textContent = "연결 불가";
    if (address !== origin || !["A", "B"].includes(store)) return;
    const api = createApiClient({
      baseUrl: address,
      storeId: store,
      token: "synthetic-" + store,
      fetch: async (url, init) => {
        if (url !== origin + "/v1/stores/" + store + "/orders?limit=100") throw Error();
        const response = await send(url, {
          ...init,
          redirect: "error",
          credentials: "omit",
          cache: "no-store",
        });
        if (!response.ok || response.redirected || response.headers.get("X-Test-Store") !== store)
          throw Error();
        return response;
      },
    });
    try {
      const page = await api.listOrders();
      if (current === generation) ledger.textContent = page.items.map((row) => row.id).join();
    } catch {
      if (current === generation) ledger.textContent = "연결 불가";
    }
  }
  return { ledger, open };
}
function orders(store: string) {
  return Response.json(
    { items: [{ id: store + "-order" }] },
    { headers: { "X-Test-Store": store } },
  );
}
it("주소 누락과 개발·외부 주소는 요청 전에 거부한다", async () => {
  const send = vi.fn();
  const { open, ledger } = rehearsal(send);
  for (const address of [
    "",
    "/",
    "http://127.0.0.1",
    origin + ":8443",
    "https://user@ledger.invalid",
    "https://other.invalid",
  ]) {
    await open("A", address);
    expect(ledger.textContent).toBe("연결 불가");
  }
  expect(send).not.toHaveBeenCalled();
});
it.each(["401", "403", "302", "offline", "B"])(
  "%s 응답은 초기 연결과 사용 중 장부를 닫는다",
  async (failure) => {
    let valid = false;
    const send = vi.fn(async (_url: string, init?: RequestInit) => {
      if (valid && new Headers(init?.headers).get("authorization") === "Bearer synthetic-A")
        return orders("A");
      if (failure === "B") return orders("B");
      if (failure === "offline") throw TypeError();
      if (failure === "302") return Response.redirect("http://127.0.0.1:5173", 302);
      return new Response(null, { status: Number(failure) });
    });
    const { open, ledger } = rehearsal(send);
    for (valid of [false, true, false]) {
      await open("A");
      expect(ledger.textContent).toBe(valid ? "A-order" : "연결 불가");
    }
    expect(send).toHaveBeenCalledTimes(3);
    for (const [, init] of send.mock.calls) expect(init?.redirect).toBe("error");
  },
);
it("매장을 전환하면 늦은 A 장부가 B를 덮지 않는다", async () => {
  let finish!: (r: Response) => void;
  const delayed = new Promise<Response>((resolve) => {
    finish = resolve;
  });
  const { open, ledger } = rehearsal(async (url) => (url.includes("/A/") ? delayed : orders("B")));
  const old = open("A");
  await open("B");
  expect(ledger.textContent).toBe("B-order");
  finish(orders("A"));
  await old;
  expect(ledger.textContent).toBe("B-order");
});
