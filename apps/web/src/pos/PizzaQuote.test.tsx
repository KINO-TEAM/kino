import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { PizzaQuote } from "./PizzaQuote";
import { formatWon } from "../shared/format";
import type { MenuItem } from "../shared/api/types";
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

async function setup() {
  const api = apiFor();
  const items = (await api.listMenuItems())
    .filter((m) => m.menu_group_id === "a2fb16c0-703e-576f-92eb-b778239388a2")
    .slice(0, 2);
  function view(list: MenuItem[], client = api) {
    return (
      <ApiProvider value={client}>
        <PizzaQuote items={list} groups={[]} close={vi.fn()} />
      </ApiProvider>
    );
  }
  const { rerender } = render(view(items));
  const dialog = within(await screen.findByRole("dialog"));
  const first = items[0]!,
    second = items[1]!;
  const pick = (m: MenuItem) => fireEvent.click(dialog.getByLabelText(m.name));
  const edit = (value: string) =>
    fireEvent.change(dialog.getByLabelText("인상액"), { target: { value } });
  const request = () =>
    fireEvent.click(dialog.getByRole("button", { name: /견적 보기|다시 견적/ }));
  const review = (m: MenuItem) => dialog.getByLabelText(m.name + " 검토");
  const quote = async () => {
    request();
    await dialog.findByText("변경 후");
  };
  pick(first);
  edit("1000");
  return {
    api,
    first,
    second,
    pick,
    edit,
    quote,
    request,
    review,
    dialog,
    refresh: (list = items, client = api) => rerender(view(list, client)),
  };
}

it("항목별 검토는 가격을 쓰지 않고 재견적마다 초기화하며 추가와 제외를 ID로 비교한다", async () => {
  const { api, first, second, pick, edit, quote, review, dialog } = await setup();
  const before = await api.listMenuItems();
  await quote();
  fireEvent.click(review(first));
  expect(dialog.getByText("검토 1/1개")).toBeVisible();
  edit("2000");
  expect(dialog.queryByText("변경 후")).toBeNull();
  pick(second);
  await quote();
  expect(dialog.getByText("직전 견적과 비교")).toBeVisible();
  expect(dialog.getByText("검토 0/2개")).toBeVisible();
  expect(dialog.getByText("+1,000원")).toBeVisible();
  expect(dialog.getByText("추가")).toBeVisible();
  fireEvent.click(review(first));
  fireEvent.click(dialog.getByLabelText("미검토만"));
  expect(dialog.queryByLabelText(first.name + " 검토")).toBeNull();
  expect(review(second)).not.toBeChecked();
  pick(first);
  await quote();
  expect(dialog.getByText("제외 · " + first.name)).toBeVisible();
  expect(dialog.getByText("동일")).toBeVisible();
  expect(await api.listMenuItems()).toEqual(before);
});

it("메뉴가 개정되면 이전 검토를 숨기고 재견적에서 버전·가격·판매처 변경을 함께 보인다", async () => {
  const { api, first, quote, review, dialog, refresh } = await setup();
  await quote();
  fireEvent.click(review(first));
  const next = {
    ...first,
    version: first.version + 1,
    price: { ...first.price, amount: first.price.amount + 500 },
  };
  refresh([next]);
  expect(dialog.queryByText("변경 후")).toBeNull();
  const plan = await api.quotePizzaPrices({
    menu_item_ids: [first.id],
    increase: { amount: 1000, currency: "KRW" },
  });
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce({
    ...plan,
    items: [
      {
        ...plan.items[0]!,
        version: next.version,
        price: next.price,
        new_price: { ...next.price, amount: next.price.amount + 1000 },
        channel: "포장",
        size: "L",
      },
    ],
  });
  await quote();
  expect(review(first)).not.toBeChecked();
  const row = within(dialog.getByRole("table"));
  for (const value of [
    "v" + next.version,
    "이전 v" + first.version,
    "포장 · L",
    "이전 연습 매장 · 레귤러",
    "이전 " + formatWon(first.price),
    "+500원",
  ])
    expect(row.getByText(value)).toBeVisible();
});

