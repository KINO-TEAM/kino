// @vitest-environment-options { "url": "https://store.invalid/" }
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it } from "vitest";
import { App } from "../App";
import { ApiProvider } from "../shared/api/context";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

it.each([false, true])(
  "단절 후 초안과 복구 대기를 구분하고 자동 접수하지 않는다 (접수 중 %s)",
  async (sending) => {
    const mock = createMockServer();
    const end = new AbortController();
    let orders = 0;
    const api = createApiClient({
      local: true,
      storeId: MOCK_STORE_ID,
      baseUrl: "",
      token: "fixture",
      registered: {
        session: crypto.randomUUID(),
        expiresAt: Date.now() + 60000,
        logout: end.signal,
      },
      fetch: async (url, init) => {
        if (url.endsWith("/orders") && init?.method === "POST") {
          orders++;
          throw Error("lost");
        }
        if (url.includes("/desk/")) throw Error("offline");
        return mock.fetch(url, init);
      },
    });
    render(
      <ApiProvider value={api}>
        <App />
      </ApiProvider>,
    );
    const button = (name: RegExp) => screen.getByRole("button", { name });
    fireEvent.click(button(/^새 주문$/));
    fireEvent.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
    const item = button(/^피클 추가/);
    const submit = button(/주문 접수/);
    if (sending) {
      fireEvent.click(item);
      await waitFor(() => expect(submit).toBeEnabled());
      fireEvent.click(submit);
      await screen.findByText(/접수 복구 대기/);
    } else {
      await act(async () => {
        await expect(
          api.desk!.reservation(crypto.randomUUID(), new AbortController().signal),
        ).rejects.toThrow();
      });
      fireEvent.click(item);
      fireEvent.click(item);
    }
    expect(screen.getByText(/마지막 메뉴/)).toBeVisible();
    expect(submit).toBeDisabled();
    fireEvent.keyDown(document.body, { key: "F11" });
    fireEvent.click(button(/다시 연결/));
    await waitFor(() => expect(screen.queryByText(/마지막 메뉴/)).toBeNull());
    if (sending) expect(submit).toBeDisabled();
    else await waitFor(() => expect(submit).toBeEnabled());
    expect(orders).toBe(Number(sending));
    act(() => end.abort());
    expect(screen.queryByText(/피클 추가/)).toBeNull();
  },
);
