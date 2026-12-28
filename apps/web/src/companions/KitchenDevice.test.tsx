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

function launch(
  session: unknown = grant,
  push = 204,
  owner = true,
  shift?: () => Response | Promise<Response>,
  inventory: () => unknown[] = () => [stock],
) {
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
    if (path === url + "/devices/shift" && shift) return shift();
    if (path === board) return Response.json([ticket]);
    if (path === url + "/devices/stock")
      return owner ? Response.json(inventory()) : new Response(null, { status: 403 });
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
  expect(screen.queryByText("오늘의 운영")).toBeNull();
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

function summary() {
  return {
    store: grant.store,
    session: grant.session,
    day: "2026-12-01",
    observed_at: new Date().toISOString(),
    missing: 2,
    review: 1,
    checks: [
      { number: 43, status: "queued", pies: 1 },
      { number: 44, status: "sent", pies: 2 },
      { number: 45, status: "waste_review", pies: null },
      { number: 46, status: "missing", pies: null },
      { number: 47, status: "missing", pies: null },
    ],
    usage: [{ name: "치즈", unit: "g", reserved: 340, consumed: 225 }],
    load: { waiting: 1, oven: 2, packing: 3, longest_seconds: 91, level: "busy" },
  };
}
async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
async function openSummary(
  reply = (): Response | Promise<Response> => Response.json(summary()),
  session = { ...grant },
) {
  vi.useFakeTimers({
    toFake: ["setTimeout", "clearTimeout", "Date", "setInterval", "clearInterval", "performance"],
  });
  const launchResult = launch(session, 204, true, reply);
  await tick(0);
  expect(launchResult.get).not.toHaveBeenCalledWith(url + "/devices/shift", expect.anything());
  fireEvent.click(screen.getByRole("button", { name: "오늘의 운영" }));
  await tick(0);
  return launchResult;
}

it("영업일 기준 추정치와 혼잡 근거를 펼친 동안에만 조회한다", async () => {
  const { get } = await openSummary();
  expect(get).toHaveBeenCalledWith(
    url + "/devices/shift",
    expect.objectContaining({
      credentials: "same-origin",
      mode: "same-origin",
      cache: "no-store",
      redirect: "error",
    }),
  );
  for (const text of [
    "치즈 (g)",
    "340",
    "225",
    "집계 누락 2건",
    "폐기 검토 1건",
    "혼잡",
    "최장 대기 1분 31초",
  ])
    expect(screen.getByText(text)).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "혼잡 제안" })).not.toBeChecked();
  expect(screen.queryByText(/연장/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "오늘의 운영" }));
  await tick(15000);
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  expect(get.mock.calls.filter(([path]) => path.endsWith("/devices/shift"))).toHaveLength(1);
});

