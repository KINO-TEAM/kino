// @vitest-environment-options { "url": "https://store.invalid/" }
import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { RegisteredOrder } from "./RegisteredOrder";

const store = crypto.randomUUID(),
  session = crypto.randomUUID(),
  order = crypto.randomUUID();
const empty = { store, order, cancelled: false, reservation: null };
const booked = {
  store,
  ref: order,
  version: 1,
  at: "2027-01-11T15:30:00Z",
  day: "2027-01-11",
  due: "2027-01-11T15:00:00Z",
  released: false,
};
function start(...results: unknown[]) {
  const end = new AbortController();
  const fetch = vi.fn(async (_url: string, _opts?: RequestInit) =>
    Response.json(results.shift() ?? null),
  );
  const api = createApiClient({
    baseUrl: "",
    local: true,
    storeId: store,
    token: "test",
    fetch,
    registered: {
      session,
      showEvidence: true,
      showSlips: true,
      showTrail: true,
      logout: end.signal,
      expiresAt: Date.now() + 100000,
    },
  });
  render(
    <>
      <RegisteredOrder desk={api.desk!} order={order} number={42} />
      <RegisteredOrder desk={api.desk!} />
    </>,
  );
  return { end, fetch };
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
it("예약 개정을 사용해 KST 일정을 저장하고 다시 읽는다", async () => {
  const { fetch } = start(empty, booked, { ...empty, reservation: booked });
  click("예약 관리");
  const at = await screen.findByLabelText("예약 시각 (한국 시간)");
  fireEvent.change(at, { target: { value: "2027-01-12T00:30" } });
  click("예약 등록");
  expect(await screen.findByText(/영업일 2027-01-11/)).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(3);
  const [url, opts] = fetch.mock.calls[1]!;
  expect(url).toBe("/v1/stores/" + store + "/desk/orders/" + order + "/reservation");
  expect(opts).toMatchObject({
    credentials: "same-origin",
    method: "POST",
    redirect: "error",
    cache: "no-store",
  });
  const headers = new Headers(opts?.headers);
  expect(headers.get("X-Kino-Session")).toBe(session);
  expect(headers.get("Idempotency-Key")).toBeTruthy();
  expect(JSON.parse(String(opts?.body))).toEqual({
    at: "2027-01-12T00:30:00+09:00",
    minutes: 30,
    version: 0,
    cancel: false,
  });
});
it("예약 취소는 재확인하며 저장 결과가 불확실하면 조회만 허용한다", async () => {
  const { fetch } = start({ ...empty, reservation: booked }, null, {
    ...empty,
    reservation: { ...booked, version: 2, due: null },
  });
  click("예약 관리");
  await screen.findByText("예약 취소");
  click("예약 취소");
  expect(fetch).toHaveBeenCalledTimes(1);
  click("예약 취소 확정");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(JSON.parse(String(fetch.mock.calls[1]?.[1]?.body))).toMatchObject({
    cancel: true,
    version: 1,
  });
  click("다시 조회");
  expect(await screen.findByText("취소된 예약입니다.")).toBeVisible();
  expect(screen.queryByText("예약 등록")).toBeNull();
});
it("타 매장 예약은 노출하지 않는다", async () => {
  start({ ...empty, store: crypto.randomUUID() });
  click("예약 관리");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("예약 등록")).toBeNull();
});
it("재출력 상태와 원본 회차를 표시하고 로그아웃하면 지운다", async () => {
  const id = crypto.randomUUID();
  const row = {
    id,
    original_id: id,
    kind: "kitchen",
    action: "original",
    status: "unknown",
    version: 1,
    attempt: 1,
  };
  const { end } = start({
    store,
    order,
    entries: [
      row,
      {
        ...row,
        id: crypto.randomUUID(),
        attempt: 2,
        action: "reprint",
        status: "failed",
        device_status: "held",
      },
    ],
  });
  click("전표 이력");
  expect(await screen.findByText("재출력 · 원본 1회차")).toBeVisible();
  expect(screen.getByText("실패")).toBeVisible();
  expect(screen.getByText("기기 결과")).toBeVisible();
  expect(screen.getByText("보류")).toBeVisible();
  expect(screen.getByText("조회 불가")).toBeVisible();
  act(() => end.abort());
  expect(screen.queryByText("실패")).toBeNull();
});

