import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { MenuAdminScreen } from "./MenuAdminScreen";

const apiFor = () =>
  createApiClient({
    storeId: MOCK_STORE_ID,
    token: "dev",
    baseUrl: "",
    fetch: createMockServer().fetch,
  });
it("선택 항목만 재견적하며 세트는 거절하고 실제 메뉴 가격을 바꾸지 않는다", async () => {
  const api = apiFor();
  const items = await api.listMenuItems();
  const pizza = items.find((m) => m.menu_group_id === "a2fb16c0-703e-576f-92eb-b778239388a2")!;
  const set = items.find((m) => m.menu_group_id === "f4ec4218-936e-54b0-a5c1-d52f274b0765")!;
  const quote = (ids: string[]) =>
    api.quotePizzaPrices({ menu_item_ids: ids, increase: { amount: 1000, currency: "KRW" } });
  await expect(quote([pizza.id, set.id])).rejects.toThrow();
  await expect(quote([pizza.id, pizza.id])).rejects.toThrow();
  const result = await quote([pizza.id]);
  expect(result.items[0]?.new_price.amount).toBe(pizza.price.amount + 1000);
  expect(await api.listMenuItems()).toEqual(items);
});
it("견적 대상이나 인상액 변경 시 이전 결과를 숨기고 다른 매장 응답을 폐기한다", async () => {
  const api = apiFor();
  render(
    <ApiProvider value={api}>
      <MenuAdminScreen />
    </ApiProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: "피자 가격 견적" }));
  const dialog = within(await screen.findByRole("dialog"));
  const items = await api.listMenuItems();
  const pizza = items.find((m) => m.menu_group_id === "a2fb16c0-703e-576f-92eb-b778239388a2")!;
  fireEvent.click(dialog.getByLabelText(pizza.name));
  const amount = dialog.getByLabelText("인상액");
  fireEvent.change(amount, { target: { value: "1000" } });
  fireEvent.click(dialog.getByRole("button", { name: "견적 보기" }));
  expect(await dialog.findByText("변경 후")).toBeVisible();
  fireEvent.change(amount, { target: { value: "2000" } });
  expect(dialog.queryByText("변경 후")).toBeNull();
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce({
    store_id: "other",
    items: [],
    increase: null,
  });
  fireEvent.click(dialog.getByRole("button", { name: "견적 보기" }));
  expect(await dialog.findByRole("alert")).toBeVisible();
  expect(dialog.queryByText("변경 후")).toBeNull();
});
