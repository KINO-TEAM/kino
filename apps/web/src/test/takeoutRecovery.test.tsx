import { act, fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PracticeAccess, type ClosingSession } from "../pos/closingAccess";
import { TakeoutRecovery, type RecoveryResult } from "../pos/TakeoutRecovery";

const ref = { store: "A", actor: "worker", request: "synthetic-1" };
const accepted = {
  ...ref,
  status: "accepted",
  id: "00000000-0000-4000-8000-000000000042",
  number: 42,
} as const;
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
function setup() {
  const lookup = vi.fn<() => Promise<RecoveryResult>>();
  const open = vi.fn(),
    ledger = vi.fn(),
    confirm = vi.fn();
  const show = (changes: Partial<ClosingSession>) => (
    <PracticeAccess.Provider
      value={{ store: "A", actor: "worker", epoch: 2, status: "verified", confirm, ...changes }}
    >
      <TakeoutRecovery reference={ref} lookup={lookup} open={open} ledger={ledger} />
    </PracticeAccess.Provider>
  );
  const view = render(show({ status: "expired", epoch: 1 }));
  return {
    lookup,
    open,
    ledger,
    confirm,
    change: (changes: Partial<ClosingSession>) => view.rerender(show(changes)),
  };
}
it("requires same store and actor, refuses foreign result and masks errors", async () => {
  const { lookup, change, open, confirm } = setup();
  click("다시 인증");
  expect(confirm).toHaveBeenCalledOnce();
  for (const patch of [{ store: "B" }, { actor: "other" }]) {
    change(patch);
    expect(screen.queryByRole("button")).toBeNull();
  }
  change({});
  lookup
    .mockResolvedValueOnce({ ...accepted, store: "B" })
    .mockRejectedValueOnce(Error("private-input"));
  click("접수 결과 조회");
  await screen.findByText("결과 불명");
  click("재조회");
  await screen.findByText("결과 불명");
  expect(document.body.textContent).not.toContain("private-input");
  expect(open).not.toHaveBeenCalled();
});
it("offers manual review and lookup only, opens the original order explicitly", async () => {
  const { lookup, open, ledger, change } = setup();
  change({});
  lookup.mockResolvedValueOnce({ status: "missing" }).mockResolvedValueOnce(accepted);
  click("접수 결과 조회");
  await screen.findByText("결과 없음");
  click("장부에서 대조");
  expect(ledger).toHaveBeenCalledOnce();
  click("재조회");
  await screen.findByText("접수 완료");
  expect(open).not.toHaveBeenCalled();
  click("42번 주문 열기");
  expect(open).toHaveBeenCalledWith(accepted.id);
  expect(lookup).toHaveBeenCalledTimes(2);
});
it("drops late responses after session replacement and blocks double lookup", async () => {
  const { lookup, change } = setup();
  change({});
  let finish!: (value: RecoveryResult) => void;
  lookup.mockReturnValueOnce(
    new Promise((resolve) => {
      finish = resolve;
    }),
  );
  click("접수 결과 조회");
  expect(screen.getByRole("button", { name: "조회 중" })).toBeDisabled();
  change({ epoch: 3 });
  await act(async () => finish(accepted));
  expect(screen.queryByText("접수 완료")).toBeNull();
  expect(lookup).toHaveBeenCalledOnce();
});
it.each([
  { actor: "other" },
  { request: "other" },
  { id: "invalid" },
  { number: 0 },
  { number: 1.5 },
  { status: "unknown" as const },
])("blocks mismatched or unknown result %j", async (patch) => {
  const { lookup, open, change } = setup();
  change({});
  lookup.mockResolvedValueOnce({ ...accepted, ...patch });
  click("접수 결과 조회");
  await screen.findByText("결과 불명");
  expect(open).not.toHaveBeenCalled();
  change({ status: "revoked" });
  expect(screen.queryByRole("button")).toBeNull();
});
it("permits another confirmation after cancellation", async () => {
  const { confirm } = setup();
  confirm.mockResolvedValueOnce(undefined);
  click("다시 인증");
  expect(await screen.findByRole("button", { name: "다시 인증" })).toBeEnabled();
});
