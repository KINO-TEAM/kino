import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

const A = "01000001234";
const B = "01000009999";
const FIELDS = {
  이름: "연습 손님",
  주소: "연습로 1",
  "상세 주소": "101호",
  메모: "벨 누르지 않기",
};
const EMPTY = { name: null, address: null, address_detail: null, memo: null };

function openDialog(query = A) {
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: createMockServer().fetch,
  });
  const user = userEvent.setup();
  const pick = vi.fn();
  const view = () =>
    render(
      <ApiProvider value={api}>
        <CustomerDialog initialQuery={query} onPick={pick} onClose={() => {}} />
      </ApiProvider>,
    );
  return { api, user, pick, view };
}

it.each([
  ["", "", null],
  ["   ", "", null],
  [" - - ", "", null],
  [" 0-12 ", "012", null],
  [" 00-1 2 ", "0012", "0012"],
  ["  연습 손님  ", "연습 손님", "연습 손님"],
  ["  A-01 동  ", "A-01 동", "A-01 동"],
] as const)(
  "손님 검색어 %j의 목록·찾기 창 조회 조건을 유지한다",
  async (input, term, dialogTerm) => {
    const { api, view } = openDialog(input);
    const search = vi.spyOn(api, "searchCustomers").mockResolvedValue([]);
    async function advanceSearch() {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(149);
        expect(search).not.toHaveBeenCalled();
        await vi.advanceTimersByTimeAsync(1);
      });
    }

    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      const list = render(
        <ApiProvider value={api}>
          <CustomerScreen onStartOrder={() => {}} />
        </ApiProvider>,
      );
      fireEvent.change(screen.getByLabelText("손님 찾기"), { target: { value: input } });
      await advanceSearch();
      expect(search.mock.calls).toEqual([[term]]);
      list.unmount();
      search.mockClear();

      const dialog = view();
      await advanceSearch();
      expect(search.mock.calls).toEqual(dialogTerm === null ? [] : [[dialogTerm]]);
      dialog.unmount();
    } finally {
      vi.useRealTimers();
    }
  },
);