it("선택 후 연장 제안을 보이고 연속 10분 혼잡해야 중지를 제안하며 닫아도 주문은 바꾸지 않는다", async () => {
  const { get } = await openSummary();
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  expect(screen.getByText(/연장/)).toBeVisible();
  await tick(599999);
  expect(screen.queryByText(/일시 중지/)).toBeNull();
  await tick(1);
  expect(screen.getByText(/일시 중지/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "제안 닫기" }));
  await tick(5000);
  expect(screen.queryByText(/일시 중지|연장/)).toBeNull();
  expect(get.mock.calls.every(([, opts]) => (opts.method ?? "GET") === "GET")).toBe(true);
});
it("혼잡 근거가 없거나 연결이 끊기면 제안을 지운다", async () => {
  let unknown = false;
  const { socket } = await openSummary(() =>
    Response.json(unknown ? { ...summary(), load: null } : summary()),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  await tick(590000);
  unknown = true;
  await tick(5000);
  expect(screen.getByText("치즈 (g)")).toBeVisible();
  expect(screen.queryByText(/일시 중지|연장/)).toBeNull();
  unknown = false;
  await tick(10000);
  expect(screen.queryByText(/일시 중지/)).toBeNull();
  expect(screen.getByText(/연장/)).toBeVisible();
  act(() => {
    socket.dispatchEvent(new CloseEvent("close", { code: 1006 }));
  });
  await tick(0);
  expect(screen.queryByText(/일시 중지|연장/)).toBeNull();
});
it("응답이 멈추면 갱신을 기다리지 않고 이전 수치와 제안을 숨긴다", async () => {
  let first = true;
  await openSummary(() => {
    if (!first) return new Promise<Response>(() => {});
    first = false;
    return Response.json(summary());
  });
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  await tick(10000);
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  expect(screen.queryByText(/연장/)).toBeNull();
});
it.each([
  { session: crypto.randomUUID() },
  { store: crypto.randomUUID() },
  { day: "2026-02-30" },
  { observed_at: "2000-01-01T00:00:00Z" },
  { missing: -1 },
  { missing: 1 },
  { checks: [...summary().checks, summary().checks[0]] },
  { checks: [{ number: 48, status: "sent", pies: -1 }, ...summary().checks] },
  { usage: [{ ...summary().usage[0], unit: "kg" }] },
  { load: { ...summary().load, level: "unknown" } },
])("다른 범위나 잘못된 운영 정보는 감춘다 %o", async (patch) => {
  await openSummary(() => Response.json({ ...summary(), ...patch }));
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  expect(screen.getByText("운영 정보를 확인할 수 없어요.")).toBeVisible();
  expect(screen.getByText("42번")).toBeVisible();
});
it("운영 응답이 오는 동안 세션이 바뀌면 기기를 잠근다", async () => {
  const session = { ...grant };
  await openSummary(() => {
    session.session = crypto.randomUUID();
    return Response.json(summary());
  }, session);
  expect(screen.getByText("기기 인증을 다시 확인해 주세요.")).toBeVisible();
  expect(screen.queryByText("치즈 (g)")).toBeNull();
});

it("응답 시각이 앞으로 가지 않으면 기존 값과 제안을 지운다", async () => {
  const report = summary();
  await openSummary(() => Response.json(report));
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  await tick(5000);
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  expect(screen.queryByText(/연장/)).toBeNull();
});
it("운영 정보 접근만 거부되면 기존 수치를 지우고 주방 작업은 유지한다", async () => {
  let allowed = true;
  await openSummary(() =>
    allowed ? Response.json(summary()) : new Response(null, { status: 403 }),
  );
  allowed = false;
  await tick(5000);
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  expect(screen.getByRole("button", { name: "조리 시작" })).toBeEnabled();
});
it("운영 조회 중 기기 인증이 거부되면 잠근다", async () => {
  await openSummary(() => new Response(null, { status: 401 }));
  expect(screen.getByText("기기 인증을 다시 확인해 주세요.")).toBeVisible();
  expect(screen.queryByText("42번")).toBeNull();
});
it("오프라인 전환 중 도착한 응답은 폐기하고 다시 연결하면 제안을 끈 상태로 조회한다", async () => {
  let deliver: ((response: Response) => void) | undefined;
  await openSummary(
    () =>
      new Promise<Response>((resolve) => {
        deliver = resolve;
      }),
  );
  act(() => {
    window.dispatchEvent(new Event("offline"));
  });
  deliver?.(Response.json(summary()));
  await tick(0);
  expect(screen.queryByText("치즈 (g)")).toBeNull();
  act(() => {
    window.dispatchEvent(new Event("online"));
  });
  deliver?.(Response.json(summary()));
  await tick(0);
  expect(screen.getByText("치즈 (g)")).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "혼잡 제안" })).not.toBeChecked();
});

it("오늘 확인할 주문의 통지 상태와 판수, 폐기 검토와 누락을 분리한다", async () => {
  const { get } = await openSummary();
  expect(screen.getByText("직원 완료 미확인 2건 · 3판")).toBeVisible();
  expect(screen.getByText("포장 대기 추정 3판")).toBeVisible();
  for (const [number, status] of [
    [43, "통지 대기"],
    [44, "통지 완료"],
    [45, "폐기 검토"],
    [46, "집계 누락"],
  ]) {
    expect(screen.getByText(number + "번").closest("tr")).toHaveTextContent(String(status));
  }
  expect(get.mock.calls.every(([, opts]) => (opts.method ?? "GET") === "GET")).toBe(true);
});
it("재연결 직전 응답은 폐기하고 새 조회 전엔 혼잡 제안을 허용하지 않는다", async () => {
  let next = false;
  const { socket } = await openSummary(() =>
    next ? new Promise<Response>(() => {}) : Response.json(summary()),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  next = true;
  act(() => {
    socket.dispatchEvent(new CloseEvent("close", { code: 1006 }));
  });
  await tick(3500);
  expect(screen.queryByRole("checkbox", { name: "혼잡 제안" })).toBeNull();
  expect(screen.queryByText(/연장/)).toBeNull();
});

it("기기 시계가 서버보다 2초 앞서도 연속 관측과 실제 활성 시간 10분을 대조한다", async () => {
  await openSummary(() =>
    Response.json({ ...summary(), observed_at: new Date(Date.now() - 2000).toISOString() }),
  );
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  await tick(600000);
  expect(screen.getByText(/일시 중지/)).toBeVisible();
});

function shiftWith(pies: number) {
  return Response.json({
    ...summary(),
    load: {
      waiting: pies,
      oven: 0,
      packing: 0,
      level: pies < 3 ? "light" : pies < 6 ? "normal" : "busy",
      longest_seconds: 10,
    },
    checks: [],
    missing: 0,
    review: 0,
  });
}

it("거절 뒤 10분 동안 같은 제안을 숨기고 10판에 도달하면 한 번 더 표시한다", async () => {
  let pies = 6;
  await openSummary(() => shiftWith(pies));
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  expect(screen.getByText(/5분 연장/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "제안 닫기" }));
  pies = 9;
  await tick(5000);
  expect(screen.queryByText(/연장/)).toBeNull();
  pies = 10;
  await tick(5000);
  expect(screen.getByText(/10분 연장/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "제안 닫기" }));
  pies = 8;
  await tick(5000);
  pies = 11;
  await tick(5000);
  expect(screen.queryByText(/연장/)).toBeNull();
  pies = 4;
  await tick(5000);
  pies = 12;
  await tick(585000);
  expect(screen.getByText(/15분 연장/)).toBeVisible();
  expect(screen.getByText(/일시 중지/)).toBeVisible();
});

