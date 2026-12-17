import { render, screen, waitFor, within } from "@testing-library/react";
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

describe("POS 주문 흐름 (Mock API)", () => {
  it("전체 분류에서 검색하고 결과가 없을 때 지우거나 분류를 전환할 수 있다", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    const search = await screen.findByRole("searchbox", { name: "전체 메뉴 검색" });
    const board = within(screen.getByRole("region", { name: "메뉴" }));
    expect(board.getByRole("button", { name: /3인셋트/ })).toHaveTextContent("옵션");
    await user.type(search, "피클");
    const item = board.getByRole("button", { name: /^피클 추가/ });
    expect(item).not.toHaveTextContent("옵션");
    await user.click(item);
    expect(
      within(screen.getByRole("complementary", { name: "현재 주문" })).getByText("피클 추가"),
    ).toBeVisible();
    await user.type(search, "없음");
    expect(board.getByText("검색 결과 없음")).toBeVisible();
    await user.click(board.getByRole("button", { name: "검색어 지우기" }));
    expect(board.getByRole("button", { name: /3인셋트/ })).toBeVisible();
    await user.type(search, "피클");
    await user.click(screen.getByRole("button", { name: "반반피자" }));
    expect(search).toHaveValue("");
    expect(board.getByRole("button", { name: /^반반피자\(R\)/ })).toBeVisible();
  });

  it("주문 목록은 대표 메뉴와 나머지 수량만, 상세는 모든 메뉴를 표시한다", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
    await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
    const sauce = screen.getByRole("button", { name: /^핫소스 추가/ });
    await user.click(sauce);
    await user.click(sauce);
    const submit = screen.getByRole("button", { name: /주문 접수/ });
    await waitFor(() => expect(submit).toBeEnabled());
    await user.click(submit);
    const list = within(screen.getByRole("region", { name: "주문 목록" }));
    expect(await list.findByText("외 2개")).toBeVisible();
    expect(list.getByText("피클 추가")).toBeVisible();
    expect(list.queryByText("핫소스 추가")).toBeNull();
    await user.click(list.getByText("피클 추가"));
    const detail = within(await screen.findByRole("dialog", { name: /주문 상세/ }));
    expect(await detail.findByText("핫소스 추가")).toBeVisible();
  });

  it("화면 설정을 연 동안 F11을 무시하고 닫으면 다시 접수한다", async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
    await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
    const submit = screen.getByRole("button", { name: /주문 접수/ });
    await waitFor(() => expect(submit).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "설정" }));
    await user.keyboard("{F11}");
    expect(submit).toBeEnabled();
    await user.keyboard("{Escape}");
    await user.keyboard("{F11}");
    expect(await screen.findByText(/접수 완료/)).toBeInTheDocument();
  });

  it("반반피자: 옵션을 다 고르기 전엔 담기가 막히고, 고르면 서버 금액으로 담겨 주문 목록에 나온다", async () => {
    const user = userEvent.setup();
    renderApp();

    // 주문은 현황 위에 뜨는 주문서 창에서 받는다.
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    const win = screen.getByRole("region", { name: "주문서 창" });
    expect(win).toBeVisible();
    expect(within(win).getByRole("tab", { name: "주문서 1" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await user.click(await screen.findByRole("button", { name: "반반피자" }));
    await user.click(await screen.findByRole("button", { name: /^반반피자\(R\)/ }));

    const sheet = await screen.findByRole("dialog");
    expect(await within(sheet).findByText(/골라 주세요/)).toBeInTheDocument();
    expect(within(sheet).getByRole("button", { name: /담기$/ })).toBeDisabled();

    const pick = (group: string, option: RegExp) =>
      user.click(
        within(within(sheet).getByRole("region", { name: group })).getByRole("button", {
          name: option,
        }),
      );
    await pick("음료 변경", /^코카콜라500ml 변경/);
    await pick("R도우&엣지 선택", /^팬/);
    await pick("반반피자메뉴 선택", /^불고기/);
    await pick("반반피자메뉴 선택", /^콤비네이션/);

    const addButton = await within(sheet).findByRole("button", { name: "20,900원 담기" });
    await user.click(addButton);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    const cart = screen.getByRole("complementary", { name: "현재 주문" });
    expect(await within(cart).findByText(/ㄴ 불고기/)).toBeInTheDocument();
    await user.click(within(cart).getByRole("button", { name: "반반피자(R) 하나 더하기" }));
    expect(await within(cart).findAllByText("41,800원")).not.toHaveLength(0);

    await user.click(screen.getByRole("button", { name: /주문 접수/ }));
    // 접수하면 주문서는 닫히고 현황에 알림이 뜬다.
    expect(await screen.findByText(/접수 완료 · .* · 41,800원/)).toBeInTheDocument();
    expect(within(win).queryByRole("tab")).not.toBeInTheDocument();
    const list = await screen.findByRole("region", { name: "주문 목록" });
    // 합계 행(서버 summary)과 주문 줄에 같은 금액이 보인다.
    expect(await within(list).findAllByText("41,800원")).toHaveLength(2);
    expect(within(list).getByText(/ㄴ .*불고기/)).toBeInTheDocument();
    await user.click(within(list).getByText("반반피자(R)"));
    const detail = await screen.findByRole("dialog", { name: /주문 상세/ });
    expect(await within(detail).findByText("반반피자(R)")).toBeInTheDocument();
    expect(within(detail).getByText("개당 20,900원")).toBeInTheDocument();
  });
});
