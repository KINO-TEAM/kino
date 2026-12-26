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

function draftFixture() {
  const mock = createMockServer();
  const rows = new Map<string, DraftRow>();
  let epoch = 0;
  let unavailable = false;
  const api = localApi("A", "fixture", async (url, init) => {
    if (url.endsWith("/orders/recover"))
      return Response.json({ code: "HTTP_404", status: 404 }, { status: 404 });
    if (url.endsWith("/orders") && init?.method === "POST") throw Error("offline");
    return mock.fetch(url.replace("/__kino_core", ""), init);
  });
  const create = vi.spyOn(api, "createOrder");
  const book = createDraftBook(api.storeId, crypto.randomUUID(), async (change) => {
    if (unavailable) throw Error("locked");
    return change(rows);
  });
  const view = () => (
    <ApiProvider value={api}>
      <App localStore="A" device={{ book, restored: [], epoch: () => epoch }} />
    </ApiProvider>
  );
  const mounted = render(view());
  const user = userEvent.setup();
  const click = async (name: RegExp) => {
    const button = await screen.findByRole("button", { name });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
  };
  const add = async () => {
    await click(/^새 주문$/);
    await click(/음료 & 소스/);
    await click(/^피클 추가/);
  };
  return {
    book,
    create,
    click,
    add,
    lock: () => {
      unavailable = true;
    },
    resume: () => {
      unavailable = false;
      epoch++;
      mounted.rerender(view());
    },
  };
}

it("미도달 후 복구 경로 404는 키를 보관하고 장부 대조와 폐기 확인 뒤에만 새로 입력한다", async () => {
  const { book, create, click, add } = draftFixture();
  await add();
  await click(/포장 주문 접수/);
  await click(/접수 결과 조회/);
  await screen.findByText(/조회 실패/);
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  try {
    await click(/장부 대조 후 폐기/);
    expect((await book.list())[0]?.key).toBe(create.mock.calls[0]?.[1]);
    await click(/장부 대조 후 폐기/);
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /접수 결과 조회/ })).toBeNull(),
    );
    expect(await book.list()).toEqual([]);
    await add();
    await click(/포장 주문 접수/);
    await screen.findByText(/접수 결과 미확인/);
    expect(create).toHaveBeenCalledTimes(2);
    expect(create.mock.calls[1]?.[1]).not.toBe(create.mock.calls[0]?.[1]);
  } finally {
    confirm.mockRestore();
  }
});

it("같은 주문서에서 재인증 후 저장을 재시도하고 닫을 때 초안을 폐기할 수 있다", async () => {
  const { book, create, click, add, lock, resume } = draftFixture();
  lock();
  await add();
  await screen.findByText(/기기에 초안을 저장/);
  resume();
  await waitFor(async () => expect(await book.list()).toHaveLength(1));
  await click(/닫기 F12/);
  await click(/^초안 폐기$/);
  await waitFor(async () => expect(await book.list()).toEqual([]));
  expect(create).not.toHaveBeenCalled();
});

it("보관하고 닫으면 재접속할 초안을 남긴다", async () => {
  const { book, click, add } = draftFixture();
  await add();
  await click(/닫기 F12/);
  await click(/^초안 보관$/);
  await waitFor(async () => expect(await book.list()).toMatchObject([{ key: null }]));
});

it("조회 직전 기기 접근이 끊겨도 재인증하면 같은 키로 조회만 한다", async () => {
  const { book, create, click, add, lock, resume } = draftFixture();
  await add();
  await click(/포장 주문 접수/);
  await screen.findByText(/접수 결과 미확인/);
  lock();
  await click(/접수 결과 조회/);
  await screen.findByText(/기기에 초안을 저장/);
  resume();
  await click(/접수 결과 조회/);
  await screen.findByText(/접수 결과 미확인/);
  expect(create).toHaveBeenCalledTimes(1);
  expect((await book.list())[0]?.key).toBe(create.mock.calls[0]?.[1]);
});
