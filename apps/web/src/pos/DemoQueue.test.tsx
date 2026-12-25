import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiProvider } from "../shared/api/context";
import { demoApi } from "../shared/api/DemoSession";
import { DemoQueue } from "./DemoQueue";

const day = "2026-12-24";
const row = {
  id: "00000000-0000-4000-8000-000000000012",
  business_date: day,
  order_no: 12,
  ordered_at: "2026-12-24T09:30:00Z",
  channel: "pos",
  status: "accepted",
  fulfillment_type: "takeout",
  item_lines: [{ name: "피자", quantity: 2 }],
};
const next = { ...row, id: "00000000-0000-4000-8000-000000000013", order_no: 13 };
const detail = {
  ...row,
  contact: { name: "개인정보" },
  memo: "비밀",
  items: [
    {
      id: "a",
      name: "콤비네이션",
      quantity: 2,
      selected_options: [{ name: "기본 팬", price_delta: { amount: 0 }, quantity: 1 }],
    },
  ],
};
function page(items: (typeof row)[], cursor: string | null = null) {
  return { business_date: day, items, next_cursor: cursor };
}
function setup(...responses: unknown[]) {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
    Response.json(responses.shift()),
  );
  const user = userEvent.setup();
  render(
    <ApiProvider value={demoApi("fixture", fetch)}>
      <DemoQueue back={() => {}} />
    </ApiProvider>,
  );
  return { fetch, user };
}
it("포장 접수분만 읽고 다음 페이지에도 영업일을 고정한다", async () => {
  const { user, fetch } = setup(
    page([row, { ...next, channel: "baemin" }], "after"),
    page([next]),
    detail,
  );
  const button = await screen.findByRole("button", { name: /12번/ });
  expect(screen.queryByRole("button", { name: /13번/ })).toBeNull();
  await user.click(screen.getByText("다음 주문 보기"));
  expect(await screen.findByRole("button", { name: /13번/ })).toBeVisible();
  expect(fetch.mock.calls[1]?.[0]).toContain("business_date=" + day);
  expect(fetch.mock.calls[1]?.[0]).toContain("cursor=after");
  await user.click(button);
  expect(await screen.findByText("기본 팬")).toBeVisible();
  expect(screen.getByText("콤비네이션").parentElement).toHaveTextContent("2개");
  expect(screen.queryByText(/개인정보|비밀|수금|조리 중/)).toBeNull();
  expect(fetch.mock.calls.every(([, init]) => (init?.method ?? "GET") === "GET")).toBe(true);
});
it.each([
  { id: next.id },
  { business_date: "2026-12-23" },
  { channel: "baemin" },
  { fulfillment_type: "delivery" },
])("같은 번호라도 상세가 다르면 숨긴다 %o", async (change) => {
  const { user } = setup(page([row]), { ...detail, ...change });
  await user.click(await screen.findByRole("button", { name: /12번/ }));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText("기본 팬")).toBeNull();
});
it("빈 장부는 상세 요청을 보내지 않는다", async () => {
  const { fetch } = setup(page([]));
  expect(await screen.findByText("접수된 포장 주문이 없어요.")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
});
