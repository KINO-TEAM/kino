import { PracticeContext } from "../shared/practice";
import { act, render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { SettingsProvider } from "../shared/settings";
import { App } from "../App";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

async function start() {
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const item = seed.menu_items.find((m) => !m.option_group_ids.length)!;
  await api.createOrder({ items: [{ menu_item_id: item.id, quantity: 1 }] }, "test");
  render(
    <ApiProvider value={api}>
      <SettingsProvider>
        <PracticeContext.Provider value={mock}>
          <App />
        </PracticeContext.Provider>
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
  expect(screen.queryByText(/오늘 주문 1건/)).toBeNull();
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

async function askMore(user: ReturnType<typeof userEvent.setup>) {
  const launch = screen.getByRole("button", { name: "키노 비서 열기" });
  if (launch.getAttribute("aria-expanded") !== "true") await user.click(launch);
  await user.type(screen.getByLabelText("키노에게 명령"), "이거 한 판 더{Enter}");
}

it("같은 발화라도 장부의 첫 주문을 추측하지 않고 직접 선택한 접수 줄만 가리킨다", async () => {
  const { api, user } = await start();
  const edit = vi.spyOn(api, "updateOrder");
  const create = vi.spyOn(api, "createOrder");
  await askMore(user);
  expect(await screen.findByText(/주문서나 접수한 주문을 먼저/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "1번 상세 보기" }));
  const detail = within(await screen.findByRole("dialog", { name: /주문 상세/ }));
  const pick = await detail.findByRole("button", { name: /비서 대상 1번 줄/ });
  await askMore(user);
  expect(await screen.findByText(/접수한 주문에서 메뉴 줄을/)).toBeVisible();
  await user.click(pick);
  await askMore(user);
  expect(await screen.findByText(/접수한 주문 1번 줄.*견적/)).toBeVisible();
  expect(edit).not.toHaveBeenCalled();
  expect(create).not.toHaveBeenCalled();
});

it("새 주문서 탭마다 선택을 분리하고 다른 탭으로 이동하면 이전 답변을 지운다", async () => {
  const { user } = await start();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
  await user.click(screen.getByRole("button", { name: /비서 대상 1번 줄/ }));
  await askMore(user);
  expect(await screen.findByText(/새 주문서 1번 줄.*직접/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: /^핫소스 추가/ }));
  await user.click(screen.getByRole("button", { name: /비서 대상 2번 줄/ }));
  expect(screen.queryByText(/새 주문서 1번 줄/)).toBeNull();
  await askMore(user);
  expect(await screen.findByText(/새 주문서 2번 줄.*직접/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "주문서 하나 더 열기" }));
  expect(screen.queryByText(/새 주문서 2번 줄/)).toBeNull();
  expect(screen.queryByText(/새 주문서 1번 줄/)).toBeNull();
  await askMore(user);
  expect(await screen.findByText(/새 주문서에서 메뉴 줄을/)).toBeVisible();
});

it("매출 조회 중 주문서를 열었다 닫아도 늦은 답변을 새 창에 쓰지 않는다", async () => {
  const { user, api } = await start();
  const page = await api.listOrders();
  let release!: (value: typeof page) => void;
  const pending = new Promise<typeof page>((resolve) => {
    release = resolve;
  });
  vi.spyOn(api, "listOrders").mockReturnValueOnce(pending);
  await user.click(screen.getByRole("button", { name: "오늘 매출" }));
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  await user.click(screen.getByRole("button", { name: /닫기 F12/ }));
  await act(async () => {
    release(page);
    await pending;
  });
  await user.click(screen.getByRole("button", { name: "키노 비서 열기" }));
  expect(screen.queryByText(/오늘 주문 1건|매출을 확인하고/)).toBeNull();
});

it("로컬 Core 화면에서는 비서와 줄 선택을 제공하지 않는다", async () => {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  render(
    <ApiProvider value={api}>
      <SettingsProvider>
        <App localStore="A" />
      </SettingsProvider>
    </ApiProvider>,
  );
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
  expect(
    within(screen.getByRole("complementary", { name: "현재 주문" })).getByText("피클 추가"),
  ).toBeVisible();
  expect(screen.queryByRole("button", { name: "전화 주문" })).toBeNull();
  expect(screen.queryByRole("button", { name: "키노 비서 열기" })).toBeNull();
  expect(screen.queryByRole("button", { name: /비서 대상/ })).toBeNull();
});

it("수량을 바꿔도 같은 줄을 선택하고 제거 후 재추가하면 다시 선택한다", async () => {
  const { user } = await start();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  const add = () =>
    user.click(
      within(screen.getByRole("region", { name: "메뉴" })).getByRole("button", {
        name: /^피클 추가/,
      }),
    );
  await add();
  const line = () => screen.getByRole("button", { name: /비서 대상 1번 줄/ });
  await user.click(line());
  await add();
  expect(line()).toHaveAttribute("aria-pressed", "true");
  await user.click(screen.getByRole("button", { name: /피클 추가 하나 빼기/ }));
  await user.click(screen.getByRole("button", { name: /피클 추가 하나 빼기/ }));
  await add();
  expect(line()).toHaveAttribute("aria-pressed", "false");
});

it.each([true, false])("연습 세션 없이는 비서와 전화 주문을 숨긴다 (local=%s)", async (local) => {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    local,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  render(
    <ApiProvider value={api}>
      <SettingsProvider>
        <App />
      </SettingsProvider>
    </ApiProvider>,
  );
  await screen.findByRole("button", { name: "새 주문" });
  expect(screen.queryByRole("button", { name: "전화 주문" })).toBeNull();
  expect(screen.queryByRole("button", { name: "키노 비서 열기" })).toBeNull();
});

it("탭을 왕복하면 늦은 매출 응답은 지우고 비서 창 자체는 유지한다", async () => {
  const { api, user } = await start();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  const page = await api.listOrders();
  let release!: (value: typeof page) => void;
  const pending = new Promise<typeof page>((resolve) => {
    release = resolve;
  });
  vi.spyOn(api, "listOrders").mockReturnValueOnce(pending);
  await user.click(screen.getByRole("button", { name: "오늘 매출" }));
  const panel = screen.getByRole("region", { name: "키노 비서 창" });
  await user.click(screen.getByRole("button", { name: "주문서 하나 더 열기" }));
  await user.click(screen.getByRole("tab", { name: "주문서 1" }));
  await act(async () => {
    release(page);
    await pending;
  });
  expect(screen.getByRole("region", { name: "키노 비서 창" })).toBe(panel);
  expect(screen.queryByText(/오늘 주문 1건|매출을 확인하고/)).toBeNull();
});

it("숨긴 비서 창의 늦은 응답을 버리고 수동 주문서를 계속 연다", async () => {
  const { api, user } = await start();
  const data = await api.listOrders();
  let release!: (value: typeof data) => void;
  const pending = new Promise<typeof data>((resolve) => {
    release = resolve;
  });
  vi.spyOn(api, "listOrders").mockReturnValueOnce(pending);
  await user.click(screen.getByRole("button", { name: "오늘 매출" }));
  act(() => {
    window.dispatchEvent(new Event("pagehide"));
  });
  await act(async () => {
    release(data);
    await pending;
  });
  expect(screen.queryByText(/오늘 주문 1건|매출을 확인하고/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  expect(screen.getByRole("button", { name: "주문서 하나 더 열기" })).toBeTruthy();
});
