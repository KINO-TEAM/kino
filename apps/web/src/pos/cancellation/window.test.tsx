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
  const { id } = (await api.listOrders()).items.find((o) => o.payment_status === "unpaid")!;
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <OrderListScreen />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  await screen.findByRole("table");
  const open = () => fireEvent.click(document.getElementById("ledger-row-" + id)!);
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
  fireEvent.click(screen.getByText(/주문 취소 확정/));
  expect(await screen.findByText(/취소 완료 · 합성 사유/)).toBeVisible();
  fireEvent.click(screen.getByText("닫기"));
  fireEvent.change(screen.getByLabelText("주문상태"), { target: { value: "cancelled" } });
  open();
  fireEvent.click(await screen.findByRole("button", { name: "취소 이력" }));
  expect(screen.getByText(/원본 ID/)).toHaveTextContent(id);
  expect(JSON.stringify(localStorage)).not.toContain("합성 사유");
});
