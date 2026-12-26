import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { createPracticeSession } from "../PracticeApp";
import { ClosingPreview } from "../pos/ClosingPreview";
import {
  PracticeAccess,
  locked,
  useClosingSession,
  type ClosingSession,
} from "../pos/closingAccess";
import type { ClosingResult } from "../shared/api/types";

afterEach(() => vi.useRealTimers());

const totals = { scope: "totals", base_total: 13000, other_total: 13000, delta: 0 } as const;
const orders: ClosingResult = {
  ...totals,
  scope: "orders",
  differences: [
    { common_key: "synthetic-S01", base: 8000, other: 8100, delta: 100 },
    { common_key: "synthetic-S02", base: 5000, other: 4900, delta: -100 },
  ],
};
function drill() {
  vi.useFakeTimers();
  const { api } = createPracticeSession();
  const fallback = vi.spyOn(api, "previewClosing");
  const confirm = vi.fn();
  const read = vi.fn<() => Promise<ClosingResult>>().mockResolvedValue(orders);
  const identity = { actor: "owner", store: api.storeId, epoch: 7, day: "2026-01-02" };
  const pin = { ...identity, verified: true, expiresAt: Date.now() + 1000 };
  const session: ClosingSession = {
    ...identity,
    confirm,
    status: "verified",
    disclosure: "orders",
    source: { day: identity.day, pin, read },
  };
  const show = (value: ClosingSession | null) => (
    <PracticeAccess.Provider value={value}>
      <ClosingPreview api={api} />
    </PracticeAccess.Provider>
  );
  const view = render(show(session));
  return {
    read,
    confirm,
    pin,
    fallback,
    change: (patch: Partial<ClosingSession> | null) =>
      view.rerender(show(patch && { ...session, ...patch })),
  };
}
const compare = () => fireEvent.click(screen.getByRole("button", { name: "합성 CSV 비교" }));

it("requires a bound owner check before reading and hides the result on timeout", async () => {
  const { read, confirm, pin, change, fallback } = drill();
  change({ source: { day: pin.day, read, pin: null } });
  expect(screen.queryByText(/합성 주문/)).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "점주 PIN 다시 확인" }));
  expect(confirm).toHaveBeenCalledOnce();
  expect(read).not.toHaveBeenCalled();
  change({});
  expect(screen.getByText(/2026-01-02/)).toHaveTextContent(pin.store);
  await act(async () => compare());
  expect(screen.getByText("불일치 주문 2건")).toBeVisible();
  act(() => vi.advanceTimersByTime(1000));
  expect(screen.queryByText(/불일치/)).toBeNull();
  expect(screen.getByText("점주 PIN 다시 확인")).toBeVisible();
  change({ source: { day: pin.day, read, pin: { ...pin, expiresAt: Date.now() + 500 } } });
  expect(screen.queryByText(/불일치/)).toBeNull();
  await act(async () => compare());
  expect(read).toHaveBeenCalledTimes(2);
  expect(fallback).not.toHaveBeenCalled();
});

it("rejects late results and never falls back when identity or source disappears", async () => {
  const { read, change, pin } = drill();
  let finish!: (value: ClosingResult) => void;
  read.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        finish = resolve;
      }),
  );
  compare();
  change({ actor: "other" });
  await act(async () => finish(orders));
  for (const patch of [
    { actor: "other" },
    { epoch: 8 },
    { source: { day: "2026-01-03", pin, read } },
  ]) {
    change(patch);
    expect(screen.queryByText(/13,000/)).toBeNull();
    expect(screen.getByText("점주 PIN 다시 확인")).toBeVisible();
  }
  for (const patch of [
    { store: "B" },
    { status: "revoked" as const },
    { source: undefined },
    null,
  ]) {
    change(patch);
    expect(screen.queryByRole("button")).toBeNull();
  }
});

it("does not expose unexpected detail and permits a clean totals retry", async () => {
  const { read, change } = drill();
  change({ disclosure: "totals" });
  await act(async () => compare());
  expect(screen.getByText(/다시 시도/)).toBeVisible();
  expect(screen.queryByText(/synthetic-S/)).toBeNull();
  read.mockResolvedValueOnce(totals);
  await act(async () => compare());
  expect(screen.getByText(/합계만 비교/)).toBeVisible();
  expect(screen.getByText(/Excel/)).toBeVisible();
});

it("keeps the shared sales gate closed when an active source is removed", () => {
  function SalesGate() {
    return <span>{locked(useClosingSession(), "A") ? "잠금" : "열림"}</span>;
  }
  const value: ClosingSession = {
    store: "A",
    actor: "owner",
    epoch: 7,
    confirm: vi.fn(),
    status: "verified",
    source: { day: "2026-01-02", pin: null, read: vi.fn() },
  };
  const show = (session: ClosingSession | null) => (
    <PracticeAccess.Provider value={session}>
      <SalesGate />
    </PracticeAccess.Provider>
  );
  const view = render(show(value));
  expect(screen.getByText("잠금")).toBeVisible();
  view.rerender(show(null));
  expect(screen.getByText("잠금")).toBeVisible();
});
