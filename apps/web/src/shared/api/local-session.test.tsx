import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { LocalSession } from "./LocalSession";
import { localStores } from "./local";

it("매장 A로 매장 B의 인증을 보내면 입력을 지우고 장부나 연습 데이터를 열지 않는다", async () => {
  const fetch = vi.fn(async (path: string, init?: RequestInit) => {
    const token = new Headers(init?.headers).get("Authorization");
    const valid = path.includes(localStores.B) && token === "Bearer synthetic-B";
    return Response.json(
      valid ? { items: [] } : { code: "STORE_NOT_FOUND", status: 404, detail: "매장 확인" },
      { status: valid ? 200 : 404 },
    );
  });
  vi.stubGlobal("fetch", fetch);
  try {
    const user = userEvent.setup();
    render(<LocalSession />);
    const token = screen.getByLabelText("개발용 토큰");
    await user.type(token, "synthetic-B");
    await user.click(screen.getByRole("button", { name: "매장 열기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("연결할 수 없어요");
    expect(token).toHaveValue("");
    expect(screen.queryByRole("button", { name: "새 주문" })).toBeNull();
    await waitFor(() => expect(fetch).toHaveBeenCalledOnce());
    expect(fetch.mock.calls[0]![0]).toContain(localStores.A);
    expect(new Headers(fetch.mock.calls[0]![1]?.headers).get("Authorization")).toBe(
      "Bearer synthetic-B",
    );
    expect(fetch.mock.calls[0]![0]).not.toContain("synthetic-B");
  } finally {
    vi.unstubAllGlobals();
  }
});
