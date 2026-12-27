import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { ApiError, type ApiClient, createApiClient, NetworkError } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import type { Order } from "../shared/api/types";
import { OrderListScreen } from "./OrderListScreen";
import { receivePayment } from "./payment";

const simple = seed.menu_items.find((m) => m.option_group_ids.length === 0)!;
const user = userEvent.setup();
let api: ApiClient;
let a: Order;
let b: Order;

beforeEach(async () => {
  api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const items = [{ menu_item_id: simple.id, quantity: 1 }];
  a = await api.getOrder((await api.createOrder({ items }, "order-a")).id);
  b = await api.getOrder((await api.createOrder({ items }, "order-b")).id);
});

const show = () =>
  render(
    <ApiProvider value={api}>
      <OrderListScreen />
    </ApiProvider>,
  );

async function open(order: Order) {
  const close = screen.queryByRole("button", { name: "주문 상세 닫기" });
  if (close) {
    await waitFor(() => expect(close).toBeEnabled());
    await user.click(close);
  }
  await screen.findByRole("row", { name: new RegExp("^" + order.order_no + " ") });
  const rows = await screen.findAllByRole("row");
  const no = String(order.order_no);
  await user.click(rows.find((r) => r.querySelector(".otable__turn")?.textContent === no)!);
  await screen.findByText(`#${no}`);
}

/** 수금 요청이 시작될 때까지 기다린다. 완료는 각 시험의 성공·실패 화면으로 확인한다. */
async function pay(method: "카드" | "현금", spy: { mock: { calls: unknown[] } }) {
  const before = spy.mock.calls.length;
  await user.click(await screen.findByRole("button", { name: `${method} 받음` }));
  await user.click(await screen.findByRole("button", { name: /수금 확정/ }));
  await waitFor(() => expect(spy.mock.calls.length).toBe(before + 1));
}

const lost = () => new NetworkError(new Error("응답 유실"));

it("다른 주문을 수금하고 돌아와도 결과를 모르는 수금은 처음 키로 다시 보낸다", async () => {
  const spy = vi.spyOn(api, "recordPayment");
  spy.mockRejectedValueOnce(lost()).mockRejectedValueOnce(lost());
  show();
  await open(a);
  await pay("카드", spy);
  await open(b);
  await pay("카드", spy);
  await open(a);
  await pay("카드", spy);
  const [first, other, retry] = spy.mock.calls;
  expect(retry).toEqual(first);
  expect(first![0]).toBe(a.id);
  expect(other![0]).toBe(b.id);
  expect(other![2]).not.toBe(first![2]);
});

it("같은 금액이어도 다른 주문 개정을 확인했다면 새 키를 쓴다", async () => {
  const spy = vi.spyOn(api, "recordPayment").mockRejectedValueOnce(lost());
  const screenA = show();
  await open(a);
  await pay("카드", spy);
  screenA.unmount();

  await api.updateOrder(a.id, a.version, { memo: "새 개정" });
  show();
  await open(a);
  await pay("카드", spy);
  expect(spy.mock.calls[1]![2]).not.toBe(spy.mock.calls[0]![2]);
  expect(spy.mock.calls[1]![3]).toEqual({ version: a.version + 1, total: a.total });
});

it("결제 수단을 바꾸면 새 요청이므로 새 키를 쓴다", async () => {
  const spy = vi.spyOn(api, "recordPayment");
  for (let i = 0; i < 3; i++) spy.mockRejectedValueOnce(lost());
  show();
  for (const method of ["카드", "현금", "카드"] as const) {
    await open(a);
    await pay(method, spy);
    await open(b);
  }
  // 현금으로 바뀌었을 수 있으니 처음 카드 응답을 재생하지 않고 다시 카드로 기록한다.
  expect(new Set(spy.mock.calls.map((call) => call[2])).size).toBe(3);
});

