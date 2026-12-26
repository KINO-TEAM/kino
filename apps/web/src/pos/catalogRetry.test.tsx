import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../shared/api/client";
import { ApiProvider } from "../shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";
import { MenuAdminScreen } from "./MenuAdminScreen";

function mount(onChanged: () => void) {
  const api = createApiClient({
    storeId: MOCK_STORE_ID,
    token: "dev",
    baseUrl: "",
    fetch: createMockServer().fetch,
  });
  render(
    <ApiProvider value={api}>
      <MenuAdminScreen onChanged={onChanged} />
    </ApiProvider>,
  );
  return api;
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const fill = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });

it("유실 후 동일 입력은 재생하고 새 등록은 같은 이름도 별도 의도다", async () => {
  const changed = vi.fn();
  const api = mount(changed);
  const create = api.createMenuItem;
  const send = vi.spyOn(api, "createMenuItem").mockImplementationOnce(async (body, key) => {
    await create(body, key);
    throw Error("lost");
  });
  click("메뉴 추가");
  fill("이름", "시연");
  fill("가격", "9000");
  const form = screen.getByLabelText("이름").closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  await waitFor(() => expect(screen.getByRole("button", { name: "등록" })).toBeEnabled());
  expect(send).toHaveBeenCalledTimes(1);
  expect(await screen.findByText("시연", { selector: "td" })).toBeVisible();
  expect(changed).toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "메뉴 추가" })).toBeDisabled();
  click("등록");
  await screen.findByRole("button", { name: "저장" });
  expect(send.mock.calls[1]![1]).toBe(send.mock.calls[0]![1]);
  expect((await api.listMenuItems()).filter((row) => row.name === "시연")).toHaveLength(1);
  click("메뉴 추가");
  fill("이름", "시연");
  fill("가격", "9000");
  click("등록");
  await screen.findByRole("button", { name: "저장" });
  expect(send.mock.calls[2]![1]).not.toBe(send.mock.calls[0]![1]);
});

it("분류 생성은 유실된 응답만 재시도하고 바뀐 본문은 새 키로 보낸다", async () => {
  const changed = vi.fn();
  const api = mount(changed);
  const create = api.createMenuGroup;
  const send = vi
    .spyOn(api, "createMenuGroup")
    .mockImplementationOnce(async (name, key) => {
      await create(name, key);
      throw Error("lost");
    })
    .mockRejectedValueOnce(Error("lost"))
    .mockRejectedValueOnce(Error("lost"));
  click("+ 분류");
  fill("분류 이름", "응답 예행");
  for (let i = 0; i < 2; i++) {
    click("만들기");
    await waitFor(() => expect(screen.getByRole("button", { name: "만들기" })).toBeEnabled());
  }
  expect(send.mock.calls[1]![1]).toBe(send.mock.calls[0]![1]);
  await waitFor(() => expect(changed).toHaveBeenCalled());
  fill("분류 이름", "수정 예행");
  click("만들기");
  await waitFor(() => expect(screen.getByRole("button", { name: "만들기" })).toBeEnabled());
  fill("분류 이름", "응답 예행");
  click("만들기");
  await screen.findByRole("button", { name: "이름 저장" });
  expect((await api.listMenuGroups()).filter((g) => g.name === "응답 예행")).toHaveLength(1);
  expect(send.mock.calls[3]![1]).toBe(send.mock.calls[0]![1]);
  expect(send.mock.calls[2]![1]).not.toBe(send.mock.calls[0]![1]);
});
