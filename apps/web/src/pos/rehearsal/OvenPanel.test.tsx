import { render, screen, fireEvent } from "@testing-library/react";
import { it, expect } from "vitest";
import { OvenPanel } from "./OvenPanel";

const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
it("K1 shows the extended deadline and first staff confirmation", () => {
  render(<OvenPanel />);
  click("마지막 판 투입");
  click("5분 진행");
  click("2분 연장");
  click("2분 연장");
  expect(screen.getByText(/통지 예정 18:08:00/)).toBeVisible();
  click("1분 진행");
  click("1분 진행");
  click("직원 완료");
  click("1분 진행");
  expect(screen.getByText("직원 실측 18:07:00")).toBeVisible();
  expect(screen.getByText(/시도 1회/)).toBeVisible();
});
it("K2 does not synthesize measurements and K3 surfaces undetermined delivery", () => {
  render(<OvenPanel />);
  fireEvent.change(screen.getByLabelText("모의 채널 결과"), { target: { value: "lost" } });
  click("마지막 판 투입");
  click("5분 진행");
  click("1분 진행");
  expect(screen.getByText("직원 실측 —")).toBeVisible();
  click("대조 불가");
  click("1분 진행");
  click("직원 완료");
  expect(screen.getByRole("alert")).toHaveTextContent("직원 확인 필요");
  expect(screen.getByText(/시도 1회/)).toBeVisible();
});
