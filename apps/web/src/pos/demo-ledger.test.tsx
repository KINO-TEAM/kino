import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi } from "vitest";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { DemoSession, demoApi } from "../shared/api/DemoSession";
import { readDemoPages } from "./readDemoPages";

it.each(["순환", "영업일", "건수"])("장부를 완전히 읽지 못하면 거부한다 · %s", async (kind) => {
  const first = {
    business_date: "2026-12-25",
    items: [{ id: "a", business_date: "2026-12-25" }],
    next_cursor: "same",
    summary: { order_count: 2 },
  };
  const second = {
    ...first,
    business_date: kind === "영업일" ? "2026-12-26" : first.business_date,
    next_cursor: kind === "순환" ? "same" : null,
  };
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json(first))
    .mockResolvedValueOnce(Response.json(second));
  await expect(readDemoPages(demoApi("synthetic", fetch), {}, 3, () => true)).rejects.toThrow(
    kind === "건수" ? /건수/ : kind === "순환" ? /다음 주문/ : /영업일/,
  );
  expect(fetch).toHaveBeenCalledTimes(2);
});

it("주 장부에서 다음 페이지 실패 후 복구하고 화면 복귀 전의 느린 조회를 무시한다", async () => {
  const mock = createMockServer();
  mock.loadDemoOrders(3);
  const root = "/v1/stores/" + MOCK_STORE_ID + "/orders";
  const all = await (await mock.fetch(root + "?limit=10")).json();
  const [a, b, c] = all.items;
  let mode: "missing" | "normal" | "slow" = "missing";
  let release!: () => void;
  const slow = new Promise<void>((resolve) => {
    release = resolve;
  });
  let started = 0;
  const fetch = vi.fn(async (url: string) => {
    const params = new URL(url).searchParams;
    if (params.get("limit") === "1") return Response.json(all);
    if (mode === "slow") {
      started++;
      await slow;
      return Response.json({ ...all, items: [c], next_cursor: "old" });
    }
    if (!params.has("cursor")) return Response.json({ ...all, items: [a], next_cursor: "second" });
    return Response.json({ ...all, items: mode === "missing" ? [a, b] : [a, b, c] });
  });
  vi.stubGlobal("fetch", fetch);
  try {
    const user = userEvent.setup();
    const rows = () => document.querySelectorAll("tr[id^=ledger-row-]");
    render(<DemoSession />);
    await user.type(screen.getByLabelText("데모 세션"), "synthetic{Enter}");
    const more = await screen.findByRole("button", { name: "이전 주문 더 보기" });
    expect(rows()).toHaveLength(1);
    await user.click(more);
    expect(await screen.findByText(/주문을 불러오지 못했어요/)).toHaveTextContent("마지막 갱신");
    expect(more).toBeDisabled();
    mode = "normal";
    await user.click(screen.getByRole("button", { name: "다시 시도" }));
    await waitFor(() => expect(rows()).toHaveLength(3));
    mode = "slow";
    await user.click(screen.getByRole("button", { name: "새로고침" }));
    await waitFor(() => expect(started).toBeGreaterThan(0));
    mode = "normal";
    const count = fetch.mock.calls.length;
    fireEvent.focus(window);
    await waitFor(() =>
      expect(fetch.mock.calls.slice(count).some(([url]) => url.includes("cursor=second"))).toBe(
        true,
      ),
    );
    await act(async () => {
      release();
      await slow;
    });
    expect([...rows()].map((tr) => tr.id)).toEqual(
      [a, b, c].map((item) => "ledger-row-" + item.id),
    );
    expect(screen.queryByText("이전 주문 더 보기")).toBeNull();
  } finally {
    release();
    vi.unstubAllGlobals();
  }
});
