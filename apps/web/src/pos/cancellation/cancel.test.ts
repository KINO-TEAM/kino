import { it, expect } from "vitest";
import { createMockServer, MOCK_STORE_ID } from "../../shared/api/mock/server";
import { createApiClient } from "../../shared/api/client";
import { defaults, xml } from "../ledger/model";
it("개정 충돌과 중복 취소, 취소 후 수정·수금을 막고 원본을 보존한다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const page = await api.listOrders();
  const { id } = page.items.find((o) => o.payment_status === "unpaid")!;
  const paid = await api.getOrder(page.items.find((o) => o.payment_status === "paid")!.id);
  expect(() => mock.cancellation.cancel(paid.id, paid.version, "중복", true)).toThrow();
  const original = await api.getOrder(id);
  await api.updateOrder(id, original.version, { memo: "변경" });
  const current = await api.getOrder(id);
  const cancel = (version = current.version, reason = "중복") =>
    mock.cancellation.cancel(id, version, reason, true);
  expect(() => cancel(original.version)).toThrow();
  expect(() => cancel(undefined, " ")).toThrow();
  expect(() => mock.cancellation.cancel(id, current.version, "중복", false)).toThrow();
  const customer = await api.getCustomer(current.customer_id!);
  cancel();
  const history = await api.listOrders({ customer_id: customer.id });
  expect(history.items.some((o) => o.id === id)).toBe(true);
  const detail = await api.getCustomer(customer.id);
  expect(detail.recent_orders.some((o) => o.id === id)).toBe(true);
  expect(detail.unpaid_total.amount).toBe(customer.unpaid_total.amount - current.total.amount);
  expect(detail.total_spent.amount).toBe(customer.total_spent.amount - current.total.amount);
  expect(() => cancel()).toThrow();
  const after = await api.getOrder(id);
  expect(after.version).toBe(current.version + 1);
  expect(mock.cancellation.get(id)?.history).toEqual([original, current, after]);
  await expect(api.updateOrder(id, after.version, { memo: "수정" })).rejects.toThrow();
  await expect(
    api.recordPayment(
      id,
      { payment_method: "cash", payment_status: "paid" },
      crypto.randomUUID(),
      after,
    ),
  ).rejects.toThrow();
  const active = await api.listOrders();
  expect(active.summary.total.amount).toBe(page.summary.total.amount - current.total.amount);
  expect(active.items.some((o) => o.id === id)).toBe(false);
  const rows = mock.ledger({
    ...defaults,
    start: page.business_date,
    end: page.business_date,
    status: "cancelled",
  }).items;
  expect(rows.map((o) => o.id)).toEqual([id]);
  const file = xml(rows, mock.cancellation);
  expect(file).toContain(">취소<");
  expect(file).toContain(">합계 제외<");
  expect(file).not.toContain(">미수<");
  expect(
    mock
      .ledger({
        ...defaults,
        start: page.business_date,
        end: page.business_date,
        payment_status: "unpaid",
      })
      .items.some((o) => o.id === id),
  ).toBe(false);
  mock.clearOrders();
  expect(mock.cancellation.get(id)).toBeUndefined();
});
