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

it("복구 라우트가 꺼져도 최초 키를 유지하고 매장 접근이 거부되면 연결을 끊는다", async () => {
  const drafts = await import("../../pos/deviceDraft");
  const actor = crypto.randomUUID();
  const payload = btoa(
    JSON.stringify({
      iss: "kino-dev",
      aud: "kino-core-api",
      exp: Math.floor(Date.now() / 1000) + 60,
      sub: actor,
    }),
  );
  const rows = new Map<string, import("../../pos/deviceDraft").DraftRow>();
  const book = drafts.createDraftBook(localStores.A, actor, async (change) => change(rows));
  const sheet = book.sheet();
  const body = { items: [{ menu_item_id: crypto.randomUUID(), quantity: 1 }] };
  const key = crypto.randomUUID();
  await sheet.edit(body);
  await sheet.begin(body, key);
  const create = vi.spyOn(drafts, "createDraftBook").mockReturnValue(book);
  const mock = createMockServer();
  const calls: string[] = [];
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/orders/recover")) {
      calls.push(new Headers(init?.headers).get("Idempotency-Key")!);
      return Response.json(
        { status: 404, code: calls.length === 1 ? "HTTP_404" : "STORE_NOT_FOUND" },
        { status: 404 },
      );
    }
    return mock.fetch(url.replace("/__kino_core", ""), init);
  });
  try {
    render(<LocalSession />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("개발용 토큰"), "x." + payload + ".x{Enter}");
    const lookup = () => screen.findByRole("button", { name: /접수 결과 조회/ });
    await user.click(await lookup());
    await waitFor(() => expect(calls).toEqual([key]));
    await user.click(await lookup());
    expect(await screen.findByLabelText("개발용 토큰")).toBeVisible();
    expect(calls).toEqual([key, key]);
    expect(await sheet.pending()).toEqual({ key, body });
  } finally {
    create.mockRestore();
    vi.unstubAllGlobals();
  }
});
