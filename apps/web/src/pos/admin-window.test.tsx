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
  it("메뉴 관리에서 분류를 새로 만들고 메뉴를 넣으면 주문서 분류 줄에 나온다", async () => {
    const user = userEvent.setup();
    renderApp();

    await user.click(screen.getByRole("button", { name: /메뉴 관리/ }));
    await user.click(await screen.findByRole("button", { name: "+ 분류" }));
    const bar = screen.getByRole("form", { name: "분류 만들기" });
    await user.type(within(bar).getByRole("textbox", { name: "분류 이름" }), "점심셋트");
    await user.click(within(bar).getByRole("button", { name: "만들기" }));

    // 만든 분류가 골라진 채로 고치기 칸이 뜬다. 빈 분류라 지울 수 있다.
    const edit = await screen.findByRole("form", { name: "분류 고치기" });
    expect(within(edit).getByRole("button", { name: "분류 지우기" })).toBeEnabled();
    expect(within(edit).getByRole("button", { name: /아래로/ })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "메뉴 추가" }));
    const detail = screen.getByRole("region", { name: "메뉴 상세" });
    await user.type(within(detail).getByRole("textbox", { name: "이름" }), "점심 피자 세트");
    await user.type(within(detail).getByRole("textbox", { name: "가격" }), "12900");
    expect(within(detail).getByRole("combobox", { name: "분류" })).toHaveDisplayValue("점심셋트");
    await user.click(within(detail).getByRole("button", { name: "등록" }));
    expect(
      await within(screen.getByRole("region", { name: "메뉴 목록" })).findByText("점심 피자 세트"),
    ).toBeInTheDocument();
    expect(within(edit).getByRole("button", { name: "분류 지우기" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    const rail = within(win).getByRole("navigation", { name: "메뉴 분류" });
    await user.click(await within(rail).findByRole("button", { name: "점심셋트" }));
    expect(await within(win).findByRole("button", { name: /^점심 피자 세트/ })).toBeInTheDocument();
  });
});