it("알림 대기는 선택 시 최신 개정을 읽고 돌아오면 목록을 갱신한다", async () => {
  const { fetch } = start(
    { store, more: false, items: [{ number: 42, cancelled: false, reservation: booked }] },
    { ...empty, reservation: { ...booked, version: 2 } },
    { store, more: false, items: [] },
  );
  click("예약 대기");
  fireEvent.click(await screen.findByRole("button", { name: "42번 예약" }));
  expect(await screen.findByText(/예약 개정 2/)).toBeVisible();
  expect(fetch.mock.calls[0]![0]).toBe("/v1/stores/" + store + "/desk/reservations");
  click("목록으로");
  expect(await screen.findByText("알림 등록을 기다리는 예약이 없습니다.")).toBeVisible();
});

it("호스트가 이력 조회를 연결하지 않았으면 예약만 표시하고 변경 조회도 차단한다", async () => {
  const fetch = vi.fn();
  const api = createApiClient({
    baseUrl: "",
    local: true,
    storeId: store,
    token: "test",
    fetch,
    registered: { session, logout: new AbortController().signal, expiresAt: Date.now() + 100000 },
  });
  render(<RegisteredOrder desk={api.desk!} order={order} number={42} />);
  expect(screen.queryByText("전표 이력")).toBeNull();
  expect(screen.queryByText("변경 이력")).toBeNull();
  expect(screen.getByText("예약 관리")).toBeVisible();
  await expect(api.desk!.trail(order, new AbortController().signal)).rejects.toThrow();
  expect(fetch).not.toHaveBeenCalled();
});

const evidence = {
  store,
  order,
  version: 2,
  order_day: "2027-01-11",
  total: 20000,
  collection: "partial",
  collection_version: 4,
  outstanding: 10000,
  history: [
    { method: "cash", amount: 8000, collected: "2027-01-11", corrected: false, effective: false },
    { method: "cash", amount: 10000, collected: "2027-01-12", corrected: true, effective: true },
  ],
  ready: { version: 2, state: "unknown", attempts: 1 },
  reminder: { version: 3, state: "confirmed", received_at: null },
};
it("정정 전 수금은 이력에만 표시하고 통지 확인과 기기 수신을 분리한다", async () => {
  const { fetch } = start(evidence, { ...evidence, ready: { ...evidence.ready, state: "manual" } });
  click("수금·알림");
  expect(await screen.findByText("부분 수금")).toBeVisible();
  expect(screen.getByText("정정 전")).toBeVisible();
  expect(screen.getByText(/미수 잔액 10,000원/)).toBeVisible();
  expect(screen.getByText(/기기 수신 미확인/)).toBeVisible();
  expect(screen.getByText(/재전송하지 말고/)).toBeVisible();
  click("다시 조회");
  expect(await screen.findByText(/직접 대조/)).toBeVisible();
  expect(fetch.mock.calls.map(([, opts]) => opts?.method)).toEqual(["GET", "GET"]);
});
it.each([
  { order: crypto.randomUUID() },
  { outstanding: 8000 },
  { collection: "app_prepaid" },
  { ready: { version: 2, state: "unknown", attempts: 5 } },
])("타 주문·불일치 금액·부적합 통지는 숨긴다 %j", async (invalid) => {
  start({ ...evidence, ...invalid });
  click("수금·알림");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("부분 수금")).toBeNull();
});

