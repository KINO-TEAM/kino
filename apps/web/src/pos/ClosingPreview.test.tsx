import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { ClosingPreview } from "./ClosingPreview";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import type { ClosingResult } from "../shared/api/types";

function api() {
  return createApiClient({
    baseUrl: "",
    token: "dev",
    storeId: MOCK_STORE_ID,
    fetch: createMockServer().fetch,
  });
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("keeps offsetting orders separate, hides keys for totals and offers no transaction", async () => {
  render(<ClosingPreview api={api()} />);
  click("합성 주문 비교");
  fireEvent.click(await screen.findByText("불일치 주문 2건"));
  expect(screen.getByText(/synthetic-S01/)).toBeTruthy();
  expect(screen.getByText("-400원")).toBeTruthy();
  click("합계 직접 입력");
  expect(screen.queryByText(/synthetic-S01/)).toBeNull();
  fireEvent.change(screen.getByLabelText("POS 장부"), { target: { value: "24900" } });
  fireEvent.change(screen.getByLabelText("비교 자료"), { target: { value: "25300" } });
  click("합계 비교");
  expect(await screen.findByText("+400원")).toBeTruthy();
  expect(screen.getByText(/원인 미확인/)).toBeTruthy();
  expect(screen.queryByText(/불일치 주문/)).toBeNull();
  expect(screen.queryByRole("button", { name: /수정|수금/ })).toBeNull();
  fireEvent.change(screen.getByLabelText("POS 장부"), { target: { value: "-1" } });
  expect(screen.queryByText("+400원")).toBeNull();
  expect(screen.getByRole("button", { name: "합계 비교" }).hasAttribute("disabled")).toBe(true);
});

it("drops a previous store response", async () => {
  const first = api();
  let finish!: (result: ClosingResult) => void;
  first.previewClosing = vi.fn(
    () =>
      new Promise<ClosingResult>((resolve) => {
        finish = resolve;
      }),
  );
  const view = render(<ClosingPreview api={first} />);
  click("합성 주문 비교");
  const second = {
    ...api(),
    previewClosing: vi.fn().mockRejectedValue(new Error("offline")),
    storeId: "00000000-0000-4000-8000-00000000d002",
  };
  view.rerender(<ClosingPreview api={second} />);
  finish({ scope: "totals", base_total: 1, other_total: 1000, delta: 999 });
  click("합성 주문 비교");
  expect(await screen.findByText(/다시 시도/)).toBeTruthy();
  expect(screen.queryByText("+999원")).toBeNull();
});
