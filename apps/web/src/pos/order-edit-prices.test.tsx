import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { OrderEditor } from "./OrderEditor";

const pizza = seed.menu_items.find((m) => m.name === "불고기피자(L)")!;
function option(group: string, name: string) {
  const list = seed.option_groups.find((g) => g.name === group)!;
  return { option_id: list.options.find((o) => o.name === name)!.id };
}

// 23,900원에 두 판을 접수하고 24,900원에 한 판을 추가한 뒤 25,900원으로 인상한다.
async function openEditor() {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const options = [option("L도우&엣지 선택", "팬"), option("음료 변경", "코카콜라500ml 변경")];
  const line = { menu_item_id: pizza.id, options, quantity: 2 };
  const created = await api.createOrder({ items: [line] }, "two");
  const first = await api.getOrder(created.id);
  async function setPrice(amount: number) {
    const menu = await api.getMenuItem(pizza.id);
    await api.updateMenuItem(pizza.id, menu.version, { price: { ...menu.price, amount } });
  }
  await setPrice(24900);
  const items = [{ ...line, quantity: 3, order_item_id: first.items[0]!.id }];
  await api.updateOrder(first.id, first.version, { items, expected_total: 72700 });
  const order = await api.getOrder(first.id);
  expect(order.items.map((i) => i.unit_price.amount)).toEqual([23900, 24900]);
  await setPrice(25900);
  const update = vi.spyOn(api, "updateOrder");
  const finish = vi.fn();
  const user = userEvent.setup();
  render(
    <ApiProvider value={api}>
      <OrderEditor order={order} cancel={() => {}} finish={finish} />
    </ApiProvider>,
  );
  const click = async (name: string | RegExp, index = 0) => {
    const choices = await screen.findAllByRole("button", { name });
    await user.click(choices[index]!);
  };
  async function save() {
    await waitFor(() => expect(screen.getByRole("button", { name: "변경 확인" })).toBeEnabled());
    await click("변경 확인");
    await click("변경 저장");
    await waitFor(() => expect(finish).toHaveBeenCalledOnce());
    const saved = await api.getOrder(order.id);
    expect(saved).toMatchObject({
      id: order.id,
      order_no: order.order_no,
      version: order.version + 1,
    });
    return { saved, patch: update.mock.calls[0]![2] };
  }
  return { order, click, save };
}

it("단가가 다른 피자를 다시 늘리면 두 접수 가격과 줄 ID를 보존하고 추가분만 현재가로 받는다", async () => {
  const { order, click, save } = await openEditor();
  await click(/불고기피자.*하나 더하기/, 1);
  const { saved, patch } = await save();
  expect(patch.expected_total).toBe(98600);
  expect(patch.items?.map((i) => i.order_item_id)).toEqual(order.items.map((i) => i.id));
  expect(saved.items.slice(0, 2)).toEqual(order.items);
  expect(saved.items[2]).toMatchObject({ quantity: 1, unit_price: { amount: 25900 } });
});

it("두 판 중 한 판만 도우를 바꿔도 옆 줄의 다른 접수 가격을 유지한다", async () => {
  const { order, click, save } = await openEditor();
  await click("옵션 변경");
  await click(/^치즈크러스트 변경/);
  await click(/^29,900원 적용/);
  const { saved, patch } = await save();
  expect(patch.expected_total).toBe(78700);
  expect(saved.items.map((i) => i.unit_price.amount)).toEqual([23900, 29900, 24900]);
  expect(saved.items[0]?.id).toBe(order.items[0]!.id);
  expect(saved.items[2]).toEqual(order.items[1]);
});

it("총수량이 같아도 서로 다른 접수 줄 사이 수량 이동은 취소하지 않는다", async () => {
  const { order, click, save } = await openEditor();
  await click(/불고기피자.*하나 더하기/, 1);
  await click(/불고기피자.*하나 빼기/, 0);
  const { saved, patch } = await save();
  expect(patch.expected_total).toBe(74700);
  expect(saved.items.map((i) => i.quantity)).toEqual([1, 1, 1]);
  expect(saved.items[1]).toEqual(order.items[1]);
});

it("다른 수량 변경을 남긴 채 도우를 되돌리면 분리한 판은 원래 줄로만 돌아간다", async () => {
  const { order, click, save } = await openEditor();
  await click("옵션 변경");
  await click(/^치즈크러스트 변경/);
  await click(/^29,900원 적용/);
  await click(/불고기피자.*하나 더하기/, 2);
  await click("옵션 변경", 1);
  await click(/^팬/);
  await click(/^25,900원 적용/);
  const { saved, patch } = await save();
  expect(patch.expected_total).toBe(98600);
  expect(saved.items.slice(0, 2)).toEqual(order.items);
  expect(patch.items?.map((i) => i.quantity)).toEqual([2, 2]);
});
