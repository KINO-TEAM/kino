import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import sample from "../../../../fixtures/takeout.json";
import { createPracticeSession } from "../PracticeApp";
import { ClosingPreview } from "../pos/ClosingPreview";
import { PracticeAccess } from "../pos/closingAccess";
import { TakeoutRecovery } from "../pos/TakeoutRecovery";

it("SIM-20 opens the recovered UUID and compares the shared takeout amount", async () => {
  const { api } = createPracticeSession();
  expect(sample.synthetic).toBe(true);
  expect(api.storeId).toBe(sample.store);
  const open = vi.fn();
  const ref = { store: sample.store, actor: "demo", request: "lost" };
  const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  const view = render(
    <PracticeAccess.Provider value={{ ...ref, status: "verified", epoch: 2, confirm: vi.fn() }}>
      <TakeoutRecovery
        reference={ref}
        lookup={async () => ({
          ...ref,
          status: "accepted",
          id: sample.order,
          number: sample.number,
        })}
        open={open}
        ledger={vi.fn()}
      />
    </PracticeAccess.Provider>,
  );
  click("접수 결과 조회");
  fireEvent.click(await screen.findByText(sample.number + "번 주문 열기"));
  expect(open).toHaveBeenCalledWith(sample.order);
  view.rerender(<ClosingPreview api={api} />);
  click("합계 직접 입력");
  fireEvent.change(screen.getByLabelText("POS 장부"), {
    target: { value: String(sample.original + sample.replacement) },
  });
  fireEvent.change(screen.getByLabelText("비교 자료"), {
    target: { value: String(sample.expected) },
  });
  click("합계 비교");
  expect(await screen.findAllByText(sample.expected.toLocaleString("ko-KR") + "원")).toHaveLength(
    2,
  );
  expect(screen.getByText("0원")).toBeVisible();
});
