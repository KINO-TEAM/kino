import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect } from "vitest";
import { CountSheet } from "./CountSheet";
import { Stock } from "../../pos/rehearsal/KitchenPanel";

const first = { name: "도우", unit: "g", expected: 2000, reserved: 415, wasted: 32, generation: 4 };
const second = { name: "상자", unit: "개", expected: 40, reserved: 4, wasted: 0, generation: 0 };
const input = () => screen.getByLabelText("도우 실측량 (g)");
function start() {
  fireEvent.click(screen.getByRole("button", { name: "마감 실사" }));
}

it("기준량이 바뀌었다가 원래대로 돌아와도 과거의 실측량이 다시 살아나지 않는다", () => {
  const sheet = (row = first, day = "2026-12-28") => <CountSheet lines={[row, second]} day={day} />;
  const view = render(sheet());
  start();
  fireEvent.change(input(), { target: { value: "2000" } });
  fireEvent.change(screen.getByLabelText("상자 실측량 (개)"), { target: { value: "39" } });
  view.rerender(sheet({ ...first, expected: 1900 }));
  expect(input()).toHaveValue("");
  expect(screen.getByText("변경 · 재입력")).toBeVisible();
  view.rerender(sheet());
  expect(input()).toHaveValue("");
  expect(screen.getByText("−1 개")).toBeVisible();
  view.rerender(sheet(first, "2026-12-29"));
  expect(screen.queryByText("−1 개")).toBeNull();
});

it("주방 시연에서 폐기량을 반영한 예상 수량과 입력을 비교하고 차이만 본다", () => {
  render(<Stock orders={[]} />);
  start();
  expect(screen.getByText("시연용 재고")).toBeVisible();
  expect(screen.getByText("4,900 g")).toBeVisible();
  fireEvent.change(input(), { target: { value: "4910" } });
  expect(screen.getByText("+10 g")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "차이만 보기" }));
  expect(screen.queryByLabelText("포장 상자 실측량 (개)")).toBeNull();
  expect(input()).toHaveValue("4910");
  fireEvent.click(screen.getByRole("button", { name: "전체 보기" }));
  expect(screen.getByLabelText("포장 상자 실측량 (개)")).toHaveValue("");
});
