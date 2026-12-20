import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi, afterEach } from "vitest";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { PracticeContext } from "../shared/practice";
import { ReceiptPreview } from "./ReceiptPreview";
import { PracticePrinter, receiptFor, printerFor } from "./practiceReceipt";

async function sale() {
  const mock = createMockServer();
  mock.loadDemoOrders();
  const mockFetch = vi.spyOn(mock, "fetch");
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const page = await api.listOrders();
  const order = await api.getOrder(page.items[0]!.id);
  mockFetch.mockClear();
  return { api, mock, page, order, mockFetch };
}

afterEach(() => vi.restoreAllMocks());

it("prints only the allowed kitchen and customer fields", async () => {
  const { order } = await sale();
  const privateOrder = {
    ...order,
    store_request: "private note",
    rider_request: "private rider",
    contact: {
      ...order.contact!,
      customer_name: "private name",
      phone: "private phone",
      address: "private address",
      address_detail: "private unit",
    },
  };
  const kitchen = receiptFor(privateOrder, "주방용");
  const customer = receiptFor(privateOrder, "고객용");
  expect(JSON.stringify([kitchen, customer])).not.toContain("private");
  expect(kitchen.lines.join(" ")).not.toMatch(/\d원/);
  expect(kitchen.lines.join(" ")).toContain(order.items[0]!.name);
  expect(customer.lines.join(" ")).toContain("합계");
  expect(customer.lines.join(" ")).toContain(order.total.amount.toLocaleString("ko-KR"));
});

it("ties retries to the original, target and version, retaining a read-only trail after stop", async () => {
  const { order } = await sale();
  const paper = receiptFor(order, "주방용");
  const p = new PracticePrinter("A", "owner");
  expect(p.issue(paper, "k", "missing")).toBeNull();
  const first = p.issue(paper, "k", null)!;
  expect(first).toMatchObject({
    sequence: 1,
    original: null,
    store: "A",
    actor: "owner",
    key: "k",
    version: order.version,
  });
  expect(p.issue(paper, "k", null)).toEqual(first);
  expect(p.issue(paper, "other", null)).toBeNull();
  expect(p.issue({ ...paper, lines: ["changed"] }, "k", null)).toBeNull();
  expect(p.issue({ ...paper, lines: ["changed"] }, "retry", first.id)).toBeNull();
  expect(p.issue({ ...paper, version: order.version + 1 }, "k", null)).toBeNull();
  expect(p.issue({ ...paper, version: order.version + 1 }, "v2", null)?.sequence).toBe(1);
  const customer = receiptFor(order, "고객용");
  expect(p.issue(customer, "k", null)).toBeNull();
  expect(p.issue(customer, "wrong", first.id)).toBeNull();
  const second = p.issue(paper, "again", first.id)!;
  expect(p.issue(paper, "again", first.id)).toEqual(second);
  expect(p.issue(paper, "nested", second.id)).toBeNull();
  expect(second).toMatchObject({ sequence: 2, original: first.id });
  p.stop();
  expect(p.issue(paper, "more", first.id)).toBeNull();
  expect(p.history(paper)).toEqual([first, second]);
});

it.each([
  ["B", "owner"],
  ["A", "staff"],
  ["A", "owner"],
])("isolates session %s %s", async (store, actor) => {
  const { order } = await sale();
  const paper = receiptFor(order, "고객용");
  const left = new PracticePrinter("A", "owner");
  const right = new PracticePrinter(store, actor);
  const first = left.issue(paper, "k", null)!;
  expect(right.history(paper)).toEqual([]);
  expect(right.issue(paper, "again", first.id)).toBeNull();
  expect(right.issue(paper, "k", null)?.id).not.toBe(first.id);
  expect(right.issue(paper, "again", first.id)).toBeNull();
  expect(left.history(paper)).toEqual([first]);
});

it("reopens without printing and requires confirmation for each extra copy, with no payment, device or sale", async () => {
  const { order, mock, api, page, mockFetch } = await sale();
  const user = userEvent.setup();
  const fetch = vi.spyOn(window, "fetch");
  const browserPrint = vi.spyOn(window, "print").mockImplementation(() => {});
  const payment = vi.spyOn(api, "recordPayment");

  function open() {
    return render(
      <PracticeContext.Provider value={mock}>
        <ReceiptPreview order={order} close={() => {}} />
      </PracticeContext.Provider>,
    );
  }
  const dialog = open();
  await user.dblClick(screen.getByRole("button", { name: "연습 발급" }));
  expect(printerFor(mock).history(receiptFor(order, "주방용"))).toHaveLength(1);
  dialog.unmount();
  open();
  expect(screen.getByText(/주방용 · 발급 1회/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "재발급" }));
  await user.dblClick(screen.getByRole("button", { name: "재발급 확인" }));
  expect(screen.getByText(/주방용 · 발급 2회/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "고객용" }));
  expect(screen.getByText(/고객용 · 발급 0회/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "연습 발급" }));
  await user.click(screen.getByRole("button", { name: "배달용" }));
  expect(screen.queryByText("재발급")).toBeNull();
  expect(screen.queryByText("연습 발급")).toBeNull();
  for (const spy of [fetch, browserPrint, payment, mockFetch]) expect(spy).not.toHaveBeenCalled();
  expect(await api.listOrders()).toEqual(page);
  expect(await api.getOrder(order.id)).toEqual(order);
});

it("does not offer printing without the practice provider", async () => {
  const { order } = await sale();
  render(<ReceiptPreview order={order} close={() => {}} />);
  expect(screen.queryByRole("button", { name: "연습 발급" })).toBeNull();
});

it("resets displayed history and confirmation when the practice host changes", async () => {
  const { order, mock } = await sale();
  const user = userEvent.setup();
  const display = (host: typeof mock) => (
    <PracticeContext.Provider value={host}>
      <ReceiptPreview order={order} close={() => {}} />
    </PracticeContext.Provider>
  );
  const view = render(display(mock));
  await user.click(screen.getByRole("button", { name: "연습 발급" }));
  await user.click(screen.getByRole("button", { name: "재발급" }));
  view.rerender(display(createMockServer()));
  expect(screen.queryByText(/주방용 · 발급 1회/)).toBeNull();
  expect(screen.getByRole("button", { name: "연습 발급" })).toBeVisible();
});