it("실제 접수 중단을 표시한 뒤 3판 이하가 연속 5분이어야 재개를 제안한다", async () => {
  let pies = 3;
  const { get } = await openSummary(() => shiftWith(pies));
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  await tick(300000);
  expect(screen.queryByText(/재개/)).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "접수를 직접 중지했어요" }));
  await tick(295000);
  expect(screen.queryByText(/재개/)).toBeNull();
  pies = 4;
  await tick(5000);
  pies = 3;
  await tick(300000);
  expect(screen.queryByText(/재개/)).toBeNull();
  await tick(5000);
  expect(screen.getByText(/접수 재개/)).toBeVisible();
  fireEvent.click(screen.getByRole("checkbox", { name: "접수를 직접 중지했어요" }));
  expect(screen.queryByText(/재개/)).toBeNull();
  expect(get.mock.calls.every(([, opts]) => (opts.method ?? "GET") === "GET")).toBe(true);
});

it("거절 뒤 판수가 10판 경계를 오가도 다시 한 번만 제안한다", async () => {
  let pies = 6;
  await openSummary(() => shiftWith(pies));
  fireEvent.click(screen.getByRole("checkbox", { name: "혼잡 제안" }));
  fireEvent.click(screen.getByRole("button", { name: "제안 닫기" }));
  pies = 10;
  await tick(5000);
  expect(screen.getByText(/10분 연장/)).toBeVisible();
  pies = 8;
  await tick(5000);
  pies = 10;
  await tick(5000);
  expect(screen.queryByText(/연장/)).toBeNull();
});

const report = {
  store: grant.store,
  session: grant.session,
  day: "2026-12-28",
  expected: 1200,
  wasted: 40,
  generation: 1,
};

it("점주가 마감 실사에서 예약 포함 예상과 실측을 대조한다. 실측은 전송하지 않는다", async () => {
  const { get } = launch(grant, 204, true, undefined, () => [{ ...stock, count: report }]);
  fireEvent.click(await screen.findByRole("button", { name: "마감 실사" }));
  expect(screen.getByText("1,200 g")).toBeVisible();
  expect(screen.getByText("40 g")).toBeVisible();
  const input = screen.getByLabelText("도우 실측량 (g)");
  fireEvent.change(input, { target: { value: "1195" } });
  expect(screen.getByText("−5 g")).toBeVisible();
  fireEvent.change(input, { target: { value: "0" } });
  expect(screen.getByText("−1,200 g")).toBeVisible();
  fireEvent.change(input, { target: { value: "1.2" } });
  expect(screen.queryByText("−1,200 g")).toBeNull();
  expect(screen.getByText("0 이상 정수")).toBeVisible();
  expect(get.mock.calls.every(([, init]) => !init.body)).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "실사 닫기" }));
  fireEvent.click(screen.getByRole("button", { name: "마감 실사" }));
  expect(screen.getByLabelText("도우 실측량 (g)")).toHaveValue("");
  act(() => window.dispatchEvent(new Event("pagehide")));
  expect(screen.queryByLabelText("도우 실측량 (g)")).toBeNull();
});

it.each([
  { ...report, store: crypto.randomUUID() },
  { ...report, session: crypto.randomUUID() },
  { ...report, expected: 785 },
  { ...report, wasted: -1 },
  { ...report, day: "2026-02-31" },
])("다른 매장·세션 또는 잘못된 마감 근거를 표시하지 않는다", async (count) => {
  launch(grant, 204, true, undefined, () => [{ ...stock, count }]);
  await screen.findByText("재고를 확인할 수 없어요.");
  expect(screen.queryByRole("button", { name: "마감 실사" })).toBeNull();
});
