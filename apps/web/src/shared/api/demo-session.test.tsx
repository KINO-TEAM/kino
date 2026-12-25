import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { DemoSession, demoApi } from "./DemoSession";
import { createMockServer, MOCK_STORE_ID } from "./mock/server";
import { NetworkError } from "./client";

const root = "http://127.0.0.1:8197/v1/stores/00000000-0000-0000-0000-000000000001";

it("세션 실패 후 다시 인증하고 장부에서 연결을 종료한다", async () => {
  const mock = createMockServer();
  const fetch = vi
    .fn((url: string, init?: RequestInit) =>
      mock.fetch(url.replace(root, "/v1/stores/" + MOCK_STORE_ID), init),
    )
    .mockResolvedValueOnce(Response.json({ detail: "denied" }, { status: 401 }));
  vi.stubGlobal("fetch", fetch);
  try {
    const user = userEvent.setup();
    render(<DemoSession />);
    const field = screen.getByLabelText("데모 세션");
    expect(field).toHaveAttribute("type", "password");
    expect(field).toHaveAttribute("name", "demo-session");
    await user.type(field, "invalid{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("세션");
    expect(screen.getByLabelText("데모 세션")).toHaveValue("");
    expect(screen.queryByText("새 주문")).toBeNull();
    await user.type(screen.getByLabelText("데모 세션"), "synthetic-A{Enter}");
    const exit = await screen.findByRole("button", { name: "연결 종료" });
    expect(screen.getByText("피자뉴스 · Supabase 데모")).toBeVisible();
    expect(screen.queryByText(/로컬 Core/)).toBeNull();
    expect(fetch.mock.calls.length).toBeGreaterThan(2);
    for (const [url, init] of fetch.mock.calls.slice(1)) {
      expect(url.startsWith(root + "/orders?")).toBe(true);
      expect(url).not.toContain("synthetic-A");
      expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer synthetic-A");
      expect(init).toMatchObject({
        mode: "cors",
        redirect: "error",
        credentials: "omit",
        cache: "no-store",
      });
    }
    await user.click(exit);
    expect(screen.getByLabelText("데모 세션")).toHaveValue("");
  } finally {
    vi.unstubAllGlobals();
  }
});

it("주문 저장 실패를 그대로 전달한다", async () => {
  const transport = vi.fn().mockRejectedValue(new Error("offline"));
  const api = demoApi("synthetic-A", transport);
  expect(api.local).toBe(true);
  await expect(
    api.createOrder({ items: [{ menu_item_id: "fixture", quantity: 1 }] }, "same"),
  ).rejects.toBeInstanceOf(NetworkError);
  expect(transport).toHaveBeenCalledExactlyOnceWith(
    root + "/orders",
    expect.objectContaining({ method: "POST" }),
  );
});
