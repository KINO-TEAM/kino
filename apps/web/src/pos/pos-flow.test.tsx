import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { App } from "../App";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { PracticeContext } from "../shared/practice";

function renderApp() {
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App />
      </PracticeContext.Provider>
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
    await user.click(await screen.findByRole("button", { name: "세트" }));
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
    await user.click(screen.getByRole("button", { name: "피자" }));
    await user.click(screen.getByRole("button", { name: /R 레귤러/ }));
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
    await user.click(list.getByRole("button", { name: "1번 상세 보기" }));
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
    await user.click(await screen.findByRole("button", { name: /R 레귤러/ }));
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
    await user.click(within(list).getByRole("button", { name: "1번 상세 보기" }));
    const detail = await screen.findByRole("dialog", { name: /주문 상세/ });
    expect(await within(detail).findByText("반반피자(R)")).toBeInTheDocument();
    expect(within(detail).getByText("개당 20,900원")).toBeInTheDocument();
  });
});

it("피자 맛과 도우를 유지해 세트로 전환하고 한 판만 다시 변경한다", async () => {
  const u = userEvent.setup();
  renderApp();
  await u.click(screen.getByRole("button", { name: "새 주문" }));
  const click = async (name: RegExp) => u.click(await screen.findByRole("button", { name }));
  await click(/^콤비네이션피자[(]L[)]/);
  await click(/^치즈크러스트 변경/);
  await click(/^4인셋트/);
  await click(/^제로콜라1.25L 변경/);
  await click(/^34,900원 담기/);
  const ticket = within(screen.getByRole("complementary", { name: "현재 주문" }));
  expect(await ticket.findByText(/ㄴ 콤비네이션피자/)).toBeVisible();
  await click(/4인셋트 하나 더하기/);
  await click(/^옵션 변경/);
  await click(/^단품/);
  await click(/^코카콜라500ml 변경/);
  await click(/^27,900원 적용/);
  expect(await ticket.findByText("62,800원")).toBeVisible();
  await click(/주문 접수/);
  expect(await screen.findByText(/접수 완료 .*62,800원/)).toBeVisible();
});
it("초성으로 불고기를 찾고 크기에 맞는 세트만 고른다", async () => {
  const u = userEvent.setup();
  renderApp();
  await u.click(screen.getByRole("button", { name: "새 주문" }));
  await u.click(await screen.findByRole("button", { name: /R 레귤러/ }));
  await u.type(screen.getByRole("searchbox", { name: "전체 메뉴 검색" }), "ㅂㄱㄱ");
  await u.click(screen.getByRole("button", { name: /^불고기피자[(]R[)]/ }));
  await u.click(await screen.findByRole("button", { name: /^3인셋트/ }));
  expect(screen.queryByRole("button", { name: /^4인셋트/ })).toBeNull();
  await u.click(screen.getByRole("button", { name: /^씬 변경/ }));
  await u.click(screen.getByRole("button", { name: /^코카콜라500ml 변경/ }));
  expect(await screen.findByRole("button", { name: "24,900원 담기" })).toBeEnabled();
});

it("장부의 F2는 요청 창 없이 새 주문을 열고, 등록한 불고기 두 판 중 한 판만 세트로 바꾼다", async () => {
  const user = userEvent.setup();
  renderApp();
  await user.keyboard("{F2}");
  const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
  await click(/^불고기피자[(]L[)]/);
  await click(/^팬/);
  await click(/^코카콜라500ml 변경/);
  await click(/^23,900원 담기/);
  await click(/불고기피자[(]L[)] 하나 더하기/);
  await waitFor(() => expect(screen.getByRole("button", { name: /주문 접수/ })).toBeEnabled());
  await click(/주문 접수/);
  await user.dblClick(await screen.findByRole("row", { name: /^1 / }));
  await click(/^옵션 변경/);
  await click(/^4인셋트/);
  await click(/^코카콜라1.25L 변경/);
  await click(/^29,900원 적용/);
  await waitFor(() => expect(screen.getByRole("button", { name: "변경 확인" })).toBeEnabled());
  await click(/^변경 확인$/);
  await click(/^변경 저장$/);
  await waitFor(() => expect(screen.queryByRole("dialog", { name: /주문 수정/ })).toBeNull());
  expect(screen.queryByRole("dialog", { name: "주문 상세" })).toBeNull();
  await click(/^1번 상세 보기$/);
  const panel = within(await screen.findByRole("dialog", { name: "주문 상세" }));
  expect(await panel.findByText("53,800원")).toBeVisible();
  expect(panel.getByText("4인셋트")).toBeVisible();
  expect(panel.getByText("불고기피자(L)")).toBeVisible();
});