/** 끝나는 때를 테스트가 정하는 응답. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => (resolve = done));
  return { promise, resolve };
}

async function fill(user: ReturnType<typeof userEvent.setup>) {
  await screen.findByRole("button", { name: "등록 후 주문" });
  for (const [label, value] of Object.entries(FIELDS))
    await user.type(screen.getByLabelText(label), value);
}

async function changePhone(user: ReturnType<typeof userEvent.setup>, phone: string) {
  const input = screen.getByRole("textbox", { name: "손님 찾기" });
  await user.clear(input);
  await user.type(input, phone);
}

const submit = async (user: ReturnType<typeof userEvent.setup>) => {
  const button = await screen.findByRole("button", { name: "등록 후 주문" });
  await waitFor(() => expect(button).toBeEnabled());
  await user.click(button);
};

it("등록 뒤 조회에 실패하고 번호를 바꾸면 이전 손님 정보를 새 등록에 보내지 않는다", async () => {
  const { api, user, pick, view } = openDialog();
  vi.spyOn(api, "getCustomer").mockRejectedValueOnce(new Error("조회 실패"));
  const register = vi.spyOn(api, "createCustomer");
  view();
  await fill(user);
  await submit(user);
  await screen.findByRole("button", { name: "손님 정보 다시 조회" });
  expect(register.mock.calls[0]![0]).toEqual({
    phone: A,
    name: FIELDS.이름,
    address: FIELDS.주소,
    address_detail: FIELDS["상세 주소"],
    memo: FIELDS.메모,
  });

  await changePhone(user, B);
  await submit(user);
  await waitFor(() => expect(pick).toHaveBeenCalledOnce());
  expect(register.mock.calls[1]![0]).toEqual({ phone: B, ...EMPTY });
  expect(register.mock.calls[1]![1]).not.toBe(register.mock.calls[0]![1]);
  expect(pick.mock.calls[0]![0].phone).toBe(B);
});

it.each(["createCustomer", "getCustomer"] as const)(
  "번호를 바꾼 뒤 늦게 온 %s 응답은 새 번호 화면을 바꾸지 않는다",
  async (late) => {
    const { api, user, pick, view } = openDialog();
    const gate = deferred<void>();
    const real = api[late] as (...args: unknown[]) => Promise<unknown>;
    vi.spyOn(api, late).mockImplementationOnce((async (...args: unknown[]) => {
      const result = await real(...args);
      await gate.promise;
      return result;
    }) as never);
    const register = vi.mocked(
      late === "createCustomer" ? api.createCustomer : vi.spyOn(api, "createCustomer"),
    );
    view();
    await fill(user);
    await submit(user);
    await waitFor(() => expect(vi.mocked(api[late])).toHaveBeenCalledOnce());

    await changePhone(user, B);
    await screen.findByRole("button", { name: "등록 후 주문" });
    gate.resolve();
    await new Promise((done) => setTimeout(done, 20));
    expect(pick).not.toHaveBeenCalled();
    expect(screen.queryByText(/등록했어요/)).toBeNull();
    expect(screen.getByLabelText("이름")).toHaveValue("");

    await submit(user);
    await waitFor(() => expect(pick).toHaveBeenCalledOnce());
    expect(register.mock.calls[1]![0]).toEqual({ phone: B, ...EMPTY });
    expect(pick.mock.calls[0]![0].phone).toBe(B);
  },
);

it("번호를 바꾼 뒤 늦게 온 이전 손님 상세를 보여 주지 않는다", async () => {
  const { api, user, view } = openDialog();
  await api.createCustomer({ phone: A, name: FIELDS.이름 }, "existing");
  const gate = deferred<void>();
  const real = api.getCustomer;
  const query = vi.spyOn(api, "getCustomer").mockImplementationOnce(async (id) => {
    const found = await real(id);
    await gate.promise;
    return found;
  });
  view();
  await waitFor(() => expect(query).toHaveBeenCalledOnce());
  await changePhone(user, B);
  await screen.findByRole("button", { name: "등록 후 주문" });
  gate.resolve();
  await new Promise((done) => setTimeout(done, 20));
  expect(screen.queryByText(FIELDS.이름)).toBeNull();
  expect(screen.getByRole("button", { name: "등록 후 주문" })).toBeInTheDocument();
});

it("번호를 바꾸면 새 번호의 검색이 끝날 때까지 등록할 수 없다", async () => {
  const { user, view } = openDialog();
  view();
  await screen.findByRole("button", { name: "등록 후 주문" });
  const input = screen.getByRole("textbox", { name: "손님 찾기" });
  // 마지막 자리만 지웠다 다시 눌러도 이전 번호의 '없음' 결과를 쓰지 않는다.
  await user.type(input, "{Backspace}5");
  expect(screen.queryByRole("button", { name: "등록 후 주문" })).toBeNull();
  expect(await screen.findByRole("button", { name: "등록 후 주문" })).toBeInTheDocument();
});

it("창을 닫은 뒤 늦게 온 조회 응답으로 주문을 열지 않는다", async () => {
  const { api, user, pick, view } = openDialog();
  const gate = deferred<void>();
  const real = api.getCustomer;
  const query = vi.spyOn(api, "getCustomer").mockImplementationOnce(async (id) => {
    const found = await real(id);
    await gate.promise;
    return found;
  });
  const dialog = view();
  await submit(user);
  await waitFor(() => expect(query).toHaveBeenCalledOnce());
  dialog.unmount();
  gate.resolve();
  await new Promise((done) => setTimeout(done, 20));
  expect(pick).not.toHaveBeenCalled();
});

it("등록을 보내기 전에 번호를 고치면 입력을 남기고, 응답을 잃으면 같은 키로 다시 보낸다", async () => {
  const { api, user, pick, view } = openDialog("01000001235");
  const register = vi.spyOn(api, "createCustomer").mockRejectedValueOnce(new Error("응답 유실"));
  view();
  await fill(user);
  await changePhone(user, A);
  await submit(user);
  await waitFor(() => expect(register).toHaveBeenCalledOnce());
  await submit(user);
  await waitFor(() => expect(pick).toHaveBeenCalledOnce());
  expect(register.mock.calls[0]![0]).toMatchObject({ phone: A, name: FIELDS.이름 });
  expect(register.mock.calls[1]).toEqual(register.mock.calls[0]);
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

it("명부 화면은 신규 손님 폼에서 Enter로 한 번만 등록한다", async () => {
  const { api, user, view, pick } = openDialog();
  const create = vi.spyOn(api, "createCustomer");
  view();
  await user.type(await screen.findByLabelText("이름"), "손님{Enter}");
  await waitFor(() => expect(pick).toHaveBeenCalledOnce());
  expect(create).toHaveBeenCalledOnce();
});
