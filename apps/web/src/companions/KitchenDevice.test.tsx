// @vitest-environment-options { "url": "https://kitchen.invalid/kitchen.html" }
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { KitchenDevice } from "./KitchenDevice";

const grant = {
  store: crypto.randomUUID(),
  device: crypto.randomUUID(),
  session: crypto.randomUUID(),
  epoch: 8,
  use: "pos",
  expires_at: new Date(Date.now() + 86400000).toISOString(),
};
const ticket = {
  store: grant.store,
  order: crypto.randomUUID(),
  number: 42,
  channel: "pos",
  version: 2,
  status: "waiting",
};
const stock = {
  name: "도우",
  unit: "g",
  opening: 1200,
  reserved: 415,
  consumed: 0,
  available: 785,
};
const url = location.origin + "/v1/stores/" + grant.store;
const board = url + "/kitchen/8";

function launch(session: unknown = grant, push = 204, owner = true) {
  const socket = new EventTarget();
  vi.stubGlobal(
    "WebSocket",
    class extends EventTarget {
      constructor() {
        super();
        Object.assign(socket, { close: vi.fn() });
        queueMicrotask(() => socket.dispatchEvent(new Event("open")));
        return socket as this;
      }
    },
  );
  const get = vi.fn(async (path: string, opts: RequestInit) => {
    if (path === "/v1/store/session") return Response.json(session);
    if (path === board) return Response.json([ticket]);
    if (path === url + "/devices/stock")
      return owner ? Response.json([stock]) : new Response(null, { status: 403 });
    if (path === board + "/" + ticket.order && opts.method === "POST")
      return new Response(null, { status: push });
    throw new Error("Unexpected endpoint");
  });
  vi.stubGlobal("fetch", get);
  render(<KitchenDevice />);
  return { get, socket };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it.each([
  null,
  { ...grant, epoch: -1 },
  { ...grant, expires_at: "2001-01-01T00:00:00Z" },
  { ...grant, use: "developer" },
])("세션이 유효하지 않으면 업무 요청을 차단한다", async (session) => {
  const { get } = launch(session);
  await screen.findByText("기기 인증을 다시 확인해 주세요.");
  expect(get).toHaveBeenCalledTimes(1);
});

it("POS에서 재고와 주문을 조회하고 권한이 사라지면 함께 지운다", async () => {
  const { get } = launch(grant, 403);
  await screen.findByText("도우 (g)");
  await screen.findByText("42번");
  expect(get).toHaveBeenCalledWith(
    "/v1/store/session",
    expect.objectContaining({
      credentials: "same-origin",
      mode: "same-origin",
      cache: "no-store",
      redirect: "error",
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "조리 시작" }));
  await screen.findByText("기기 인증을 다시 확인해 주세요.");
  expect(screen.queryByText("도우 (g)")).toBeNull();
  expect(screen.queryByText("42번")).toBeNull();
});

it("표시 전용 기기는 재고 조회와 주문 수정이 없고 서버 철회 시 닫힌다", async () => {
  const { get, socket } = launch({ ...grant, use: "display" });
  await screen.findByText("42번");
  expect(screen.queryByRole("button")).toBeNull();
  expect(get).not.toHaveBeenCalledWith(url + "/devices/stock", expect.anything());
  act(() => {
    socket.dispatchEvent(new CloseEvent("close", { code: 1008 }));
  });
  await screen.findByText("기기 인증을 다시 확인해 주세요.");
  expect(screen.queryByText("42번")).toBeNull();
});

it("만료 시 갱신을 기다리지 않고 화면을 비운다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  launch({ ...grant, use: "kitchen", expires_at: new Date(Date.now() + 900).toISOString() });
  await act(() => vi.advanceTimersByTimeAsync(1).then(() => {}));
  expect(screen.getByText("42번")).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(900).then(() => {}));
  expect(screen.queryByText("42번")).toBeNull();
});

it("재고 권한이 없는 POS에서도 주방 작업을 유지한다", async () => {
  launch(grant, 204, false);
  await screen.findByText("42번");
  expect(screen.getByText("재고를 확인할 수 없어요.")).toBeVisible();
  expect(screen.getByRole("button", { name: "조리 시작" })).toBeEnabled();
});

it("기기 쿠키가 교체되면 기존 주문을 지우고 새 세션으로 넘어가지 않는다", async () => {
  vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
  const { get } = launch();
  await act(() => vi.advanceTimersByTimeAsync(1).then(() => {}));
  expect(screen.getByText("42번")).toBeVisible();
  get.mockResolvedValueOnce(Response.json({ ...grant, session: crypto.randomUUID() }));
  await act(() => vi.advanceTimersByTimeAsync(5000).then(() => {}));
  expect(screen.queryByText("42번")).toBeNull();
  expect(screen.queryByText("도우 (g)")).toBeNull();
  expect(screen.getByText("기기 인증을 다시 확인해 주세요.")).toBeVisible();
});