it("일부 품목 오류가 있어도 가격과 체크를 남기지 않고 문제가 된 메뉴와 사유를 알린다", async () => {
  const { api, first, second, pick, request, quote, review, dialog } = await setup();
  pick(second);
  await quote();
  fireEvent.click(review(first));
  const plan = await api.quotePizzaPrices({
    menu_item_ids: [first.id, second.id],
    increase: { amount: 1000, currency: "KRW" },
  });
  plan.items[0]!.version++;
  plan.items[1]!.channel = "";
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce(plan);
  request();
  const alert = await dialog.findByRole("alert");
  expect(alert).toHaveTextContent(first.name + " · 메뉴 버전");
  expect(alert).toHaveTextContent(second.name + " · 판매처");
  expect(dialog.queryByText("변경 후")).toBeNull();
  expect(dialog.queryByLabelText(first.name + " 검토")).toBeNull();
});

it("개정 후 이전 메뉴로 되돌려도 늦은 응답은 표시하지 않고 API 전환 시 이전 견적을 버린다", async () => {
  const { api, first, second, quote, dialog, request, refresh, pick, edit } = await setup();
  await quote();
  const plan = await api.quotePizzaPrices({
    menu_item_ids: [first.id],
    increase: { amount: 1000, currency: "KRW" },
  });
  let resolve!: (plan: Awaited<ReturnType<typeof api.quotePizzaPrices>>) => void;
  const pending = new Promise<typeof plan>((done) => {
    resolve = done;
  });
  vi.spyOn(api, "quotePizzaPrices").mockReturnValueOnce(pending);
  request();
  refresh([{ ...first, version: first.version + 1 }, second]);
  refresh();
  await act(async () => resolve(plan));
  expect(dialog.queryByText("변경 후")).toBeNull();
  refresh([first, second], apiFor());
  expect(dialog.getByLabelText(first.name)).not.toBeChecked();
  pick(first);
  edit("1000");
  await quote();
  expect(dialog.queryByText("직전 견적과 비교")).toBeNull();
});

it("누락과 중복은 모두 거절하고 실패한 견적을 비교 기준으로 쓰지 않는다", async () => {
  const { api, first, second, quote, dialog, pick, edit, request } = await setup();
  await quote();
  pick(second);
  edit("2000");
  const duplicate = await api.quotePizzaPrices({
    menu_item_ids: [first.id],
    increase: { amount: 2000, currency: "KRW" },
  });
  duplicate.items.push(duplicate.items[0]!);
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce(duplicate).mockRejectedValueOnce(Error());
  request();
  const alert = await dialog.findByRole("alert");
  expect(alert).toHaveTextContent(first.name + " · 견적이 중복");
  expect(alert).toHaveTextContent(second.name + " · 견적에서 빠졌어요");
  request();
  expect(await dialog.findByRole("alert")).toHaveTextContent("견적을 확인하지 못했어요");
  edit("500");
  await quote();
  expect(dialog.getByText("-500원")).toBeVisible();
  expect(dialog.getByText("추가")).toBeVisible();
});

it("같은 조건으로 다시 조회하면 검토를 초기화하고 가격 불일치와 판매 상태 변경은 거절한다", async () => {
  const { api, first, second, quote, review, dialog, pick, request } = await setup();
  pick(second);
  await quote();
  fireEvent.click(review(first));
  await quote();
  expect(review(first)).not.toBeChecked();
  const result = await api.quotePizzaPrices({
    menu_item_ids: [second.id, first.id],
    increase: { amount: 1000, currency: "KRW" },
  });
  result.items[0]!.new_price.amount++;
  result.items[1]!.new_sale_status = "sold_out";
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce(result);
  request();
  const alert = await dialog.findByRole("alert");
  expect(alert).toHaveTextContent(first.name + " · 판매 상태");
  expect(alert).toHaveTextContent(second.name + " · 변경 가격");
  expect(dialog.queryByRole("table")).toBeNull();
});

