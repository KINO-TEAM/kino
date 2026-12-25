import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { act, fireEvent, waitFor, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { ApiProvider } from "../shared/api/context";
import { DemoSession, demoApi } from "../shared/api/DemoSession";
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
  return {
    business_date: day,
    items,
    next_cursor: cursor,
    summary: { by_fulfillment: [{ fulfillment_type: "takeout", order_count: items.length }] },
  };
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
    page([row], "after"),
    page([row, next]),
    detail,
  );
  const button = await screen.findByRole("button", { name: /12번/ });
  expect(screen.queryByRole("button", { name: /13번/ })).toBeNull();
  await user.click(screen.getByText("다음 주문 보기"));
  expect(await screen.findByRole("button", { name: /13번/ })).toBeVisible();
  expect(fetch.mock.calls[2]?.[0]).toContain("business_date=" + day);
  expect(fetch.mock.calls[2]?.[0]).toContain("cursor=after");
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
  expect(await screen.findByText("매장 직접 포장 접수분이 없어요.")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("뒤 페이지 누락은 마지막 성공과 구분하고 다시 읽어 중복을 제거한다", async () => {
  const first = page([row], "after");
  const missing = {
    ...page([row]),
    summary: { by_fulfillment: [{ fulfillment_type: "takeout", order_count: 2 }] },
  };
  const { user } = setup(first, first, missing, first, page([row, next]));
  await user.click(await screen.findByText("다음 주문 보기"));
  expect(await screen.findByRole("alert")).toHaveTextContent("마지막 조회");
  expect(screen.getByText(/마지막 갱신/)).toBeVisible();
  expect(screen.queryByText(/매장 직접 포장 접수분이 없어요/)).toBeNull();
  await user.click(screen.getByText("다시 시도"));
  expect(await screen.findByRole("button", { name: /13번/ })).toBeVisible();
  expect(screen.getAllByRole("button", { name: /12번/ })).toHaveLength(1);
  expect(screen.queryByRole("alert")).toBeNull();
  await user.click(screen.getByText("새로고침"));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.getByRole("button", { name: /13번/ })).toBeDisabled();
});
it("이전 영업일의 지연 응답은 최신 장부를 덮지 않는다", async () => {
  let release!: (r: Response) => void;
  const slow = new Promise<Response>((resolve) => {
    release = resolve;
  });
  const fetch = vi
    .fn()
    .mockReturnValueOnce(slow)
    .mockResolvedValueOnce(
      Response.json({
        ...page([next]),
        business_date: "2026-12-25",
        items: [{ ...next, business_date: "2026-12-25" }],
      }),
    );
  const api = demoApi("fixture", fetch);
  const view = (key: number) => (
    <ApiProvider value={api}>
      <DemoQueue refreshKey={key} back={() => {}} />
    </ApiProvider>
  );
  const { rerender } = render(view(0));
  rerender(view(1));
  expect(await screen.findByRole("button", { name: /13번/ })).toBeVisible();
  await act(async () => {
    release(Response.json(page([row])));
    await slow;
  });
  expect(screen.queryByRole("button", { name: /12번/ })).toBeNull();
  expect(screen.getByText(/2026-12-25/)).toBeVisible();
});
it("화면 복귀로 목록을 읽고 만료 시 숨긴다", async () => {
  const mock = createMockServer();
  let denied = false;
  const fetch = vi.fn(async (url: string, init?: RequestInit) =>
    denied
      ? new Response(null, { status: 401 })
      : mock.fetch(
          url.replace(
            "http://127.0.0.1:8197/v1/stores/00000000-0000-0000-0000-000000000001",
            "/v1/stores/" + MOCK_STORE_ID,
          ),
          init,
        ),
  );
  vi.stubGlobal("fetch", fetch);
  try {
    const user = userEvent.setup();
    render(<DemoSession />);
    await user.type(screen.getByLabelText("데모 세션"), "synthetic{Enter}");
    await user.click(await screen.findByRole("button", { name: "오더 대기창 크게 보기" }));
    await screen.findByText("매장 직접 포장 접수분이 없어요.");
    const before = fetch.mock.calls.length;
    fireEvent.focus(window);
    await waitFor(() => expect(fetch.mock.calls.length).toBeGreaterThan(before));
    denied = true;
    fireEvent(document, new Event("visibilitychange"));
    expect(await screen.findByLabelText("데모 세션")).toHaveValue("");
    expect(screen.queryByText("포장 접수 내역")).toBeNull();
  } finally {
    vi.unstubAllGlobals();
  }
});

it("처음 읽기에 실패하면 빈 장부 대신 다시 시도할 수 있다", async () => {
  const { user, fetch } = setup(null, page([row]));
  expect(await screen.findByRole("alert")).toBeVisible();
  expect(screen.queryByText(/접수분이 없어요/)).toBeNull();
  await user.click(screen.getByText("다시 시도"));
  expect(await screen.findByRole("button", { name: /12번/ })).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
});
