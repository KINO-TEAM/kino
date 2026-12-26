import { afterEach, expect, test, vi } from "vitest";
import { createWorkspace } from "./transport";

afterEach(() => {
  vi.unstubAllGlobals();
});

test("만료된 주문은 자동 전송하지 않고 조회와 견적만 재인증 뒤 이어간다", async () => {
  const lock = vi.fn();
  const workspace = createWorkspace("demo", lock);
  const send = vi.fn().mockImplementation(async () => Response.json({}, { status: 401 }));
  vi.stubGlobal("fetch", send);
  const body = { items: [] };
  const list = workspace.api.listOrders();
  const quote = workspace.api.quoteOrder(body);
  await expect(workspace.api.createOrder(body, "same-key")).rejects.toMatchObject({
    problem: { status: 401 },
  });
  expect(lock).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledTimes(3);
  send.mockImplementation(async () => Response.json({}));
  workspace.resume();
  await Promise.all([list, quote]);
  expect(send).toHaveBeenCalledTimes(5);
  await workspace.api.createOrder(body, "same-key");
  const writes = send.mock.calls.filter(
    ([url, init]) => url.endsWith("/orders") && init.method === "POST",
  );
  expect(writes.map(([, init]) => init.headers.get("Idempotency-Key"))).toEqual([
    "same-key",
    "same-key",
  ]);
});

test("로그아웃하면 대기 중인 조회도 새 세션에 전송하지 않는다", async () => {
  const workspace = createWorkspace("demo", vi.fn());
  const send = vi.fn();
  vi.stubGlobal("fetch", send);
  workspace.lock();
  const pending = workspace.api.listOrders();
  workspace.close();
  await expect(pending).rejects.toMatchObject({ problem: { status: 401 } });
  expect(send).not.toHaveBeenCalled();
});

test("세션이 바뀐 뒤 도착한 복구 성공 응답은 버리고 자동 재요청하지 않는다", async () => {
  const workspace = createWorkspace("demo", vi.fn());
  let finish!: (r: Response) => void;
  const send = vi.fn(
    () =>
      new Promise<Response>((resolve) => {
        finish = resolve;
      }),
  );
  vi.stubGlobal("fetch", send);
  const pending = workspace.api.recoverOrder({ items: [] }, "first");
  workspace.lock();
  workspace.resume();
  finish(Response.json({ version: 1 }));
  await expect(pending).rejects.toThrow();
  expect(send).toHaveBeenCalledOnce();
});

test.each([
  [404, "HTTP_404", false],
  [409, "IDEMPOTENCY_RESULT_UNAVAILABLE", false],
  [404, "STORE_NOT_FOUND", true],
  [403, "FORBIDDEN", true],
  [404, "UNKNOWN", true],
] as const)("복구 응답 %s %s에서 매장 권한 잠금 여부", async (status, code, locked) => {
  const lock = vi.fn();
  const workspace = createWorkspace("demo", lock);
  vi.stubGlobal("fetch", async () => Response.json({ status, code }, { status }));
  await expect(workspace.api.recoverOrder({ items: [] }, "first")).rejects.toThrow();
  expect(workspace.epoch() === null).toBe(locked);
  expect(lock).toHaveBeenCalledTimes(locked ? 1 : 0);
});
