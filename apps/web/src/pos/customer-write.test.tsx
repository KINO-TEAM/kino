import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { CustomerDialog } from "./CustomerDialog";
import { CustomerScreen } from "./CustomerScreen";

it.each([false, true])("등록 후 상세 조회만 재시도한다 (일시 오류 %s)", async (fail) => {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const query = vi.spyOn(api, "getCustomer");
  const register = vi.spyOn(api, "createCustomer");
  if (fail) query.mockRejectedValueOnce(new Error("조회 실패"));
  const pick = vi.fn();
  const user = userEvent.setup();
  render(
    <ApiProvider value={api}>
      <CustomerDialog initialQuery="01000001234" onPick={pick} onClose={() => {}} />
    </ApiProvider>,
  );
  await user.click(await screen.findByRole("button", { name: "등록 후 주문" }));
  if (fail) {
    await waitFor(() => expect(query).toHaveBeenCalledOnce());
    const button = await screen.findByRole("button", { name: "손님 정보 다시 조회" });
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
  }
  await waitFor(() => expect(pick).toHaveBeenCalledOnce());
  expect(register).toHaveBeenCalledOnce();
  expect(query).toHaveBeenCalledTimes(fail ? 2 : 1);
  expect(pick.mock.calls[0]![0].phone).toBe("01000001234");
});

it("등록 뒤 조회만 실패하면 입력을 잠그고, 번호를 바꾸면 새로 등록한다", async () => {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const query = vi.spyOn(api, "getCustomer").mockRejectedValueOnce(new Error("조회 실패"));
  const register = vi.spyOn(api, "createCustomer");
  const pick = vi.fn();
  const user = userEvent.setup();
  render(
    <ApiProvider value={api}>
      <CustomerDialog initialQuery="01000001234" onPick={pick} onClose={() => {}} />
    </ApiProvider>,
  );
  await user.click(await screen.findByRole("button", { name: "등록 후 주문" }));
  // 이미 저장됐으므로 이름을 고쳐 다시 등록을 보내는 길을 열어 두지 않는다.
  const retry = await screen.findByRole("button", { name: "손님 정보 다시 조회" });
  expect(screen.getByLabelText("이름")).toBeDisabled();
  expect(screen.getByText(/등록했어요/)).toBeInTheDocument();
  await user.click(retry);
  await waitFor(() => expect(pick).toHaveBeenCalledOnce());
  expect(register).toHaveBeenCalledOnce();
  expect(query).toHaveBeenCalledTimes(2);

  const phone = screen.getByRole("textbox", { name: "손님 찾기" });
  await user.clear(phone);
  await user.type(phone, "01000009999");
  await user.click(await screen.findByRole("button", { name: "등록 후 주문" }));
  await waitFor(() => expect(register).toHaveBeenCalledTimes(2));
  expect(register.mock.calls[1]![0].phone).toBe("01000009999");
});

it("수정 저장 뒤 조회만 실패하면 같은 버전으로 수정을 반복하지 않는다", async () => {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  await api.createCustomer({ phone: "01000005678", name: "연습" }, "customer");
  const query = vi.spyOn(api, "getCustomer");
  const save = vi.spyOn(api, "updateCustomer");
  const user = userEvent.setup();
  render(
    <ApiProvider value={api}>
      <CustomerScreen onStartOrder={() => {}} />
    </ApiProvider>,
  );
  const input = await screen.findByLabelText("이름");
  await user.type(input, "점");
  query.mockRejectedValueOnce(new Error("조회 실패"));
  await user.click(screen.getByRole("button", { name: "저장" }));
  await user.click(await screen.findByRole("button", { name: "상세 다시 조회" }));
  expect(await screen.findByText("저장됨")).toBeInTheDocument();
  expect(save).toHaveBeenCalledOnce();
  expect(query).toHaveBeenCalledTimes(3);
  expect(screen.getByLabelText("이름")).toHaveValue("연습점");
});