it.each(["응답으로 성공 확인", "다시 조회해 성공 확인"])(
  "%s한 뒤 미수로 되돌린 주문은 새 키로 수금한다",
  async (how) => {
    const record = api.recordPayment;
    const spy = vi.spyOn(api, "recordPayment");
    if (how !== "응답으로 성공 확인") {
      spy.mockImplementationOnce(async (...args) => {
        await record(...args);
        throw lost();
      });
    }
    show();
    await open(a);
    await pay("카드", spy);
    if (how === "응답으로 성공 확인") {
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    } else {
      const receipt = within(await screen.findByRole("dialog", { name: "주문 상세" }));
      await receipt.findByText("받음");
      expect(receipt.queryByRole("button", { name: "카드 받음" })).toBeNull();
      expect(spy).toHaveBeenCalledTimes(1);
    }

    // 다른 단말이 미수로 되돌렸다.
    await record(
      a.id,
      { payment_method: "card", payment_status: "unpaid" },
      "other-terminal",
      await api.getOrder(a.id),
    );
    await open(b);
    await open(a);
    await pay("카드", spy);
    expect(spy.mock.calls[1]![2]).not.toBe(spy.mock.calls[0]![2]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect((await api.getOrder(a.id)).payment_status).toBe("paid");
  },
);

it("수금과 확인 조회 모두 실패하면 주문을 유지하고 조회만 재시도한다", async () => {
  const spy = vi.spyOn(api, "recordPayment").mockRejectedValueOnce(lost());
  show();
  await open(a);
  vi.spyOn(api, "getOrder").mockRejectedValueOnce(lost());
  await pay("현금", spy);
  const check = await screen.findByRole("button", { name: "수금 상태 다시 확인" });
  expect(screen.getByText("#1")).toBeVisible();
  expect(screen.queryByRole("button", { name: /현금 받음|수금 확정/ })).toBeNull();
  const row = screen.getByRole("row", { name: /^1 / });
  row.focus();
  await user.keyboard("{Enter}");
  await user.dblClick(row);
  expect(screen.queryByRole("dialog", { name: /주문 수정/ })).toBeNull();
  await user.click(check);
  await screen.findByText(/미수로 확인/);
  expect(spy).toHaveBeenCalledTimes(1);
  await pay("현금", spy);
  expect(spy.mock.calls[1]).toEqual(spy.mock.calls[0]);
});

it("주문 목록 응답과 표에 메모·요청 원문을 노출하지 않는다", async () => {
  const customer = await api.createCustomer({ phone: "01000000000", address: "예시동" }, "save");
  const created = await api.createOrder(
    {
      customer_id: customer.id,
      items: [{ menu_item_id: simple.id, quantity: 1 }],
      fulfillment_type: "delivery",
      contact: { phone: "01000000000", address: "예시동" },
      memo: "비공개메모",
      store_request: "비공개가게",
      rider_request: "비공개배달",
    },
    "private",
  );
  const order = await api.getOrder(created.id);
  const recent = (await api.getCustomer(order.customer_id!)).recent_orders;
  expect(recent).toMatchObject([{ id: order.id, has_note: true }]);
  expect(JSON.stringify(recent)).not.toContain("비공개");
  expect(JSON.stringify(await api.listOrders({}))).not.toContain("비공개");
  show();
  await screen.findByText("메모 있음");
  expect(screen.queryByText(/비공개/)).toBeNull();
  await open(order);
  expect(screen.queryByText(/비공개/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "요청사항 보기" }));
  await screen.findByText("비공개메모");
  await user.click(screen.getByRole("button", { name: "출력 보기" }));
  const preview = await screen.findByRole("dialog", { name: "출력 미리보기" });
  expect(preview).not.toHaveTextContent(/비공개|예시동|010/);
  await user.keyboard("{Escape}");
  await user.click(screen.getByRole("button", { name: "주문 상세 닫기" }));
  await open(order);
  expect(screen.queryByText(/비공개/)).toBeNull();
});

it("수금 권한 거절은 상세에 사유를 표시하고 요청을 반복하지 않는다", async () => {
  const spy = vi.spyOn(api, "recordPayment").mockRejectedValueOnce(
    new ApiError({
      type: "about:blank",
      title: "권한 없음",
      detail: "수금 기록 권한이 없어요.",
      status: 403,
      code: "FORBIDDEN",
      correlation_id: "test",
    }),
  );
  show();
  await open(a);
  const get = vi.spyOn(api, "getOrder");
  await pay("카드", spy);
  await screen.findByText("수금 기록 권한이 없어요.");
  expect(screen.getByText("#1")).toBeVisible();
  expect(get).not.toHaveBeenCalled();
  expect(spy).toHaveBeenCalledTimes(1);
});

function deferOrder() {
  let resolve!: (order: Order) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<Order>((ok, fail) => {
    resolve = ok;
    reject = fail;
  });
  return { promise, resolve, reject };
}