it("판매처는 직접 지정하고 크기는 전체 후보로 두며 견적을 선택 범위로만 다시 요청한다", async () => {
  const { api, first, second, pick, quote, dialog } = await setup();
  pick(second);
  const fetch = api.quotePizzaPrices.bind(api);
  const spy = vi.spyOn(api, "quotePizzaPrices").mockImplementation(async (request) => {
    const data = await fetch(request);
    for (const row of data.items)
      if (row.menu_item_id === second.id) {
        row.channel = "배달";
        row.size = "라지";
      }
    return data;
  });
  await quote();
  const subset = dialog.getByRole("button", { name: "선택 범위 재견적" });
  expect(subset).toBeDisabled();
  expect(dialog.getByLabelText("레귤러 크기")).toBeChecked();
  expect(dialog.getByLabelText("라지 크기")).toBeChecked();
  fireEvent.click(dialog.getByLabelText("연습 매장 판매처"));
  fireEvent.click(subset);
  await dialog.findByText("제외 · " + second.name);
  expect(spy.mock.calls.at(-1)?.[0].menu_item_ids).toEqual([first.id]);
  expect(dialog.getByLabelText(first.name + " 검토")).not.toBeChecked();
});

it("재견적 중 판매처 매핑이 바뀌면 검토 대상으로 사용하지 않는다", async () => {
  const { api, first, quote, dialog } = await setup();
  await quote();
  const data = await api.quotePizzaPrices({
    menu_item_ids: [first.id],
    increase: { amount: 1000, currency: "KRW" },
  });
  data.items[0]!.channel = "다른 판매처";
  vi.spyOn(api, "quotePizzaPrices").mockResolvedValueOnce(data);
  fireEvent.click(dialog.getByLabelText("연습 매장 판매처"));
  fireEvent.click(dialog.getByRole("button", { name: "선택 범위 재견적" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("판매처");
  expect(dialog.queryByText("변경 후")).toBeNull();
});

it("영업일 품절 계획은 자동 판매나 매출 변경 없이 다음 확인 시각을 표시한다", async () => {
  const api = apiFor();
  render(
    <ApiProvider value={api}>
      <MenuAdminScreen />
    </ApiProvider>,
  );
  const field = await screen.findByLabelText("메뉴 품절 기간");
  expect(field).toHaveValue("manual");
  fireEvent.change(field, { target: { value: "today" } });
  const item = (await api.listMenuItems()).find((m) => m.sale_status === "on_sale")!;
  const write = vi.spyOn(api, "updateMenuItem");
  fireEvent.click(screen.getAllByRole("button", { name: item.name + " 품절로 바꾸기" })[0]!);
  expect(await screen.findByText(/05:00 판매 재개 확인/)).toBeVisible();
  expect(write).toHaveBeenCalledTimes(1);
  expect(field).toHaveValue("manual");
});

it("품절 기한을 다시 읽을 수 없는 새 화면은 직접 해제로 단정하지 않는다", async () => {
  const api = apiFor();
  const item = (await api.listMenuItems()).find((m) => m.sale_status === "on_sale")!;
  await api.updateMenuItem(item.id, item.version, { sale_status: "sold_out" });
  render(
    <ApiProvider value={api}>
      <MenuAdminScreen />
    </ApiProvider>,
  );
  const button = await screen.findByRole("button", { name: item.name + " 판매로 바꾸기" });
  expect(button.parentElement).toHaveTextContent("기한 미확인");
});

it("연습 매장이 아닌 연결은 브라우저에만 보관하는 품절 기간을 제공하지 않는다", async () => {
  const api = { ...apiFor(), storeId: "00000000-0000-4000-8000-000000000002" };
  render(
    <ApiProvider value={api}>
      <MenuAdminScreen />
    </ApiProvider>,
  );
  expect(await screen.findByRole("button", { name: "피자 가격 견적" })).toBeVisible();
  expect(screen.queryByLabelText("메뉴 품절 기간")).toBeNull();
});
