// @vitest-environment-options { "url": "https://store.invalid/" }
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, it, expect, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { RegisteredOrder } from "./RegisteredOrder";
const session = crypto.randomUUID(),
  store = crypto.randomUUID(),
  ref = crypto.randomUUID();
const reservation = {
  store,
  ref,
  version: 1,
  at: "2027-02-10T05:30:00Z",
  day: "2027-02-10",
  due: "2027-02-10T05:00:00Z",
  released: true,
};
async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
afterEach(() => vi.useRealTimers());
async function open() {
  vi.useFakeTimers({ now: Date.parse(reservation.due) });
  const logout = new AbortController();
  const data = {
    store,
    more: false,
    items: [{ number: 42, cancelled: false, reservation: { ...reservation } }],
  };
  const fetch = vi.fn(async (_url: string, _options?: RequestInit) =>
    Response.json({ ...data, observed_at: new Date().toISOString() }),
  );
  const api = createApiClient({
    local: true,
    baseUrl: "",
    storeId: store,
    token: "test",
    fetch,
    registered: {
      session,
      logout: logout.signal,
      expiresAt: Date.now() + 3600000,
      showReminders: true,
      preparationMinutes: 12,
    },
  });
  render(<RegisteredOrder desk={api.desk!} />);
  await tick(0);
  fireEvent.click(screen.getByRole("button", { name: /예약 알림/ }));
  await tick(0);
  return { logout, fetch, data };
}
it("예약 개정별 최초·재알림·긴급 표시와 제조 제안을 구분하고 실제 처리는 하지 않는다", async () => {
  const { logout, fetch, data } = await open();
  expect(screen.getByText("최초 알림")).toBeVisible();
  expect(screen.queryByText(/제조 시작 검토/)).toBeNull();
  await tick(15 * 60000);
  expect(screen.getByText("재알림")).toBeVisible();
  await tick(3 * 60000);
  expect(screen.getByText(/제조 시작 검토/)).toBeVisible();
  await tick(7 * 60000);
  expect(screen.getByText("긴급")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "42번 알림 확인" }));
  expect(screen.queryByText("긴급")).toBeNull();
  expect(screen.getByText(/제조 시작 검토/)).toBeVisible();
  data.items[0]!.reservation.version++;
  await tick(15000);
  expect(screen.getByText("긴급")).toBeVisible();
  data.items.length = 0;
  await tick(15000);
  expect(screen.queryByText("긴급")).toBeNull();
  expect(
    fetch.mock.calls.every(
      ([url, opts]) => url.endsWith("/desk/reminders") && opts?.method === "GET",
    ),
  ).toBe(true);
  act(() => logout.abort());
  expect(screen.queryByText(/예약 알림/)).toBeNull();
});
it("개별 알림을 앞당겨 울리지 않고 다른 매장이나 취소된 예약은 표시하지 않는다", async () => {
  const { data } = await open();
  data.items[0]!.reservation.due = "2027-02-10T05:28:00Z";
  await tick(15 * 60000);
  expect(screen.queryByText("재알림")).toBeNull();
  data.items[0]!.reservation.due = reservation.due;
  data.items[0]!.cancelled = true;
  await tick(15000);
  expect(screen.getByText(/알림을 확인할 수 없습니다/)).toBeVisible();
  data.items[0]!.cancelled = false;
  data.items[0]!.reservation.store = crypto.randomUUID();
  await tick(15000);
  expect(screen.queryByText("재알림")).toBeNull();
});

it("개별 재알림 시각을 변경하고 연결 중단 시 표시를 즉시 지운다", async () => {
  const { fetch } = await open();
  fireEvent.click(screen.getByText("재알림 시각 설정"));
  fireEvent.change(screen.getByLabelText("재알림 기준"), { target: { value: "10" } });
  await tick(15 * 60000);
  expect(screen.getByText("최초 알림")).toBeVisible();
  await tick(5 * 60000);
  expect(screen.getByText("재알림")).toBeVisible();
  fetch.mockImplementationOnce(() => new Promise(() => {}));
  await tick(30000);
  expect(screen.getByText(/알림을 확인할 수 없습니다/)).toBeVisible();
  expect(screen.queryByText("최초 알림")).toBeNull();
});

it("기기 시계가 1초 느려도 서버 기준으로 최신 알림을 표시한다", async () => {
  const { fetch, data } = await open();
  fetch.mockImplementationOnce(async () =>
    Response.json({ ...data, observed_at: new Date(Date.now() + 1000).toISOString() }),
  );
  await tick(15000);
  expect(screen.getByText("최초 알림")).toBeVisible();
});
