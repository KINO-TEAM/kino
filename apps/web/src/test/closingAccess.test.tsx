import { closingSample } from "../shared/api/closing";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { ClosingPreview } from "../pos/ClosingPreview";
import { PracticeAccess, type ClosingSession } from "../pos/closingAccess";
import { SettingsProvider } from "../shared/settings";
import { PracticeApp, createPracticeSession } from "../PracticeApp";
import type { ClosingResult } from "../shared/api/types";

function drill() {
  const { api } = createPracticeSession();
  const ask = vi.fn();
  const session: ClosingSession = {
    store: api.storeId,
    actor: "owner",
    status: "challenge",
    disclosure: "orders",
    confirm: ask,
    epoch: 1,
  };
  const show = (state: ClosingSession) => (
    <PracticeAccess.Provider value={state}>
      <ClosingPreview api={api} />
    </PracticeAccess.Provider>
  );
  const view = render(show(session));
  return {
    api,
    ask,
    change: (patch: Partial<ClosingSession>) =>
      view.rerender(show({ ...session, status: "verified", ...patch })),
  };
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
it("requires explicit confirmation, hides totals and keeps the draft only until sign-out", async () => {
  const { api, ask, change } = drill();
  const compare = vi.spyOn(api, "previewClosing");
  click("추가 확인");
  expect(ask).toHaveBeenCalledOnce();
  expect(compare).not.toHaveBeenCalled();
  change({});
  click("합계 직접 입력");
  fireEvent.change(screen.getByLabelText("POS 장부"), { target: { value: "24900" } });
  fireEvent.change(screen.getByLabelText("비교 자료"), { target: { value: "25300" } });
  click("합계 비교");
  expect(await screen.findByText("+400원")).toBeVisible();
  change({ status: "expired" });
  expect(screen.queryByText("+400원")).toBeNull();
  expect(screen.queryByRole("textbox")).toBeNull();
  change({ epoch: 2 });
  expect(screen.getByLabelText("POS 장부")).toHaveValue("24900");
  expect(screen.queryByText("+400원")).toBeNull();
  change({ status: "revoked" });
  expect(screen.queryByRole("button")).toBeNull();
  change({ epoch: 3 });
  expect(screen.queryByDisplayValue("24900")).toBeNull();
});
it("never shows a different store or stale in-flight answer", async () => {
  const { api, change } = drill();
  change({ store: "B" });
  expect(screen.queryByRole("button")).toBeNull();
  change({});
  let finish!: (result: ClosingResult) => void;
  api.previewClosing = () =>
    new Promise((resolve) => {
      finish = resolve;
    });
  click("합성 주문 비교");
  change({ status: "expired" });
  change({ epoch: 2 });
  await act(async () =>
    finish({ scope: "totals", base_total: 24900, other_total: 25300, delta: 400 }),
  );
  expect(screen.queryByText("+400원")).toBeNull();
});

it("clears an expired user's draft before a different user verifies", () => {
  const { change } = drill();
  change({});
  click("합계 직접 입력");
  fireEvent.change(screen.getByLabelText("POS 장부"), { target: { value: "24900" } });
  change({ status: "expired" });
  change({ actor: "second", epoch: 2 });
  expect(screen.queryByDisplayValue("24900")).toBeNull();
  expect(screen.getByRole("button", { name: "합성 주문 비교" })).toBeVisible();
});

it("gates the mounted sales header until a fresh same-store response", async () => {
  const practice = createPracticeSession();
  const { api } = practice;
  const read = vi.spyOn(api, "listOrders");
  const session: ClosingSession = {
    actor: "owner",
    store: api.storeId,
    status: "challenge",
    epoch: 1,
    confirm: vi.fn(),
  };
  const show = (patch: Partial<ClosingSession>) => (
    <SettingsProvider>
      <PracticeAccess.Provider value={{ ...session, ...patch }}>
        <PracticeApp session={practice} />
      </PracticeAccess.Provider>
    </SettingsProvider>
  );
  const view = render(show({}));
  const title = () => view.container.querySelector(".topmenu__today strong");
  expect(title()).toHaveTextContent("—");
  expect(read).not.toHaveBeenCalled();
  expect(screen.getByText(/추가 확인 대기/)).toBeVisible();
  view.rerender(show({ status: "verified" }));
  await screen.findByText(/영업일$/);
  expect(title()).toHaveTextContent(/원/);
  for (const [status, label] of [
    ["expired", "세션 만료"],
    ["revoked", "세션 종료"],
  ] as const) {
    view.rerender(show({ status }));
    expect(title()).toHaveTextContent("—");
    expect(screen.getByText(new RegExp(label))).toBeVisible();
  }
  view.rerender(show({ status: "verified", store: "B" }));
  expect(title()).toHaveTextContent("—");
  view.rerender(show({ status: "verified", epoch: 2 }));
  expect(title()).toHaveTextContent("—");
  await screen.findByText(/영업일$/);
  expect(title()).toHaveTextContent(/원/);
});

it.each(["totals", undefined] as const)(
  "limits the lookup to totals for %s",
  async (disclosure) => {
    const { api, change } = drill();
    const compare = vi.spyOn(api, "previewClosing");
    change({ disclosure });
    expect(screen.getByText(/2026-12-21/)).toHaveTextContent(api.storeId);
    click("합성 주문 비교");
    expect(await screen.findByText(/합계만 비교/)).toBeVisible();
    const [request] = compare.mock.calls[0]!;
    for (const sheet of [request.base, request.other]) {
      expect(sheet.rows).toEqual([{ local_id: 1, total: 50200 }]);
    }
    expect(screen.queryByText(/synthetic-S/)).toBeNull();
  },
);

it("drops detailed results when access narrows without an epoch change", async () => {
  const { api, change } = drill();
  change({ disclosure: "orders" });
  click("합성 주문 비교");
  expect(await screen.findByText(/불일치 주문 2건/)).toBeVisible();
  const detail = await api.previewClosing(closingSample(api.storeId));
  change({ disclosure: "totals" });
  expect(screen.queryByText(/불일치 주문 2건/)).toBeNull();
  api.previewClosing = async () => detail;
  click("합성 주문 비교");
  expect(await screen.findByText(/다시 시도/)).toBeVisible();
  expect(screen.queryByText(/synthetic-S/)).toBeNull();
});

it("rejects a total that does not belong to the submitted draft", async () => {
  const { api, change } = drill();
  change({});
  api.previewClosing = async () => ({
    scope: "totals",
    base_total: 100,
    other_total: 200,
    delta: 100,
  });
  click("합계 직접 입력");
  fireEvent.change(screen.getByLabelText("POS 장부"), { target: { value: "900" } });
  fireEvent.change(screen.getByLabelText("비교 자료"), { target: { value: "800" } });
  click("합계 비교");
  expect(await screen.findByText(/다시 시도/)).toBeVisible();
  expect(screen.queryByText("+100원")).toBeNull();
});
