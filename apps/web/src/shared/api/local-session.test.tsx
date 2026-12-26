import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { createMockServer } from "./mock/server";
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

it("Core가 인증한 계정이어도 암호화 저장소가 없으면 평문 저장이나 접수를 하지 않는다", async () => {
  const payload = btoa(
    JSON.stringify({
      iss: "kino-dev",
      aud: "kino-core-api",
      exp: Math.floor(Date.now() / 1000) + 60,
      sub: crypto.randomUUID(),
    }),
  );
  const mock = createMockServer();
  const fetch = vi.fn((url: string, init?: RequestInit) =>
    mock.fetch(url.replace("/__kino_core", ""), init),
  );
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("indexedDB", undefined);
  try {
    render(<LocalSession />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("개발용 토큰"), "x." + payload + ".x{Enter}");
    await user.click(await screen.findByRole("button", { name: "새 주문" }));
    expect(await screen.findByText(/기기에 초안을 저장/)).toBeVisible();
    expect(screen.getByRole("button", { name: /포장 주문 접수/ })).toBeDisabled();
    expect(JSON.stringify(localStorage)).not.toContain(payload);
  } finally {
    vi.unstubAllGlobals();
  }
});
