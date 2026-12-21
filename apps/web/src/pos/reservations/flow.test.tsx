import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi, expect, it } from "vitest";
import { App } from "../../App";
import { createApiClient, NetworkError } from "../../shared/api/client";
import { ApiProvider } from "../../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../../shared/api/mock/server";
import { PracticeContext } from "../../shared/practice";

function renderApp() {
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const original = api.createOrder.bind(api);
  const create = vi.spyOn(api, "createOrder").mockImplementationOnce(async (...args) => {
    await original(...args);
    throw new NetworkError(null);
  });
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  return create;
}

it("예약 저장 후 전환 이중 클릭과 응답 유실에도 같은 요청으로 재시도한다", async () => {
  const user = userEvent.setup();
  const create = renderApp();
  const button = (name: string) => screen.getByRole("button", { name });
  await user.click(button("새 주문"));
  await user.type(await screen.findByRole("searchbox", { name: "전체 메뉴 검색" }), "피클");
  await user.click(
    within(screen.getByRole("region", { name: "메뉴" })).getByRole("button", {
      name: /^피클 추가/,
    }),
  );
  await user.click(screen.getByRole("radio", { name: "홀" }));
  await user.click(screen.getByRole("radio", { name: "1" }));
  await user.click(button("연습 예약"));
  fireEvent.change(screen.getByLabelText("예약 일시"), { target: { value: "2035-01-01T12:00" } });
  await user.click(button("예약 저장F11"));
  expect(create).not.toHaveBeenCalled();
  await user.click(button("수정"));
  expect(screen.getByLabelText("예약 일시")).toHaveValue("2035-01-01T12:00");
  fireEvent.change(screen.getByLabelText("예약 일시"), { target: { value: "2020-01-01T11:00" } });
  await user.click(await screen.findByRole("button", { name: "피클 추가 하나 더하기" }));
  await waitFor(() => expect(button("예약 저장F11")).toBeEnabled());
  await user.click(button("예약 저장F11"));
  await user.click(button("예약 목록 닫기"));
  await user.click(button("예약 시간 도래 1"));
  expect(create).not.toHaveBeenCalled();
  await user.click(button("주문 전환"));
  await waitFor(() => expect(button("전환 접수F11")).toBeEnabled());
  await user.dblClick(button("전환 접수F11"));
  expect(create).toHaveBeenCalledTimes(1);
  expect(create.mock.calls[0]?.[0].items[0]?.quantity).toBe(2);
  expect(screen.getByRole("radio", { name: "1" })).toBeDisabled();
  await user.click(button("전환 재시도F11"));
  await waitFor(() => expect(create).toHaveBeenCalledTimes(2));
  expect(create.mock.calls[0]).toEqual(create.mock.calls[1]);
  await screen.findByRole("button", { name: "예약 0" });
});

it("목록을 닫아도 시각 도래를 알리고 취소하면 접수 없이 해제한다", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
  vi.setSystemTime(new Date("2035-01-01T11:59:45"));
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
  try {
    const user = userEvent.setup();
    const create = renderApp();
    const button = (name: string) => screen.getByRole("button", { name });
    await user.click(button("새 주문"));
    await user.type(await screen.findByRole("searchbox", { name: "전체 메뉴 검색" }), "피클");
    await user.click(
      within(screen.getByRole("region", { name: "메뉴" })).getByRole("button", {
        name: /^피클 추가/,
      }),
    );
    await user.click(button("연습 예약"));
    fireEvent.change(screen.getByLabelText("예약 일시"), { target: { value: "2035-01-01T12:00" } });
    await user.click(button("예약 저장F11"));
    await user.click(button("예약 목록 닫기"));
    expect(button("예약 1")).toBeVisible();
    act(() => {
      vi.advanceTimersByTime(30000);
    });
    await user.click(button("예약 시간 도래 1"));
    await user.click(button("예약 취소"));
    expect(button("예약 0")).toBeVisible();
    expect(create).not.toHaveBeenCalled();
  } finally {
    confirm.mockRestore();
    vi.useRealTimers();
  }
});
