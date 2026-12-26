import examples from "../../../../fixtures/closing/comparison.json";
import type { ClosingResult } from "../shared/api/types";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createPracticeSession } from "../PracticeApp";
import { ClosingPreview } from "../pos/ClosingPreview";
import { PracticeAccess } from "../pos/closingAccess";

// Test-only pipe. No server, file picker, raw rows or PIN values cross this boundary.
it.each(["orders", "totals"] as const)(
  "renders the verified SIM-03 result for %s",
  async (disclosure) => {
    const { api } = createPracticeSession();
    const identity = {
      actor: "00000000-0000-0000-0000-000000000001",
      store: api.storeId,
      epoch: 7,
      day: "2026-01-02",
    };
    // test_simulated_csv_matches_web_example checks both JSON records against Core.
    const read = vi.fn(async (limit: "orders" | "totals") => examples[limit] as ClosingResult);
    const session = {
      ...identity,
      confirm: vi.fn(),
      status: "verified" as const,
      disclosure,
      source: {
        day: identity.day,
        pin: { ...identity, verified: true, expiresAt: Date.now() + 60000 },
        read,
      },
    };
    render(
      <PracticeAccess.Provider value={session}>
        <ClosingPreview api={api} />
      </PracticeAccess.Provider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "합성 CSV 비교" }));
    expect(read).toHaveBeenCalledWith(disclosure);
    expect(await screen.findAllByText("13,000원")).toHaveLength(2);
    if (disclosure === "orders") {
      fireEvent.click(screen.getByText("불일치 주문 2건"));
      expect(screen.getByText("+100원")).toBeVisible();
      expect(screen.getByText("-100원")).toBeVisible();
    } else {
      expect(screen.getByText(/합계만 비교/)).toBeVisible();
      expect(screen.queryByText(/synthetic-S/)).toBeNull();
    }
  },
);
