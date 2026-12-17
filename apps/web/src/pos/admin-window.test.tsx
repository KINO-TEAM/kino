import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

function renderApp() {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  render(
    <ApiProvider value={api}>
      <App />
    </ApiProvider>,
  );
}

describe("메뉴 관리·주문서 창", () => {
  it("메뉴 관리에서 품절로 바꾸면 열린 주문서에서 그 메뉴를 담을 수 없다", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    await user.click(within(win).getByRole("button", { name: "현황 보기" }));
    expect(win).not.toBeVisible();

    await user.click(screen.getByRole("button", { name: /메뉴 관리/ }));
    const list = await screen.findByRole("region", { name: "메뉴 목록" });
    await user.click(
      await within(list).findByRole("button", { name: "버팔로윙(8조각) 추가 품절로 바꾸기" }),
    );
    expect(
      await within(list).findByRole("button", { name: "버팔로윙(8조각) 추가 판매로 바꾸기" }),
    ).toHaveAttribute("aria-pressed", "true");

    await user.click(screen.getByRole("button", { name: "주문서 1장 열기" }));
    expect(win).toBeVisible();
    await user.click(
      within(within(win).getByRole("navigation", { name: "메뉴 분류" })).getByRole("button", {
        name: "스파게티 & 사이드",
      }),
    );
    const tile = await within(win).findByRole("button", { name: /^버팔로윙\(8조각\) 추가/ });
    await user.click(tile);
    const cart = within(win).getByRole("complementary", { name: "현재 주문" });
    expect(within(cart).queryByText("버팔로윙(8조각) 추가")).not.toBeInTheDocument();
  });

  it("주문서를 여러 장 열고 탭으로 오가며, 닫으면 탭이 사라진다", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    await user.click(within(win).getByRole("button", { name: "주문서 하나 더 열기" }));
    const tabs = within(win).getAllByRole("tab");
    expect(tabs).toHaveLength(2);
    expect(tabs[1]).toHaveAttribute("aria-selected", "true");

    await user.click(tabs[0]!);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    await user.click(within(win).getByRole("button", { name: "닫기 F12" }));
    expect(within(win).getAllByRole("tab")).toHaveLength(1);
  });
});
