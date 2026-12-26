import { expect, it } from "vitest";
import { createMockServer, MOCK_STORE_ID } from "../../shared/api/mock/server";
import { defaults, range, xml, readColumns, columns } from "./model";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { ApiProvider } from "../../shared/api/context";
import { createApiClient } from "../../shared/api/client";

import { PracticeContext } from "../../shared/practice";
import { OrderListScreen } from "../OrderListScreen";

it("월요일부터 일요일, 윤년 월말, 역순 기간을 구분한다", () => {
  expect(range("2026-01-01", "week", "")).toEqual(["2025-12-29", "2026-01-04"]);
  expect(range("2024-02-20", "month", "")).toEqual(["2024-02-01", "2024-02-29"]);
  expect(range("2026-01-02", "custom", "2026-01-01")).toBeNull();
});
it("100건 밖 주문을 찾아 조건을 교차하고 XML에서 수식과 개인정보를 차단한다", () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders(80);
  mock.loadDemoOrders(80);
  const query = { ...defaults, start: "2026-10-01", end: "2026-12-22" };
  const all = mock.ledger(query).items;
  expect(all.length).toBeGreaterThan(100);
  const row = all[105]!;
  const found = mock.ledger({
    ...query,
    text: "#" + row.order_no,
    channel: row.channel,
    status: "accepted",
    method: row.payment_method ?? "",
  }).items;
  expect(found.map((o) => o.id)).toContain(row.id);
  expect(found.every((o) => o.channel === row.channel && o.order_no === row.order_no)).toBe(true);
  const file = xml([
    {
      ...row,
      contact_masked: null,
      item_lines: [{ name: " =1<&", quantity: 1, option_names: [] }],
    },
  ]);
  expect(file).toContain("' =1&lt;&amp;");
  expect(file).not.toContain(row.id);
  expect(
    new DOMParser().parseFromString(file, "application/xml").querySelector("parsererror"),
  ).toBeNull();
});
it("잘못된 폭과 중복 열은 초기화한다", () => {
  expect(readColumns(JSON.stringify(columns.map((c) => ({ ...c, width: -1 }))))).toEqual(columns);
  expect(readColumns(JSON.stringify(columns.map(() => columns[0])))).toEqual(columns);
});

it("Mock 월별 장부의 전화·이름·주소·메뉴 검색과 열 설정은 원문을 저장하지 않는다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders(50);
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const page = await api.listOrders();
  const row = page.items.find(
    (o) =>
      o.contact_masked?.address_short &&
      o.contact_masked?.customer_name &&
      o.contact_masked.phone_last4,
  )!;
  const detail = await api.getOrder(row.id);
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <OrderListScreen />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  await screen.findByRole("table");
  const change = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  change("조회 기간", "month");
  change("플랫폼", row.channel);
  change("결제방식", row.payment_method ?? "");
  change("주문상태", "accepted");
  for (const term of [
    detail.contact!.phone!,
    detail.contact!.customer_name!,
    detail.contact!.address!,
    row.item_lines[0]!.name,
  ]) {
    change("장부 검색", term);
    expect(document.getElementById("ledger-row-" + row.id)).toBeInTheDocument();
  }
  change("장부 검색", detail.contact!.phone!);
  fireEvent.click(screen.getByText("열 설정"));
  const table = screen.getByRole("table") as HTMLTableElement;
  expect(table.tBodies[0]!.rows[0]!.childNodes).toHaveLength(columns.length);
  const total = () => table.tFoot!.rows[0]!.querySelector("td.num");
  expect(total()?.getAttribute("data-column")).toBe("5");
  change("설정할 열", "5");
  fireEvent.click(screen.getByText("오른쪽"));
  expect(total()).toBe(table.tFoot!.rows[0]!.lastElementChild);
  fireEvent.click(screen.getByText("열 숨기기"));
  expect(total()).toBeNull();
  fireEvent.click(screen.getByText("기본 열 복원"));
  change("설정할 열", "4");
  fireEvent.click(screen.getByText("왼쪽"));
  expect(within(screen.getByRole("table")).getAllByRole("columnheader")[3]).toHaveTextContent(
    "메뉴",
  );
  fireEvent.click(screen.getByText("열 숨기기"));
  expect(screen.queryByRole("columnheader", { name: "메뉴 · 옵션" })).toBeNull();
  expect(readColumns()[3]).toMatchObject({ id: 4, visible: false });
  expect(xml([row])).not.toContain(detail.contact!.phone!);
  expect(xml([row])).not.toContain(detail.contact!.address!);
  expect(JSON.stringify(localStorage)).not.toContain(detail.contact!.phone!);
  localStorage.removeItem("kino.ledger.columns.v1");
});

it("수정한 메모는 유무만 남고 수금한 주문은 기간 미수에서 빠진다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders(50);
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const unpaid = () =>
    mock.ledger({ ...defaults, start: "2026-12-01", end: "2026-12-22", payment_status: "unpaid" })
      .items;
  const target = unpaid().find((o) => !o.has_note)!;
  const detail = await api.getOrder(target.id);
  await api.updateOrder(target.id, detail.version, { memo: "연습용 비공개" });
  expect(unpaid().find((o) => o.id === target.id)?.has_note).toBe(true);
  expect(xml(unpaid())).not.toContain("연습용 비공개");
  await api.recordPayment(
    target.id,
    { payment_method: "cash", payment_status: "paid" },
    "ledger-payment",
    await api.getOrder(target.id),
  );
  expect(unpaid().some((o) => o.id === target.id)).toBe(false);
});

it("장부의 메뉴 열을 숨겨도 주방·배달 화면은 기본 메뉴 열을 유지한다", async () => {
  const mock = createMockServer({ now: () => new Date("2026-12-22T13:00:00Z") });
  mock.loadDemoOrders();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  const key = "kino.ledger.columns.v1";
  const hidden = JSON.stringify(columns.map((c) => ({ ...c, visible: c.id !== 4 })));
  localStorage.setItem(key, hidden);
  try {
    render(
      <ApiProvider value={api}>
        <OrderListScreen kitchen />
      </ApiProvider>,
    );
    const table = await screen.findByRole("table");
    expect(within(table).queryByRole("columnheader", { name: "메뉴 · 옵션" })).toBeInTheDocument();
    expect(localStorage.getItem(key)).toBe(hidden);
  } finally {
    localStorage.removeItem(key);
  }
});
