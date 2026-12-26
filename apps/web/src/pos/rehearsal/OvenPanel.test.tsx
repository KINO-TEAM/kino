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

it("투입 전 대기 중에는 직원 완료를 비활성화한다", () => {
  render(<OvenPanel />);
  click("1분 진행");
  expect(screen.getByLabelText("합성 주문")).toBeDisabled();
  expect(screen.getByLabelText("배달 책임과 목적지")).toBeDisabled();
  expect(screen.getByRole("button", { name: "직원 완료" })).toBeDisabled();
  expect(screen.getByText("직원 실측 —")).toBeVisible();
  expect(screen.getByText(/시도 0회/)).toBeVisible();
  click("마지막 판 투입");
  click("직원 완료");
  expect(screen.getByText("직원 실측 18:01:00")).toBeVisible();
  expect(screen.getByText(/시도 1회/)).toBeVisible();
});

it("피자가 없는 주문은 투입과 타이머 없이 직원이 직접 완료한다", () => {
  render(<OvenPanel />);
  fireEvent.change(screen.getByLabelText("합성 주문"), { target: { value: "43" } });
  expect(screen.getByRole("button", { name: "마지막 판 투입" })).toBeDisabled();
  click("5분 진행");
  click("1분 진행");
  expect(screen.getByText(/시도 0회/)).toBeVisible();
  click("직원 완료");
  expect(screen.getByText("직원 실측 18:06:00")).toBeVisible();
  expect(screen.getByRole("button", { name: "직원 완료" })).toBeDisabled();
  expect(screen.getByText(/시도 1회/)).toBeVisible();
  click("시연 초기화");
  expect(screen.getByLabelText("합성 주문")).toHaveValue("43");
  expect(screen.getByRole("button", { name: "마지막 판 투입" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "직원 완료" })).toBeEnabled();
  expect(screen.getByText(/시도 0회/)).toBeVisible();
});
