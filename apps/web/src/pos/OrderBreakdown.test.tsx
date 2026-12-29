import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Adjustment, Money } from "../shared/api/types";
import { OrderBreakdown } from "./OrderBreakdown";

it("같은 이름의 할인을 각각 표시하고 삭제 후에는 남은 금액만 보여 준다", () => {
  const won = (amount: number): Money => ({ amount, currency: "KRW" });
  const adjustments: Adjustment[] = [
    { kind: "discount", name: "쿠폰", amount: won(100) },
    { kind: "discount", name: "쿠폰", amount: won(200) },
    { kind: "delivery_fee", name: "배달비", amount: won(500) },
  ];
  const price = { items_total: won(10000), adjustments };
  const { rerender } = render(<OrderBreakdown price={price} />);
  expect(screen.getAllByText("쿠폰")).toHaveLength(2);
  expect(screen.getAllByRole("definition").map((node) => node.textContent)).toEqual([
    "10,000원",
    "−100원",
    "−200원",
    "+500원",
  ]);
  rerender(<OrderBreakdown receipt price={{ ...price, adjustments: adjustments.slice(1) }} />);
  expect(screen.queryByText("−100원")).toBeNull();
  expect(screen.getAllByText("−200원")).toHaveLength(1);
  rerender(<OrderBreakdown price={{ ...price, adjustments: [] }} />);
  expect(screen.queryByText("메뉴")).toBeNull();
});
