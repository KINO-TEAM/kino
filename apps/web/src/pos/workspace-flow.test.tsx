import { fireEvent, render, screen, within, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi } from "vitest";
import seed from "../../../../fixtures/seed/pizzanews-menu.json";
import { App } from "../App";
import { ApiProvider } from "../shared/api/context";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { PracticeContext } from "../shared/practice";

function setupStore() {
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  return { mock, api };
}

function launch(store = setupStore()) {
  const { mock, api } = store;
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App initialScreen="home" />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  return userEvent.setup();
}

it("업무 홈에서 장부와 대기창을 열고 같은 주문을 한 번 눌러 수정한다", async () => {
  const store = setupStore();
  store.mock.loadDemoOrders();
  const u = launch(store);
  await u.click(screen.getByRole("button", { name: /주문·판매/ }));
  const rail = await screen.findByRole("complementary", { name: "오더 대기창" });
  const queue = within(rail);
  function expectQueue() {
    expect(screen.queryByRole("dialog", { name: "주문 상세" })).toBeNull();
    expect(screen.getByRole("complementary", { name: "오더 대기창" })).toBe(rail);
    expect(rail).not.toHaveAttribute("inert");
  }
  const ticket = (await queue.findAllByRole("button", { name: /번 주문/ }))[0]!;
  const no = ticket.getAttribute("aria-label")!.split("번")[0];
  await u.click(ticket);
  const edit = () => screen.findByRole("dialog", { name: "#" + no + " 주문 수정" });
  const memo = within(await edit()).getByRole("textbox", { name: "주문 메모" });
  const original = (memo as HTMLTextAreaElement).value;
  await u.type(memo, "임시");
  await u.click(screen.getByRole("button", { name: "수정창 최소화" }));
  await u.click(screen.getByRole("button", { name: "수정창 복원" }));
  expect(memo).toHaveValue(original + "임시");
  await u.click(screen.getByText("수정 취소"));
  expectQueue();
  await u.click(screen.getByRole("row", { name: new RegExp("^" + no + " ") }));
  expect(within(await edit()).getByRole("textbox", { name: "주문 메모" })).toHaveValue(original);
  await u.click(screen.getByRole("button", { name: "수정창 닫기" }));
  expectQueue();
  await u.click(ticket);
  expect(await edit()).toBeInTheDocument();
});

it("주문서 위치와 크기를 복원하고 최대화해도 원래 설정을 보관한다", async () => {
  const u = launch();
  const key = "kino.orderWindow.geometry.v1";
  localStorage.setItem(key, JSON.stringify({ x: 32, y: 70, width: 800, height: 480 }));
  try {
    await u.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    await waitFor(() => expect(win.style.getPropertyValue("--sheet-x")).toBe("32px"));
    expect(win.style.getPropertyValue("--sheet-y")).toBe("70px");
    expect(win.style.getPropertyValue("--user-width")).toBe("800px");
    expect(win.style.getPropertyValue("--user-height")).toBe("480px");
    expect(win.querySelectorAll("[data-corner]")).toHaveLength(4);
    await u.click(within(win).getByRole("button", { name: "최대화" }));
    await u.click(within(win).getByRole("button", { name: "창으로" }));
    expect(win.style.getPropertyValue("--user-width")).toBe("800px");
  } finally {
    localStorage.removeItem(key);
  }
});

it("왼쪽 위 모서리를 늘리면 반대 모서리는 고정되고 저장되는 것은 창 좌표와 크기뿐이다", async () => {
  const u = launch();
  const key = "kino.orderWindow.geometry.v1";
  try {
    await u.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    win.setPointerCapture = vi.fn();
    vi.spyOn(win, "getBoundingClientRect").mockReturnValue(new DOMRect(80, 90, 760, 440));
    const start = { isPrimary: true, pointerId: 1, button: 0, clientX: 82, clientY: 92 };
    const end = { ...start, clientX: 52, clientY: 72 };
    fireEvent.pointerDown(win.querySelector('[data-corner="nw"]')!, start);
    fireEvent.pointerMove(win, end);
    fireEvent.pointerUp(win, end);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual({
      x: 50,
      y: 70,
      width: 790,
      height: 460,
    });
    await u.click(within(win).getByRole("button", { name: "닫기 F12" }));
    await u.click(screen.getByRole("button", { name: "새 주문" }));
    expect(
      screen.getByRole("region", { name: "주문서 창" }).style.getPropertyValue("--sheet-x"),
    ).toBe("50px");
  } finally {
    localStorage.removeItem(key);
  }
});

async function twoTickets() {
  const store = setupStore();
  const menu = seed.menu_items.find((m) => m.option_group_ids.length === 0)!;
  const items = [{ menu_item_id: menu.id, quantity: 1 }];
  await store.api.createOrder({ items, fulfillment_type: "dine_in", table_label: "홀 2" }, "hall");
  await store.api.createOrder(
    {
      items,
      fulfillment_type: "delivery",
      contact: {
        customer_name: "김예시",
        phone: "01000005678",
        address: "대전 유성구 봉명동 예시로 1",
      },
    },
    "delivery",
  );
  const u = launch(store);
  await u.click(screen.getByRole("button", { name: /주문·판매/ }));
  await screen.findByRole("row", { name: /^1 / });
  return u;
}

it("필터 밖의 주문도 대기창에서 해당 주문의 가려진 고객 정보만 보이고 저장하면 대기창으로 돌아온다", async () => {
  const u = await twoTickets();
  await u.click(screen.getByRole("tab", { name: /홀 1/ }));
  await waitFor(() => expect(screen.queryByRole("row", { name: /^2 / })).toBeNull());
  const rail = screen.getByRole("complementary", { name: "오더 대기창" });
  await u.click(within(rail).getByRole("button", { name: /^2번 주문/ }));
  const editor = await screen.findByRole("dialog", { name: "#2 주문 수정" });
  expect(editor).toHaveTextContent("김** 5678 봉명동");
  expect(editor).not.toHaveTextContent(/김예시|01000005678|예시로|홀 2/);
  await u.type(within(editor).getByLabelText("주문 메모"), "테스트");
  await u.click(within(editor).getByText("변경 확인"));
  await u.click(within(editor).getByText("변경 저장"));
  await waitFor(() => expect(editor).not.toBeInTheDocument());
  expect(screen.queryByRole("dialog", { name: "주문 상세" })).toBeNull();
  expect(screen.getByRole("complementary", { name: "오더 대기창" })).toBe(rail);
  expect(rail).not.toHaveAttribute("inert");
});

it("한 주문의 수금 확정 대기가 다른 장부 행의 수정을 막지 않는다", async () => {
  const u = await twoTickets();
  const first = screen.getByRole("row", { name: /^1 / });
  first.focus();
  await u.keyboard(" ");
  await u.click(await screen.findByRole("button", { name: "현금 받음" }));
  await screen.findByRole("button", { name: /1번 .*원 현금 수금 확정/ });
  await u.click(screen.getByRole("row", { name: /^2 / }));
  expect(await screen.findByRole("dialog", { name: "#2 주문 수정" })).toBeVisible();
});
