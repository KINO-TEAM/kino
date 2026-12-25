import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { shortGroupName } from "./board";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { ApiError, createApiClient, NetworkError } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { OrderListScreen } from "./OrderListScreen";

function client() {
  return createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer({ latencyMs: 0 }).fetch,
  });
}

const simple = seed.menu_items.find((m) => m.option_group_ids.length === 0)!;

describe("PR 24 리뷰 반영", () => {
  it.each(["성공", "거절"] as const)(
    "주문 접수 중 편집·중복 전송 잠금 및 %s 후 상태",
    async (outcome) => {
      const user = userEvent.setup();
      const api = client();
      const createOrder = api.createOrder.bind(api);
      // 실행 속도와 무관하게 잠금 상태를 확인할 때까지 접수 응답을 보류한다.
      let finishOrder!: () => void;
      const pending = new Promise<void>((resolve) => {
        finishOrder = resolve;
      });
      const send = vi.spyOn(api, "createOrder").mockImplementationOnce(async (...args) => {
        await pending;
        if (outcome === "거절") {
          throw new ApiError({
            type: "about:blank",
            title: "주문 거절",
            detail: "주문 내용을 다시 확인해 주세요.",
            status: 422,
            code: "INVALID_ORDER",
            correlation_id: "test",
          });
        }
        return createOrder(...args);
      });
      render(
        <ApiProvider value={api}>
          <App />
        </ApiProvider>,
      );
      await user.click(screen.getByRole("button", { name: "새 주문" }));
      const group = seed.menu_groups.find((g) => g.id === simple.menu_group_id)!;
      await user.click(await screen.findByRole("button", { name: shortGroupName(group.name) }));
      const card = await screen.findByRole("button", { name: new RegExp(`^${simple.name}`) });
      await user.click(card);
      const cart = screen.getByRole("complementary", { name: "현재 주문" });
      const submit = screen.getByRole("button", { name: /주문 접수/ });
      await within(cart).findByText(/원$/, { selector: ".line__total" });
      const memo = screen.getByLabelText("가게 요청");
      await user.type(memo, "피클 제외");
      await user.dblClick(submit);
      expect(send).toHaveBeenCalledTimes(1);

      expect(screen.getByRole("button", { name: /^접수 중…/ })).toBeDisabled();
      expect(card).toBeDisabled();
      expect(
        within(cart).getByRole("button", { name: `${simple.name} 하나 더하기` }),
      ).toBeDisabled();
      expect(screen.getByRole("button", { name: /^요청/ })).toBeDisabled();
      expect(screen.getByRole("radio", { name: "배달" })).toBeDisabled();
      expect(screen.getByLabelText("가게 요청")).toBeDisabled();
      finishOrder();
      if (outcome === "거절") {
        expect(await screen.findByText("주문 내용을 다시 확인해 주세요.")).toBeVisible();
        expect(card).toBeEnabled();
        expect(
          within(cart).getByRole("button", { name: `${simple.name} 하나 더하기` }),
        ).toBeEnabled();
        expect(memo).toHaveValue("피클 제외");
        await user.type(memo, " 요청");
        expect(memo).toHaveValue("피클 제외 요청");
        expect(send).toHaveBeenCalledTimes(1);
        return;
      }
      expect(await screen.findByText(/접수 완료/)).toBeInTheDocument();
      // 접수한 주문서는 닫힌다.
      expect(card).not.toBeInTheDocument();
      expect(send).toHaveBeenCalledTimes(1);
    },
  );

  it("주문 행에서만 상세 창이 열리고 수금은 주문번호와 금액을 확인한 뒤 기록한다", async () => {
    const user = userEvent.setup();
    const api = client();
    for (let i = 1; i <= 2; i++) {
      await api.createOrder({ items: [{ menu_item_id: simple.id, quantity: i }] }, `order-${i}`);
    }
    render(
      <ApiProvider value={api}>
        <OrderListScreen />
      </ApiProvider>,
    );
    await user.click(await screen.findByRole("tab", { name: /미수 2/ }));
    const first = await screen.findByRole("row", { name: /^2 / });
    expect(screen.queryByRole("dialog")).toBeNull();
    first.focus();
    await user.keyboard(" ");
    const panel = within(await screen.findByRole("dialog", { name: /주문 상세/ }));
    await user.click(await panel.findByRole("button", { name: "다음 주문" }));
    await user.click(await panel.findByRole("button", { name: "현금 받음" }));
    expect((await api.listOrders({ payment_status: "unpaid" })).items).toHaveLength(2);
    await user.click(panel.getByRole("button", { name: /1번 .*원 현금 수금 확정/ }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByRole("tab", { name: /미수 1/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect((await api.listOrders({ payment_status: "unpaid" })).items[0]?.order_no).toBe(2);
  });

  it("과거 영업일을 조회하고 오늘로 돌아오면 목록이 복원된다", async () => {
    const user = userEvent.setup();
    const api = client();
    await api.createOrder({ items: [{ menu_item_id: simple.id, quantity: 1 }] }, "business-day");
    render(
      <ApiProvider value={api}>
        <OrderListScreen />
      </ApiProvider>,
    );
    await screen.findByRole("row", { name: /^1 / });
    fireEvent.change(screen.getByLabelText("영업일"), { target: { value: "2000-01-01" } });
    expect(await screen.findByText("주문 없음")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "오늘" }));
    expect(await screen.findByRole("row", { name: /^1 / })).toBeVisible();
  });

  it("한 영업일 주문이 100건을 넘으면 '더 보기'로 나머지를 받는다", async () => {
    const user = userEvent.setup();
    const api = client();
    for (let i = 0; i < 101; i++) {
      await api.createOrder({ items: [{ menu_item_id: simple.id, quantity: 1 }] }, `key-${i}`);
    }
    render(
      <ApiProvider value={api}>
        <OrderListScreen />
      </ApiProvider>,
    );
    expect(await screen.findByText(/100건 표시 중/)).toBeInTheDocument();
    const list = screen.getByRole("region", { name: "주문 목록" });
    expect(within(list).getAllByRole("row")).toHaveLength(2 + 100); // 머리글 + 합계 + 주문 100
    await user.click(screen.getByRole("button", { name: "이전 주문 더 보기" }));
    await waitFor(() => expect(within(list).getAllByRole("row")).toHaveLength(2 + 101));
    expect(screen.queryByText(/표시 중/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "이전 주문 더 보기" })).not.toBeInTheDocument();
  });
});

it("주문 변경 취소는 원본을 보존하고 저장하면 같은 주문에 반영한다", async () => {
  const user = userEvent.setup(),
    api = client();
  const order = await api.createOrder(
    { items: [{ menu_item_id: simple.id, quantity: 1 }] },
    "edit",
  );
  const original = await api.getOrder(order.id);
  render(
    <ApiProvider value={api}>
      <OrderListScreen />
    </ApiProvider>,
  );
  await user.click(await screen.findByRole("row", { name: /^1 / }));
  const click = async (name: string) => user.click(await screen.findByRole("button", { name }));
  await click("주문 수정");
  await click(simple.name + " 하나 더하기");
  await click("수정 취소");
  expect(await api.getOrder(order.id)).toEqual(original);
  await click("주문 수정");
  await click(simple.name + " 하나 더하기");
  await user.type(screen.getByLabelText("주문 메모"), "포크 제외");
  await click("변경 확인");
  await click("변경 저장");
  await click("요청사항 보기");
  expect(await screen.findByText("포크 제외")).toBeVisible();
  expect(await api.getOrder(order.id)).toMatchObject({ items: [{ quantity: 2 }], version: 2 });
});

it("수정 응답을 잃으면 재전송 없이 최신 주문만 조회한다", async () => {
  const user = userEvent.setup(),
    api = client();
  const order = await api.createOrder(
    { items: [{ menu_item_id: simple.id, quantity: 1 }] },
    "lost-edit",
  );
  const update = api.updateOrder;
  const spy = vi.spyOn(api, "updateOrder").mockImplementationOnce(async (...args) => {
    await update(...args);
    throw new NetworkError(new Error("응답 유실"));
  });
  render(
    <ApiProvider value={api}>
      <OrderListScreen />
    </ApiProvider>,
  );
  await user.click(await screen.findByRole("row", { name: /^1 / }));
  const click = async (name: string) => user.click(await screen.findByRole("button", { name }));
  await click("주문 수정");
  await user.type(screen.getByLabelText("주문 메모"), "연습용");
  await click("변경 확인");
  await click("변경 저장");
  await click("주문 다시 조회");
  await click("요청사항 보기");
  expect(await screen.findByText("연습용")).toBeVisible();
  expect(spy).toHaveBeenCalledTimes(1);
  expect((await api.getOrder(order.id)).version).toBe(2);
});