const edited = {
  version: 2,
  at: "2027-01-11T16:00:00Z",
  action: "edit",
  before_total: 20000,
  after_total: 30000,
  before_quantity: 2,
  after_quantity: 3,
  staff_done: false,
  waste: null,
};
const reduced = {
  ...edited,
  version: 3,
  at: "2027-01-12T01:10:00+09:00",
  action: "partial_cancel",
  before_total: 30000,
  after_total: 10000,
  before_quantity: 3,
  after_quantity: 1,
  staff_done: false,
  waste: null,
};
const cancelled = {
  ...reduced,
  version: 4,
  at: "2027-01-12T01:15:00+09:00",
  action: "cancel",
  before_total: 10000,
  after_total: 0,
  before_quantity: 1,
  after_quantity: 0,
  staff_done: true,
  waste: true,
};
const trail = { store, order, version: 4, items: [edited, reduced, cancelled] };
it("승인 이력은 열 때만 읽고 변경 전후와 당시 선택을 개정 순서로 표시한다", async () => {
  const { fetch, end } = start(trail);
  expect(fetch).not.toHaveBeenCalled();
  click("변경 이력");
  expect(await screen.findByText("부분 취소")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
  const [url, options] = fetch.mock.calls[0]!;
  expect(url).toBe("/v1/stores/" + store + "/desk/orders/" + order + "/trail");
  expect(options).toMatchObject({
    method: "GET",
    cache: "no-store",
    redirect: "error",
    mode: "same-origin",
  });
  expect(new Headers(options?.headers).get("X-Kino-Session")).toBe(session);
  const rows = screen.getAllByRole("row");
  expect(rows[1]).toHaveTextContent("2027-01-12 01:00");
  expect(rows[1]).toHaveTextContent("20,000원 → 30,000원");
  expect(rows[2]).toHaveTextContent("3개 → 1개");
  expect(rows[2]).toHaveTextContent("폐기 선택 없음");
  expect(rows[3]).toHaveTextContent("전체 취소");
  expect(rows[3]).toHaveTextContent("폐기 선택 예");
  expect(screen.queryByText(/환불 완료|폐기 완료/)).toBeNull();
  act(() => end.abort());
  expect(screen.queryByText("부분 취소")).toBeNull();
});
it("초기 주문은 이력이 비어 있고 조회 실패 시 이전 내역을 지운다", async () => {
  start({ ...trail, version: 1, items: [] }, trail, null);
  click("변경 이력");
  expect(await screen.findByText("변경 이력이 없습니다.")).toBeVisible();
  click("다시 조회");
  expect(await screen.findByText("부분 취소")).toBeVisible();
  click("다시 조회");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("부분 취소")).toBeNull();
});
it.each([
  { order: crypto.randomUUID() },
  { store: crypto.randomUUID() },
  { version: 3 },
  { items: [edited, { ...reduced, version: 4 }, cancelled] },
  { items: [edited, { ...reduced, at: "2027-01-11T15:00:00Z" }, cancelled] },
  { items: [edited, { ...reduced, at: "2027-01-11T17:00:00" }, cancelled] },
  { items: [edited, { ...reduced, before_quantity: 4 }, cancelled] },
  { items: [edited, { ...reduced, before_total: 29999 }, cancelled] },
  { items: [edited, { ...reduced, after_quantity: 3 }, cancelled] },
  { items: [{ ...edited, before_total: 0.1 }, reduced, cancelled] },
  { items: [{ ...edited, waste: true }, reduced, cancelled] },
  { items: [edited, reduced, { ...cancelled, waste: null }] },
  { items: [edited, { ...reduced, staff_done: true, waste: false }, cancelled] },
  {
    items: [
      edited,
      { ...reduced, after_quantity: 2, after_total: 40000 },
      { ...cancelled, before_total: 40000, before_quantity: 2 },
    ],
  },
  { items: [edited, reduced, { ...cancelled, after_total: 1 }] },
  { items: [edited, reduced, { ...cancelled, after_quantity: 1 }] },
  { items: [edited, reduced, { ...cancelled, action: "edit" }] },
])("대상·순서·금액·수량·변경 근거가 맞지 않으면 전부 감춘다 %#", async (patch) => {
  start({ ...trail, ...patch });
  click("변경 이력");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("부분 취소")).toBeNull();
});
it("허용하지 않은 기기 결과 문자열을 화면에 보여주지 않는다", async () => {
  const id = crypto.randomUUID();
  start({
    store,
    order,
    entries: [
      {
        id,
        original_id: id,
        kind: "customer",
        action: "original",
        status: "printed",
        device_status: "device-detail",
        version: 1,
        attempt: 1,
      },
    ],
  });
  click("전표 이력");
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("device-detail")).toBeNull();
});
it("다른 조회 응답에 섞인 변경 이력을 표시하지 않는다", async () => {
  start({ ...empty, ...trail });
  click("예약 관리");
  expect(await screen.findByText("등록된 예약이 없습니다.")).toBeVisible();
  expect(screen.queryByText("부분 취소")).toBeNull();
});
it("직원 완료 뒤 정정과 폐기 미선택을 구분하며 금액이 같아도 개정을 표시한다", async () => {
  start({
    ...trail,
    version: 3,
    items: [
      { ...edited, after_total: 20000, staff_done: true },
      { ...cancelled, version: 3, before_quantity: 3, before_total: 20000, waste: false },
    ],
  });
  click("변경 이력");
  expect(await screen.findByText("20,000원 → 20,000원")).toBeVisible();
  expect(screen.getByText("폐기 선택 아니요")).toBeVisible();
  expect(screen.getByText("폐기 선택 없음")).toBeVisible();
});