it("세트로 전환한 뒤 피자 맛을 다시 고르면 이전 맛을 교체하고 견적을 다시 받는다", async () => {
  const user = userEvent.setup();
  renderApp();
  const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
  await click(/^새 주문$/);
  await click(/^콤비네이션피자[(]L[)]/);
  await click(/^4인셋트/);
  await click(/^피자 맛 변경$/);
  const flavors = within(await screen.findByRole("region", { name: "셋트피자 선택" }));
  await user.click(flavors.getByRole("button", { name: /포테이토베이컨/ }));
  await click(/^팬/);
  await click(/^코카콜라1.25L 변경/);
  await click(/^31,900원 담기/);
  const cart = within(screen.getByRole("complementary", { name: "현재 주문" }));
  expect(await cart.findByText(/ㄴ 포테이토베이컨피자/)).toBeVisible();
  expect(cart.queryByText(/ㄴ 콤비네이션피자/)).toBeNull();
});

it("L 메뉴판에서 검색하면 모든 크기와 정확한 건수를 보여주고 지우면 L로 돌아간다", async () => {
  const user = userEvent.setup();
  renderApp();
  await user.keyboard("{F2}");
  const input = await screen.findByRole("searchbox", { name: "전체 메뉴 검색" });
  await user.type(input, "반반피자");
  for (const size of ["R", "L", "F"]) {
    const button = screen.getByRole("button", { name: new RegExp("^반반피자[(]" + size + "[)]") });
    expect(button).toHaveTextContent(size);
  }
  expect(screen.getByText("검색 결과 3개")).toBeVisible();
  await user.type(input, "(R)");
  expect(screen.getByText("검색 결과 1개")).toBeVisible();
  expect(screen.getByRole("button", { name: /^반반피자[(]R[)]/ })).toBeEnabled();
  await user.clear(input);
  expect(screen.getByRole("button", { name: /L 라지/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.queryByRole("button", { name: /^반반피자[(]R[)]/ })).toBeNull();
});

it("한 판의 옵션을 바꾸면 원래 단품을 남기지 않고 세트 한 개만 접수한다", async () => {
  const user = userEvent.setup();
  renderApp();
  const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
  await user.keyboard("{F2}");
  await click(/^불고기피자[(]L[)]/);
  await click(/^팬/);
  await click(/^코카콜라500ml 변경/);
  await click(/^23,900원 담기/);
  await click(/^옵션 변경/);
  await click(/^4인셋트/);
  await click(/^코카콜라1.25L 변경/);
  await click(/^29,900원 적용/);
  const cart = within(screen.getByRole("complementary", { name: "현재 주문" }));
  expect(await cart.findByRole("button", { name: "4인셋트 하나 더하기" })).toBeEnabled();
  expect(cart.queryByRole("button", { name: /불고기피자.*하나 더하기/ })).toBeNull();
  await waitFor(() => expect(screen.getByRole("button", { name: /주문 접수/ })).toBeEnabled());
  await click(/주문 접수/);
  expect(await screen.findByText(/접수 완료 .*29,900원/)).toBeVisible();
});

it.each([1, 2])(
  "등록한 %i판의 옵션 순서만 달라지면 줄을 나누거나 변경으로 처리하지 않는다",
  async (count) => {
    const user = userEvent.setup();
    renderApp();
    const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
    await user.keyboard("{F2}");
    await click(/^불고기피자[(]L[)]/);
    await click(/^팬/);
    await click(/^코카콜라500ml 변경/);
    await click(/^23,900원 담기/);
    if (count === 2) await click(/불고기피자[(]L[)] 하나 더하기/);
    await waitFor(() => expect(screen.getByRole("button", { name: /주문 접수/ })).toBeEnabled());
    await click(/주문 접수/);
    await user.dblClick(await screen.findByRole("row", { name: /^1 / }));
    await click(/^옵션 변경/);
    // 처음에는 음료, 도우 순이다. 같은 음료를 다시 선택해 순서만 바꾼다.
    await click(/^코카콜라500ml 변경/);
    await click(/^23,900원 적용/);
    await screen.findByText(count === 1 ? "기존 23,900원 → 23,900원" : "기존 47,800원 → 47,800원");
    expect(screen.getByRole("button", { name: "변경 확인" })).toBeDisabled();
    expect(screen.getAllByRole("button", { name: "옵션 변경" })).toHaveLength(1);
  },
);

it("도우와 음료를 직접 고르고 세트로 전환하면 호환되지 않는 음료만 다시 선택한다", async () => {
  const user = userEvent.setup();
  renderApp();
  const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
  await user.keyboard("{F2}");
  await click(/^불고기피자[(]L[)]/);
  expect(await screen.findByRole("button", { name: /^팬/ })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.getByRole("button", { name: /^코카콜라500ml 변경/ })).toHaveAttribute(
    "aria-pressed",
    "false",
  );
  expect(screen.getByRole("button", { name: /담기$/ })).toBeDisabled();
  expect(screen.getByText(/도우.*골라 주세요/)).toBeVisible();
  await click(/^팬/);
  expect(screen.getByText(/음료.*골라 주세요/)).toBeVisible();
  await click(/^코카콜라500ml 변경/);
  await screen.findByRole("button", { name: "23,900원 담기" });
  await click(/^4인셋트/);
  expect(screen.getByRole("button", { name: /^팬/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: /담기$/ })).toBeDisabled();
  await click(/^코카콜라1.25L 변경/);
  await screen.findByRole("button", { name: "29,900원 담기" });
  await click(/^단품/);
  expect(await screen.findByRole("button", { name: "23,900원 담기" })).toBeEnabled();
});

it("수정 창에서 두 판 중 한 판을 바꿨다가 되돌리면 한 줄로 합쳐지고 저장할 변경이 없다", async () => {
  const user = userEvent.setup();
  renderApp();
  const click = async (name: RegExp) => user.click(await screen.findByRole("button", { name }));
  await user.keyboard("{F2}");
  await click(/^불고기피자[(]L[)]/);
  await click(/^팬/);
  await click(/^코카콜라500ml 변경/);
  await click(/^23,900원 담기/);
  await click(/불고기피자[(]L[)] 하나 더하기/);
  await waitFor(() => expect(screen.getByRole("button", { name: /주문 접수/ })).toBeEnabled());
  await click(/주문 접수/);
  await user.dblClick(await screen.findByRole("row", { name: /^1 / }));
  await click(/^옵션 변경/);
  await click(/^치즈크러스트 변경/);
  await click(/^27,900원 적용/);
  await screen.findByText("기존 47,800원 → 51,800원");
  await user.click(screen.getAllByRole("button", { name: "옵션 변경" })[1]!);
  await click(/^팬/);
  await click(/^23,900원 적용/);
  await screen.findByText("기존 47,800원 → 47,800원");
  expect(screen.getAllByRole("button", { name: "옵션 변경" })).toHaveLength(1);
  expect(screen.getByRole("button", { name: "변경 확인" })).toBeDisabled();
});
