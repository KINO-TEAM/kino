import { it, expect, vi } from "vitest";
import { localApi, localStores } from "./local";
import { ApiError, NetworkError } from "./client";

it("저장 응답 유실 뒤 같은 키를 전달하고 연습 서버로 전환하지 않는다", async () => {
  const replies: RequestInit[] = [];
  const api = localApi("A", "fake", async (url, init) => {
    expect(url).toBe("/__kino_core/v1/stores/" + localStores.A + "/orders");
    replies.push(init!);
    if (replies.length === 1) throw new Error("offline");
    return Response.json({ code: "VALIDATION_FAILED", detail: "품절" }, { status: 422 });
  });
  const body = { items: [{ menu_item_id: "fixture", quantity: 1 }] };
  await expect(api.createOrder(body, "same")).rejects.toBeInstanceOf(NetworkError);
  await expect(api.createOrder(body, "same")).rejects.toBeInstanceOf(ApiError);
  expect(replies.map((x) => new Headers(x.headers).get("Idempotency-Key"))).toEqual([
    "same",
    "same",
  ]);
  expect(
    replies.every(
      (x) => x.credentials === "omit" && x.redirect === "error" && x.cache === "no-store",
    ),
  ).toBe(true);
});

it("매장 변경 시 경로와 개발용 인증을 따로 전달한다", async () => {
  const fetch = vi.fn(async (_url: string, _opts?: RequestInit) => Response.json({ items: [] }));
  for (const store of ["A", "B"] as const) {
    await localApi(store, "fake" + store, fetch).listMenuGroups();
    const [url, opts] = fetch.mock.calls.at(-1)!;
    expect(url).toContain("/" + localStores[store] + "/");
    expect(url).not.toContain("fake");
    expect(new Headers(opts!.headers).get("Authorization")).toBe("Bearer fake" + store);
  }
  expect(() => localApi("A", "  ", fetch)).toThrow();
});

it("결과 조회는 원래 본문과 헤더만 POST하고 201 생성 응답을 거절한다", async () => {
  const transport = vi.fn(async (_url: string, _init?: RequestInit) =>
    Response.json({}, { status: 201 }),
  );
  const api = localApi("A", "fixture", transport);
  const body = { items: [{ menu_item_id: crypto.randomUUID(), quantity: 1 }] };
  await expect(api.recoverOrder(body, "original")).rejects.toThrow();
  const [url, init] = transport.mock.calls[0]!;
  expect(url).toBe("/__kino_core/v1/stores/" + localStores.A + "/orders/recover");
  expect(init).toMatchObject({ method: "POST", cache: "no-store", body: JSON.stringify(body) });
  expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("original");
});
