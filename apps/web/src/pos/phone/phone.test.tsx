import { waitFor, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect } from "vitest";
import { App } from "../../App";
import { ApiProvider } from "../../shared/api/context";
import { createApiClient } from "../../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../../shared/api/mock/server";
import { PracticeContext } from "../../shared/practice";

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
it("같은 번호의 수신을 따로 처리하고 기존 주문서를 유지한다", async () => {
  const store = setupStore();
  store.mock.demoIncomingCall = () => "01000000001";
  const u = launch(store);
  await u.click(screen.getByTitle("새 주문 (F2)"));
  await u.click(screen.getByRole("button", { name: "전화 대기창" }));
  const queue = within(screen.getByRole("region", { name: "전화 대기창" }));
  await u.click(queue.getByText("가상 전화 수신"));
  await u.click(queue.getByText("가상 전화 수신"));
  const statuses = queue.getAllByRole("combobox");
  await u.selectOptions(statuses[1]!, "부재중");
  expect(statuses[0]).toHaveValue("수신");
  await u.click((await queue.findAllByText("미등록"))[0]!);
  await u.click(await screen.findByText("이번 주문만"));
  expect(
    within(screen.getByRole("tablist", { name: "열린 주문서" })).getAllByRole("tab"),
  ).toHaveLength(2);
});
it("전화 창의 좌표와 최소화는 주문창과 독립이다", async () => {
  localStorage.setItem(
    "kino.phone.geometry.v1",
    JSON.stringify({ x: 87, y: 50, width: 600, height: 350 }),
  );
  const u = launch();
  await u.click(screen.getByRole("button", { name: "전화 대기창" }));
  const win = screen.getByRole("region", { name: "전화 대기창" });
  expect(win.style.getPropertyValue("--sheet-x")).toBe("87px");
  await u.click(screen.getByLabelText("전화 대기창 최소화"));
  await u.click(screen.getByLabelText("전화 대기창 복원"));
  expect(win).not.toHaveAttribute("data-folded");
  localStorage.removeItem("kino.phone.geometry.v1");
});
it("단골의 최근 주문을 다시 담고 같은 전화를 열면 작성 탭을 재사용한다", async () => {
  const store = setupStore();
  store.mock.loadDemoOrders();
  const [customer] = await store.api.searchCustomers("김하늘");
  store.mock.demoIncomingCall = () => customer!.phone;
  const u = launch(store);
  const open = () => u.click(screen.getByRole("button", { name: "전화 대기창" }));
  const pick = async () =>
    u.click(await within(screen.getByRole("region", { name: "전화 대기창" })).findByText("김하늘"));
  await open();
  await u.click(screen.getByText("가상 전화 수신"));
  await pick();
  await screen.findAllByText("다시 담기");
  expect(document.querySelector('[data-geometry="phone"]')).toBeNull();
  await u.click(screen.getAllByText("다시 담기")[0]!);
  await screen.findByRole("tablist", { name: "열린 주문서" });
  expect(screen.queryByRole("region", { name: "전화 대기창" })).toBeNull();
  await open();
  await pick();
  expect(
    within(screen.getByRole("tablist", { name: "열린 주문서" })).getAllByRole("tab"),
  ).toHaveLength(1);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it.each(["이번 주문만", "등록 후 주문"])(
  "같은 번호라도 수신 건 별로 탭 연결을 관리한다 · %s",
  async (action) => {
    const store = setupStore();
    store.mock.demoIncomingCall = () => "010-0000-0001";
    const user = launch(store);
    const open = () => user.click(screen.getByRole("button", { name: "전화 대기창" }));
    const queue = () => within(screen.getByRole("region", { name: "전화 대기창" }));
    const pick = async (index: number) =>
      user.click(queue().getAllByRole("button", { name: /010/ })[index]!);
    const tabs = () =>
      within(screen.getByRole("tablist", { name: "열린 주문서" })).getAllByRole("tab");
    await open();
    await user.click(queue().getByText("가상 전화 수신"));
    await user.click(queue().getByText("가상 전화 수신"));
    await pick(1);
    await user.click(await screen.findByText(action));
    await screen.findByRole("tablist", { name: "열린 주문서" });
    await open();
    await pick(1);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(tabs()).toHaveLength(1);
    await open();
    await pick(0);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    const next = await screen.findByRole("button", {
      name: action === "이번 주문만" ? action : "이 손님 주문 받기",
    });
    await waitFor(() => expect(next).toBeEnabled());
    await user.click(next);
    await waitFor(() => expect(tabs()).toHaveLength(2));
    await user.click(screen.getByText("닫기 F12"));
    await open();
    await pick(0);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  },
  15000,
);
