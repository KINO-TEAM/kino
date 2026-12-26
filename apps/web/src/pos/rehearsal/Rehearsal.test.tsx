import hours from "../../../../../fixtures/mvp/store-hours.json";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { it, expect, vi } from "vitest";
import { ApiProvider } from "../../shared/api/context";
import { demoApi } from "../../shared/api/DemoSession";
import { createMockServer } from "../../shared/api/mock/server";
import { Rehearsal } from "./Rehearsal";
it("시연 가정에 따라 수금 후 편집을 잠그고 API에는 조회만 보낸다", async () => {
  const mock = createMockServer({ store: hours.shift });
  const writes: string[] = [];
  const api = demoApi("synthetic", async (url, init) => {
    if ((init?.method ?? "GET") !== "GET") writes.push("write");
    return mock.fetch(url.replace("http://127.0.0.1:8197", ""), init);
  });
  const user = userEvent.setup();
  const proto = HTMLDialogElement.prototype;
  const originals = [proto.showModal, proto.close] as const;
  proto.showModal = function () {
    this.open = true;
  };
  proto.close = function () {
    this.open = false;
  };
  try {
    const { unmount } = render(
      <ApiProvider value={api}>
        <Rehearsal close={vi.fn()} />
      </ApiProvider>,
    );
    await user.click(await screen.findByRole("button", { name: /23,900원 시연 접수/ }));
    await user.click(screen.getByText("현금 수금 확인"));
    expect(screen.getByText("현금 수금 기록 완료")).toBeVisible();
    expect(screen.queryByText("1개 부분 취소")).toBeNull();
    const click = (name: string) => user.click(screen.getByRole("button", { name }));
    await click("혼잡 연습");
    expect(screen.getByText("6판")).toBeVisible();
    expect(screen.getByText("12분")).toBeVisible();
    expect(screen.queryByText("이번 제안 거절")).toBeNull();
    await user.selectOptions(screen.getByLabelText("혼잡 제안 기준"), "6");
    expect(screen.getByText(/조리시간 연장/)).toBeVisible();
    for (let sample = 1; sample <= 5; sample++) {
      await click("2분 뒤 같은 대기량 확인");
      expect(screen.getByRole("status", { name: "혼잡 대응" }).textContent).toContain(
        sample < 5 ? "조리시간 연장" : "접수 일시중지",
      );
    }
    await click("이번 제안 거절");
    await click("주문·수금");
    await click("혼잡 연습");
    expect(screen.queryByText("이번 제안 거절")).toBeNull();
    expect(screen.getByText("43번 배차 실패")).toBeVisible();
    await click("처음부터 연습");
    await user.selectOptions(screen.getByLabelText("혼잡 제안 기준"), "6");
    await click("3분 진행");
    expect(screen.getByText(/근거 만료/)).toBeVisible();
    expect(screen.getByText("45번 예약 임박")).toBeVisible();
    expect(screen.queryByText("이번 제안 거절")).toBeNull();
    expect(writes).toEqual([]);
    unmount();
  } finally {
    [proto.showModal, proto.close] = originals;
  }
});