it.each(["Enter", "더블클릭"])(
  "수금 확인 중 다른 주문에 %s 이벤트가 와도 확인 대상을 유지한다",
  async (key) => {
    const spy = vi.spyOn(api, "recordPayment").mockRejectedValueOnce(lost());
    show();
    await open(a);
    const pending = deferOrder();
    vi.spyOn(api, "getOrder").mockReturnValueOnce(pending.promise);
    await pay("현금", spy);
    await screen.findByText(/수금 상태를 확인하고/);
    const row = screen.getByRole("row", { name: /^2 / });
    // 목록의 inert와 별개로 이벤트가 도착해도 수금 대상이 바뀌지 않아야 한다.
    if (key === "Enter") fireEvent.keyDown(row, { key });
    else fireEvent.doubleClick(row);
    pending.reject(lost());
    await screen.findByRole("button", { name: "수금 상태 다시 확인" });
    expect(screen.getByText("#1")).toBeVisible();
    expect(screen.queryByRole("dialog", { name: /주문 수정/ })).toBeNull();
    expect(screen.getByRole("button", { name: "주문 수정" })).toBeDisabled();
  },
);

it("상세 조회가 끝나야 Enter로 수정하고, 수금 확인 대기 중에는 수정하지 않는다", async () => {
  show();
  const row = await screen.findByRole("row", { name: /^1 / });
  const pending = deferOrder();
  vi.spyOn(api, "getOrder").mockReturnValueOnce(pending.promise);
  row.focus();
  await user.keyboard("{Enter}");
  expect(screen.queryByRole("dialog", { name: /주문 수정/ })).toBeNull();
  pending.resolve(a);
  await screen.findByRole("dialog", { name: "#1 주문 수정" });
  await user.click(screen.getByRole("button", { name: "수정 취소" }));
  await user.click(await screen.findByRole("button", { name: "현금 받음" }));
  await user.dblClick(row);
  expect(screen.queryByRole("dialog", { name: /주문 수정/ })).toBeNull();
  expect(screen.getByRole("button", { name: /수금 확정/ })).toBeEnabled();
});

it("14,000원 수금 대기 중 다른 창에서 16,000원으로 바꾸면 최신 금액을 다시 확인한다", async () => {
  const item = (amount: number) =>
    seed.menu_items.find((i) => !i.option_group_ids.length && i.price.amount === amount)!;
  const created = await api.createOrder(
    { items: [{ menu_item_id: item(7000).id, quantity: 2 }] },
    "two-items",
  );
  const order = await api.getOrder(created.id);
  const spy = vi.spyOn(api, "recordPayment");
  show();
  await open(order);
  await user.click(await screen.findByRole("button", { name: "현금 받음" }));
  const confirm = await screen.findByRole("button", { name: /14,000.*수금 확정/ });
  await api.updateOrder(order.id, order.version, {
    items: [{ menu_item_id: item(8000).id, quantity: 2 }],
    expected_total: 16000,
  });
  await user.click(confirm);
  await waitFor(() => expect(spy).toHaveBeenCalledTimes(1));
  await expect(spy.mock.results[0]!.value).rejects.toMatchObject({ problem: { status: 412 } });
  await expect(api.getOrder(order.id)).resolves.toMatchObject({
    payment_status: "unpaid",
    version: 2,
    total: { amount: 16000 },
  });
  await screen.findByText(/미수로 확인/);
  expect(screen.queryByRole("button", { name: /수금 확정/ })).toBeNull();
  await user.click(screen.getByRole("button", { name: "현금 받음" }));
  await user.click(screen.getByRole("button", { name: /16,000.*수금 확정/ }));
  await waitFor(() => expect(spy).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(spy.mock.calls[1]![2]).not.toBe(spy.mock.calls[0]![2]);
  await expect(api.getOrder(order.id)).resolves.toMatchObject({
    payment_status: "paid",
    version: 3,
    total: { amount: 16000 },
  });
});

it("수금 성공 응답을 잃고 같은 표시값으로 재시도하면 처음 결과만 재생한다", async () => {
  const record = api.recordPayment;
  const spy = vi.spyOn(api, "recordPayment").mockImplementationOnce(async (...args) => {
    await record(...args);
    throw lost();
  });
  await expect(receivePayment(api, a, "cash")).rejects.toBeInstanceOf(NetworkError);
  const first = await api.getOrder(a.id);
  expect(first).toMatchObject({ payment_status: "paid", version: 2 });
  await expect(receivePayment(api, a, "cash")).resolves.toMatchObject({
    version: 2,
    paid_at: first.paid_at,
  });
  expect(spy.mock.calls[0]).toEqual(spy.mock.calls[1]);
  expect(await api.getOrder(a.id)).toEqual(first);
});

it("연습 전용 조건과 수금 요청은 로컬 Core로 전송하지 않는다", async () => {
  const transport = vi.fn(createMockServer().fetch);
  const local = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: transport,
    local: true,
  });
  await expect(receivePayment(local, a, "cash")).rejects.toThrow(/가상 매장/);
  expect(transport).not.toHaveBeenCalled();
});
