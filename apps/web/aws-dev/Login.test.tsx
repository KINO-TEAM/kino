import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi, onTestFinished } from "vitest";
import { createMockServer, MOCK_STORE_ID } from "../src/shared/api/mock/server";
import type { DraftRow } from "../src/pos/deviceDraft";
vi.mock("../src/pos/deviceDraft", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../src/pos/deviceDraft")>();
  const rows = new Map<string, DraftRow>();
  return {
    ...actual,
    createDraftBook: (store: string, actor: string) =>
      actual.createDraftBook(store, actor, async (change) => change(rows)),
  };
});
import { Login } from "./Login";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

test("로그아웃 요청 실패 후 새 로그인은 남은 소유자를 지우고 잠금 해제는 지우지 않는다", async () => {
  // jsdom has no native top layer. Electron verifies native modal focus separately.
  const proto = HTMLDialogElement.prototype;
  const show = Object.getOwnPropertyDescriptor(proto, "showModal");
  const close = Object.getOwnPropertyDescriptor(proto, "close");
  Object.assign(proto, {
    showModal(this: HTMLDialogElement) {
      this.open = true;
    },
    close(this: HTMLDialogElement) {
      this.open = false;
    },
  });
  onTestFinished(() => {
    if (show) Object.defineProperty(proto, "showModal", show);
    else Reflect.deleteProperty(proto, "showModal");
    if (close) Object.defineProperty(proto, "close", close);
    else Reflect.deleteProperty(proto, "close");
  });
  const mock = createMockServer();
  const user = userEvent.setup();
  let owner = false;
  let failLogout = false;
  let wrongUser = false;
  const writes: (string | null)[] = [];
  let savedId = "";
  const lookups: (string | null)[] = [];
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    if (url === "/logout") {
      if (failLogout) {
        failLogout = false;
        throw new Error("lost");
      }
      owner = false;
      return Response.json({});
    }
    if (url === "/login") return Response.json({ challenge: true });
    if (url === "/verify") {
      if (owner && wrongUser) return Response.json({}, { status: 403 });
      owner = true;
      return Response.json({
        store: MOCK_STORE_ID,
        actor: "00000000-0000-4000-8000-0000000000a1",
        expiresAt: Date.now() + 900000,
      });
    }
    if (url.endsWith("/orders") && init.method === "POST") {
      writes.push(new Headers(init.headers).get("idempotency-key"));
      if (writes.length === 1) {
        savedId = (await (await mock.fetch(url, init)).json()).id;
        throw new Error("lost");
      }
    }
    if (url.endsWith("/orders/recover")) {
      lookups.push(new Headers(init.headers).get("idempotency-key"));
      if (lookups.length === 1) return Response.json({}, { status: 401 });
      return mock.fetch(url.replace("/recover", "/" + savedId), { headers: init.headers });
    }
    return mock.fetch(url, init);
  });
  async function login() {
    await user.type(await screen.findByLabelText("매장 이메일"), "user@example.invalid");
    await user.type(screen.getByLabelText("비밀번호"), "sample");
    await user.click(screen.getByRole("button", { name: "로그인" }));
    await user.type(await screen.findByLabelText("인증번호"), "123456");
    await user.click(screen.getByRole("button", { name: "인증하고 매장 열기" }));
  }
  render(<Login />);
  await login();
  await user.click(await screen.findByRole("button", { name: "새 주문" }));
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  await user.click(screen.getByRole("button", { name: /^피클 추가/ }));
  const submit = screen.getByRole("button", { name: /주문 접수/ });
  await waitFor(() => expect(submit).toBeEnabled());
  const logout = screen.getByRole("button", { name: "로그아웃" });
  await user.click(logout);
  expect(confirm).toHaveBeenCalledOnce();
  await user.click(submit);
  await screen.findByText(/접수 결과 미확인/);
  await user.click(submit);
  const dialog = await screen.findByRole("dialog", { name: "세션 잠금" });
  for (const key of ["Escape", "F11", "F12"])
    expect(fireEvent.keyDown(dialog, { key })).toBe(false);
  wrongUser = true;
  await login();
  expect(await screen.findByText(/처음 로그인한 계정/)).toBeVisible();
  wrongUser = false;
  await login();
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  expect(writes).toHaveLength(1);
  await user.click(submit);
  await user.click(await screen.findByRole("button", { name: /번 주문 열기/ }));
  await waitFor(() => expect(submit).not.toBeInTheDocument());
  expect(writes[0]).toBeTruthy();
  expect(lookups).toEqual([writes[0], writes[0]]);
  expect(
    (await (await mock.fetch("/v1/stores/" + MOCK_STORE_ID + "/orders")).json()).items,
  ).toHaveLength(1);
  const clock = vi.spyOn(Date, "now").mockReturnValue(Date.now() + 901000);
  fireEvent.focus(window);
  clock.mockRestore();
  expect(await screen.findByRole("dialog", { name: "세션 잠금" })).toBeVisible();
  failLogout = true;
  confirm.mockReturnValue(true);
  await user.click(screen.getByRole("button", { name: "주문서 닫고 로그아웃" }));
  expect(await screen.findByText(/로그아웃을 확인하지 못했어요/)).toBeVisible();
  wrongUser = true;
  await login();
  expect(await screen.findByRole("button", { name: "새 주문" })).toBeVisible();
});
