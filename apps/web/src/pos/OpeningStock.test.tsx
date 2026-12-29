import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { OpeningStock } from "./OpeningStock";

async function setup() {
  const api = createApiClient({
    storeId: MOCK_STORE_ID,
    token: "dev",
    baseUrl: "",
    fetch: createMockServer().fetch,
  });
  const [a, b] = (await api.listMenuItems()).filter((x) => x.sale_status === "on_sale");
  const one = await api.updateMenuItem(a!.id, a!.version, { sale_status: "sold_out" });
  const two = await api.updateMenuItem(b!.id, b!.version, { sale_status: "sold_out" });
  const write = vi.spyOn(api, "updateMenuItem");
  const changed = vi.fn();
  const view = render(
    <ApiProvider value={api}>
      <OpeningStock changed={changed} />
    </ApiProvider>,
  );
  fireEvent.click(await screen.findByRole("button", { name: /품절 .*확인/ }));
  const check = await screen.findAllByRole("checkbox");
  return { api, one, two, write, changed, view, check };
}

it("영업 시작 때 자동으로 해제하지 않고 선택한 개정만 확인 후 판매로 전환한다", async () => {
  const { api, one, two, write, changed, check } = await setup();
  expect(write).not.toHaveBeenCalled();
  const button = screen.getByRole("button", { name: /선택 .*판매 재개/ });
  expect(button).toBeDisabled();
  fireEvent.click(check[0]!);
  fireEvent.click(button);
  await waitFor(() => expect(changed).toHaveBeenCalledOnce());
  expect(write).toHaveBeenCalledExactlyOnceWith(one.id, one.version, { sale_status: "on_sale" });
  expect((await api.getMenuItem(two.id)).sale_status).toBe("sold_out");
});

it("다른 창에서 하나라도 변경하면 묶음 쓰기 전에 멈추고 새 목록으로 교체한다", async () => {
  const { api, two, write, check } = await setup();
  fireEvent.click(check[0]!);
  fireEvent.click(check[1]!);
  await api.updateMenuItem(two.id, two.version, { sale_status: "on_sale" });
  write.mockClear();
  fireEvent.click(screen.getByRole("button", { name: /선택 .*판매 재개/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("변경");
  expect(write).not.toHaveBeenCalled();
  expect(screen.getAllByRole("checkbox").every((el) => !(el as HTMLInputElement).checked)).toBe(
    true,
  );
});

it("응답이 사라지면 다시 전송하지 않고 남은 품절 내역을 다시 확인한다", async () => {
  const { write, check } = await setup();
  fireEvent.click(check[0]!);
  fireEvent.click(check[1]!);
  write.mockRejectedValueOnce(new Error());
  fireEvent.click(screen.getByRole("button", { name: /선택 .*판매 재개/ }));
  expect(await screen.findByRole("alert")).toHaveTextContent("결과");
  expect(write).toHaveBeenCalledOnce();
});

it("다른 매장과 등록 기기에는 연습용 해제 기능을 표시하지 않는다", async () => {
  const { api, view } = await setup();
  for (const other of [
    { ...api, storeId: "other" },
    { ...api, local: true },
  ]) {
    view.rerender(
      <ApiProvider value={other}>
        <OpeningStock changed={vi.fn()} />
      </ApiProvider>,
    );
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.queryByRole("button", { name: /품절 .*확인/ })).toBeNull();
  }
});

it("품절 확인 창의 제목과 닫기 동작을 유지하고 다시 열 때 선택을 지운다", async () => {
  const { check, write } = await setup();
  expect(screen.getByRole("dialog", { name: "영업 시작 · 품절 메뉴" })).toBeInTheDocument();
  fireEvent.click(check[0]!);
  expect(check[0]).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "닫기" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /품절 .*확인/ }));
  expect((await screen.findAllByRole("checkbox"))[0]).not.toBeChecked();
  expect(write).not.toHaveBeenCalled();
});
