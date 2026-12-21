import { OrderScreen } from "../OrderScreen";
import { it, expect } from "vitest";
import { render, fireEvent, screen } from "@testing-library/react";
import { ApiProvider } from "../../shared/api/context";
import { PracticeContext } from "../../shared/practice";
import { createMockServer, MOCK_STORE_ID } from "../../shared/api/mock/server";
import { createApiClient } from "../../shared/api/client";
import { OrderListScreen } from "../OrderListScreen";

it("직접 입력과 점주 승인 후 별도 확인하고 장부에서 이력을 연다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const before = await api.listOrders();
  const { id, total } = before.items.find((o) => o.payment_status === "unpaid")!;
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <OrderListScreen today={before} toggleKitchen={() => {}} />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  await screen.findByRole("table");
  const tickets = () => document.querySelectorAll(".queue-items > button").length;
  expect(tickets()).toBe(before.items.length);
  const open = () =>
    fireEvent.click(document.getElementById("ledger-row-" + id)!.querySelector(".ledger-detail")!);
  open();
  fireEvent.click(await screen.findByRole("button", { name: "주문 취소" }));
  const approve = screen.getByText("점주 PIN 승인 모의").closest("button")!;
  expect(approve).toBeDisabled();
  fireEvent.change(screen.getByLabelText("취소 사유"), { target: { value: "직접 입력" } });
  fireEvent.change(screen.getByLabelText("취소 사유 직접 입력"), {
    target: { value: "합성 사유" },
  });
  fireEvent.click(approve);
  expect(mock.cancellation.has(id)).toBe(false);
  const footer = document.querySelector(".otable__sum")!;
  const amount = (value: number) => value.toLocaleString("ko-KR") + "원";
  expect(footer).toHaveTextContent(amount(before.summary.total.amount));
  fireEvent.click(screen.getByText(/주문 취소 확정/));
  // 재조회 응답을 기다리기 전에도 취소 표시와 집계가 일치해야 한다.
  expect(footer).toHaveTextContent("합계 (취소 제외)");
  expect(footer).toHaveTextContent(amount(before.summary.total.amount - total.amount));
  expect(footer).toHaveTextContent(before.summary.order_count - 1 + "건");
  expect(tickets()).toBe(before.items.length - 1);
  expect(await screen.findByText(/취소 완료 · 합성 사유/)).toBeVisible();
  fireEvent.click(screen.getByText("닫기"));
  fireEvent.change(screen.getByLabelText("주문상태"), { target: { value: "cancelled" } });
  open();
  expect(await screen.findByRole("button", { name: "출력 보기" })).toBeDisabled();
  fireEvent.click(await screen.findByRole("button", { name: "취소 이력" }));
  expect(screen.getByText(/원본 ID/)).toHaveTextContent(id);
  expect(JSON.stringify(localStorage)).not.toContain("합성 사유");
});

it("연습 취소 주문은 주문서 구매정보에서도 다시 담을 수 없다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const target = (await api.listOrders()).items.find((o) => o.payment_status === "unpaid")!;
  const order = await api.getOrder(target.id);
  const customer = await api.getCustomer(order.customer_id!);
  mock.cancellation.cancel(order.id, order.version, "중복 접수", true);
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <OrderScreen intake={{ nonce: 1, customer }} onOrderPlaced={() => {}} />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  const index = customer.recent_orders.slice(0, 2).findIndex((o) => o.id === order.id);
  expect(index).toBeGreaterThanOrEqual(0);
  await screen.findAllByText(/다시|취소/, { selector: ".buy__again" });
  const button = document.querySelectorAll(".buy__recent")[index]!;
  expect(button).toBeDisabled();
  expect(button).toHaveTextContent("취소");
});
