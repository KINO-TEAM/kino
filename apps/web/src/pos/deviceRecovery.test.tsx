import { render, screen, waitFor, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { App } from "../App";
import { ApiProvider } from "../shared/api/context";
import { localApi } from "../shared/api/local";
import { createMockServer } from "../shared/api/mock/server";
import { createDraftBook, type DraftRow } from "./deviceDraft";
import type { Order } from "../shared/api/types";

it("응답 유실과 재로그인 후에는 처음 키로만 조회하고, 다른 사용자·개정·품목은 열지 않는다", async () => {
  const mock = createMockServer();
  const rows = new Map<string, DraftRow>();
  const creates: RequestInit[] = [],
    reads: RequestInit[] = [];
  let saved!: Order;
  const api = localApi("A", "fixture", async (url, init) => {
    const path = url.replace("/__kino_core", "");
    if (init?.method === "POST" && path.endsWith("/orders")) {
      creates.push(init);
      expect(rows.size).toBe(1);
      const result = await (await mock.fetch(path, init)).json();
      saved = await (await mock.fetch(path + "/" + result.id, { headers: init.headers })).json();
      throw Error("lost");
    }
    if (path.endsWith("/orders/recover")) {
      reads.push(init!);
      if (reads.length === 1) return Response.json({}, { status: 409 });
      if (reads.length === 2) return Response.json({ ...saved, version: 2 });
      if (reads.length === 3)
        return Response.json({
          ...saved,
          created_by: { actor_type: "user", actor_id: crypto.randomUUID() },
        });
      if (reads.length === 4) return Response.json({ ...saved, items: [] });
      return Response.json(saved);
    }
    return mock.fetch(path, init);
  });
  const user = userEvent.setup();
  const connect = async () => {
    const book = createDraftBook(
      api.storeId,
      "00000000-0000-4000-8000-0000000000a1",
      async (change) => change(rows),
    );
    return render(
      <ApiProvider value={api}>
        <App localStore="A" device={{ book, restored: await book.list(), epoch: () => 0 }} />
      </ApiProvider>,
    );
  };
  const first = await connect();
  await user.click(screen.getByRole("button", { name: "새 주문" }));
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
  const send = screen.getByRole("button", { name: /주문 접수/ });
  await waitFor(() => expect(send).toBeEnabled());
  act(() => {
    send.click();
    send.click();
  });
  await screen.findByRole("button", { name: /접수 결과 조회/ });
  first.unmount();
  const quote = vi.spyOn(api, "quoteOrder");
  await connect();
  for (let i = 0; i < 5; i++) {
    const button = await screen.findByRole("button", { name: /접수 결과 조회/ });
    await waitFor(() => expect(button).toBeEnabled());
    expect(reads).toHaveLength(i);
    expect(screen.queryByRole("button", { name: /포장 주문 접수/ })).toBeNull();
    await user.click(button);
  }
  const open = await screen.findByRole("button", { name: /번 주문 열기/ });
  expect(rows.size).toBe(0);
  expect(quote).not.toHaveBeenCalled();
  expect(creates).toHaveLength(1);
  for (const init of reads) {
    expect(init.body).toBe(creates[0]!.body);
    expect(new Headers(init.headers).get("Idempotency-Key")).toBe(
      new Headers(creates[0]!.headers).get("Idempotency-Key"),
    );
  }
  await user.click(open);
  expect(
    await screen.findByText("#" + saved.order_no, { selector: ".receipt__turn" }),
  ).toBeVisible();
});
