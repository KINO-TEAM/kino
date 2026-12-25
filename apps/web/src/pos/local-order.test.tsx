import { render, screen, waitFor, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { App } from "../App";
import { ApiProvider } from "../shared/api/context";
import { localApi } from "../shared/api/local";
import { demoApi } from "../shared/api/DemoSession";
import type { FetchLike } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

it.each(["응답 유실", "JSON 잘림", "데모 응답 유실"])(
  "%s 뒤 주문서를 잠그고 처음 키로 한 건만 확인한다",
  async (mode) => {
    const mock = createMockServer();
    const sent: { key: string | null; body: unknown }[] = [];
    let release!: () => void;
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const demo = mode === "데모 응답 유실";
    const transport: FetchLike = async (input, init) => {
      const path = demo
        ? input.replace(
            "http://127.0.0.1:8197/v1/stores/00000000-0000-0000-0000-000000000001",
            "/v1/stores/" + MOCK_STORE_ID,
          )
        : input.replace("/__kino_core", "");
      if (init?.method !== "POST" || !path.endsWith("/orders")) return mock.fetch(path, init);
      sent.push({ key: new Headers(init.headers).get("Idempotency-Key"), body: init.body });
      if (sent.length === 2)
        return Response.json(
          { status: 503, code: "WRITE_UNAVAILABLE", detail: "재확인 중단" },
          { status: 503 },
        );
      const saved = await mock.fetch(path, init);
      if (sent.length > 1) return saved;
      await wait;
      if (mode !== "JSON 잘림") throw new Error("offline");
      return new Response("{", { status: 201 });
    };
    const api = demo ? demoApi("synthetic", transport) : localApi("A", "dev", transport);
    const user = userEvent.setup();
    render(
      <ApiProvider value={api}>
        <App localStore="A" />
      </ApiProvider>,
    );
    expect(screen.queryByText("연습 모드")).toBeNull();
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
    const item = screen.getByRole("button", { name: /^피클 추가/ });
    await user.click(item);
    const submit = screen.getByRole("button", { name: /주문 접수/ });
    await waitFor(() => expect(submit).toBeEnabled());
    act(() => {
      submit.click();
      submit.click();
    });
    expect(submit).toBeDisabled();
    expect(sent).toHaveLength(1);
    release();
    expect(await screen.findByText(/연결이 끊겨 저장/)).toBeVisible();
    expect(sent).toHaveLength(1);
    const saved = (await api.listOrders()).items;
    expect(saved).toHaveLength(1);
    expect(saved[0]?.fulfillment_type).toBe("takeout");
    expect(screen.getByRole("button", { name: /주문 초기화/ })).toBeDisabled();
    const leave = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leave);
    expect(leave.defaultPrevented).toBe(true);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    try {
      await user.click(screen.getByRole("button", { name: /닫기 F12/ }));
      expect(confirm).toHaveBeenCalledOnce();
      expect(submit).toBeEnabled();
    } finally {
      confirm.mockRestore();
    }
    await user.click(submit);
    await screen.findByText("재확인 중단");
    expect(screen.getByRole("button", { name: /주문 초기화/ })).toBeDisabled();
    await user.click(submit);
    await waitFor(() => expect(screen.queryByRole("region", { name: "주문서 창" })).toBeNull());
    expect(sent[0]?.key).toBeTruthy();
    expect(sent).toEqual([sent[0], sent[0], sent[0]]);
    expect((await api.listOrders()).items).toEqual(saved);
    const after = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(after);
    expect(after.defaultPrevented).toBe(false);
  },
);

it.each(["WRITE_UNAVAILABLE", "WRITE_NOT_COMMITTED", "INTERNAL_ERROR"])(
  "%s의 접수 확정 여부에 따라 주문서 잠금을 구분한다",
  async (code) => {
    const mock = createMockServer();
    const api = localApi("A", "dev", async (input, init) => {
      if (init?.method === "POST" && input.endsWith("/orders")) {
        const status = code === "INTERNAL_ERROR" ? 500 : 503;
        return Response.json({ status, code, detail: "접수 확인 필요" }, { status });
      }
      return mock.fetch(input.replace("/__kino_core", ""), init);
    });
    const user = userEvent.setup();
    render(
      <ApiProvider value={api}>
        <App localStore="A" />
      </ApiProvider>,
    );
    await user.click(screen.getByRole("button", { name: "새 주문" }));
    await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
    await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
    const submit = screen.getByRole("button", { name: /주문 접수/ });
    await waitFor(() => expect(submit).toBeEnabled());
    await user.click(submit);
    await screen.findByText("접수 확인 필요");
    if (code === "INTERNAL_ERROR") {
      expect(screen.getByRole("button", { name: /주문 초기화/ })).toBeDisabled();
      return;
    }
    expect(screen.getByRole("button", { name: /주문 초기화/ })).toBeEnabled();
  },
);
