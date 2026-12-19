import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { OrderScreen } from "./OrderScreen";

function setup() {
  const api = createApiClient({
    baseUrl: "",
    token: "dev",
    storeId: MOCK_STORE_ID,
    fetch: createMockServer().fetch,
  });
  const placed = vi.fn();
  render(
    <ApiProvider value={api}>
      <OrderScreen onOrderPlaced={placed} />
    </ApiProvider>,
  );
  return { api, user: userEvent.setup(), placed };
}

it("신규 번호로 이번 주문만 받고 명부에 등록하지 않는다", async () => {
  const { api, user, placed } = setup();
  await user.click(await screen.findByRole("button", { name: /음료 & 소스/ }));
  await user.click(await screen.findByRole("button", { name: /^피클 추가/ }));
  await user.click(screen.getByRole("radio", { name: "배달" }));
  await user.click(screen.getByRole("button", { name: /손님 번호/ }));
  await user.type(screen.getByRole("textbox", { name: "손님 찾기" }), "01000001111");
  await screen.findByRole("button", { name: "이번 주문만" });
  await user.type(screen.getByLabelText("이름"), "테스트");
  await user.type(screen.getByLabelText("주소"), "예시동");
  await user.type(screen.getByLabelText("메모"), "벨 누르지 않기{Enter}");
  expect(screen.getByLabelText("배달 주소")).toHaveValue("예시동");
  const submit = screen.getByRole("button", { name: /주문 접수/ });
  await waitFor(() => expect(submit).toBeEnabled());
  await user.click(submit);
  await waitFor(() => expect(placed).toHaveBeenCalledOnce());
  expect(await api.searchCustomers("1111")).toEqual([]);
  const order = await api.getOrder(placed.mock.calls[0]![0].id);
  expect(order).toMatchObject({
    customer_id: null,
    memo: "벨 누르지 않기",
    contact: { phone: "01000001111", address: "예시동", customer_name: "테스트" },
  });
});

it("기존 번호는 등록 주소를 채우고 이번 주문의 주소를 고치면 이전 상세 주소를 지운다", async () => {
  const { api, user } = setup();
  const customer = await api.createCustomer(
    { phone: "01000002222", address: "기존동", address_detail: "101호" },
    "saved",
  );
  await user.click(screen.getByRole("radio", { name: "배달" }));
  await user.click(screen.getByRole("button", { name: /손님 번호/ }));
  await user.type(screen.getByRole("textbox", { name: "손님 찾기" }), "01000002222");
  const pick = await screen.findByRole("button", { name: "이 손님 주문 받기" });
  await waitFor(() => expect(pick).toBeEnabled());
  await user.click(pick);
  const address = screen.getByLabelText("배달 주소");
  expect(address).toHaveValue("기존동");
  expect(screen.getByLabelText("상세 주소")).toHaveValue("101호");
  await user.clear(address);
  await user.type(address, "변경동");
  expect(screen.getByLabelText("상세 주소")).toHaveValue("");
  await user.clear(address);
  await user.type(address, "기존동");
  expect(screen.getByLabelText("상세 주소")).toHaveValue("101호");
  await user.clear(screen.getByLabelText("상세 주소"));
  await user.type(address, " {Backspace}");
  expect(screen.getByLabelText("상세 주소")).toHaveValue("");
  expect(await api.getCustomer(customer.id)).toMatchObject({
    address: "기존동",
    address_detail: "101호",
  });
});
