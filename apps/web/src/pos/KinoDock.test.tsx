import { render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { SettingsProvider } from "../shared/settings";
import { App } from "../App";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

async function start() {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const item = seed.menu_items.find((m) => !m.option_group_ids.length)!;
  await api.createOrder({ items: [{ menu_item_id: item.id, quantity: 1 }] }, "test");
  render(
    <ApiProvider value={api}>
      <SettingsProvider>
        <App />
      </SettingsProvider>
    </ApiProvider>,
  );
  await screen.findByRole("row", { name: /^1 / });
  return { api, user: userEvent.setup() };
}

it("매출 답변을 띄운 후 새 주문을 열면 답변이 닫힌다", async () => {
  const { user } = await start();
  await user.click(screen.getByRole("button", { name: "오늘 매출" }));
  await screen.findByText(/오늘 주문 1건/);
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  expect(screen.getByText(/오늘 주문 1건/)).not.toBeVisible();
});

it("미수 목록으로 이동하고 수금 지시는 전송하지 않는다", async () => {
  const { api, user } = await start();
  const spy = vi.spyOn(api, "recordPayment");
  await user.click(screen.getByRole("button", { name: "키노 비서 열기" }));
  const input = screen.getByLabelText("키노에게 명령");
  await user.type(input, "미수 주문 보여줘{Enter}");
  await waitFor(() =>
    expect(screen.getByRole("tab", { name: /미수 1/ })).toHaveAttribute("aria-selected", "true"),
  );
  await user.click(screen.getByRole("button", { name: "키노 비서 열기" }));
  await user.type(input, "1번 수금해줘{Enter}");
  await screen.findByText(/직접 확인/);
  expect(spy).not.toHaveBeenCalled();
});

it("현재 주문 검색 결과에서 상세를 열 수 있다", async () => {
  const { user } = await start();
  await user.click(screen.getByRole("button", { name: "주문 찾기" }));
  const dialog = within(await screen.findByRole("dialog", { name: "주문 찾기" }));
  const input = dialog.getByLabelText("주문 검색어");
  await user.type(input, "99");
  expect(dialog.getByText("일치하는 주문이 없어요.")).toBeVisible();
  await user.clear(input);
  await user.type(input, "#1");
  await user.click(dialog.getByRole("button", { name: /#1/ }));
  expect(await screen.findByRole("dialog", { name: /주문 상세/ })).toBeVisible();
});

it("피자가 기본이며 캐릭터를 바꿔도 최소화한 창과 설정에 선택이 남는다", async () => {
  const { user } = await start();
  expect(
    screen.getByRole("img", { name: "피자 키노" }).querySelector(".pizza-pencil"),
  ).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "키노 비서 열기" }));
  expect(screen.queryByRole("button", { name: "캐릭터 변경" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "비서 창 최소화" }));
  await user.click(screen.getByRole("button", { name: "설정" }));
  await user.click(screen.getByRole("button", { name: "포키" }));
  await user.keyboard("{Escape}");
  expect(screen.getByAltText("포키")).toBeVisible();
  expect(JSON.parse(localStorage.getItem("kino.pos.settings.v2")!).character).toBe("poki");
  localStorage.removeItem("kino.pos.settings.v2");
});
