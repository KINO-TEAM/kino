import orderCases from "../../../../../../fixtures/order-input-cases.json";
import hours from "../../../../../../fixtures/mvp/store-hours.json";
import { describe, expect, it } from "vitest";
import seed from "../../../../../../fixtures/seed/pizzanews-menu.json";
import { ApiError, createApiClient } from "../client";
import { createMockServer, MOCK_STORE_ID } from "./server";

function setup(now = () => new Date("2026-12-17T03:30:00Z")) {
  const server = createMockServer({ now });
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: server.fetch,
  });
  return { server, api };
}

const menu = (name: string) => seed.menu_items.find((m) => m.name === name)!;
const group = (name: string) => seed.option_groups.find((g) => g.name === name)!;
const option = (groupName: string, name: string) =>
  group(groupName).options.find((o) => o.name === name)!;

const halfHalf = menu("반반피자(R)");
const coke = option("음료 변경", "코카콜라500ml 변경");
const dough = group("R도우&엣지 선택").options[0]!;

async function problemOf(promise: Promise<unknown>) {
  const error = await promise.catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  return (error as ApiError).problem;
}

describe("Mock 메뉴 조회", () => {
  it("시드의 메뉴 그룹과 메뉴를 모두 준다(커서 페이지 이어 받기)", async () => {
    const { api } = setup();
    expect(await api.listMenuGroups()).toHaveLength(seed.menu_groups.length);
    const items = await api.listMenuItems();
    expect(items).toHaveLength(seed.menu_items.length);
    expect(items[0]).not.toHaveProperty("option_groups");
  });

  it("단건 조회는 옵션 그룹을 연결 순서대로 펼친다", async () => {
    const { api } = setup();
    const detail = await api.getMenuItem(halfHalf.id);
    expect(detail.option_groups.map((g) => g.id)).toEqual(halfHalf.option_group_ids);
  });

  it("다른 매장 경로는 404 STORE_NOT_FOUND", async () => {
    const server = createMockServer();
    const other = createApiClient({
      baseUrl: "",
      storeId: "00000000-0000-4000-8000-000000000999",
      token: "dev",
      fetch: server.fetch,
    });
    expect((await problemOf(other.listMenuGroups())).code).toBe("STORE_NOT_FOUND");
  });
});

describe("Mock 주문 금액(계약 2-1절)", () => {
  const halfHalfBody = (flavors: string[]) => ({
    items: [
      {
        menu_item_id: halfHalf.id,
        quantity: 1,
        options: [
          { option_id: coke.id },
          { option_id: dough.id },
          ...flavors.map((n) => ({ option_id: option("반반피자메뉴 선택", n).id })),
        ],
      },
    ],
  });

  it("옵션 순서만 달라도 기존 가격을 지키고 맛을 바꾸면 새 견적을 검증한다", async () => {
    const { api } = setup();
    const original = halfHalfBody(["불고기", "페페로니"]);
    const created = await api.createOrder(original, "half");
    const snapshot = await api.getOrder(created.id);
    const order_item_id = snapshot.items[0]!.id;
    const menu = await api.getMenuItem(halfHalf.id);
    const raised = await api.updateMenuItem(menu.id, menu.version, {
      price: { ...menu.price, amount: menu.price.amount + 1000 },
    });
    const unchanged = [
      {
        ...original.items[0]!,
        order_item_id,
        options: original.items[0]!.options.slice().reverse(),
      },
    ];
    expect((await api.quoteOrderEdit(created.id, 1, unchanged)).total).toEqual(created.total);
    const other = group("반반피자메뉴 선택").options.find(
      (o) => !["불고기", "페페로니"].includes(o.name),
    )!;
    const replacement = halfHalfBody(["불고기", other.name]);
    const change = [{ ...replacement.items[0]!, order_item_id }];
    const preview = await api.quoteOrderEdit(created.id, 1, change);
    expect(preview.total).toEqual((await api.quoteOrder(replacement)).total);
    await api.updateMenuItem(menu.id, raised.version, { price: menu.price });
    expect(
      (
        await problemOf(
          api.updateOrder(created.id, 1, { items: change, expected_total: preview.total.amount }),
        )
      ).code,
    ).toBe("QUOTE_CHANGED");
    expect(await api.getOrder(created.id)).toEqual(snapshot);
    const fresh = await api.quoteOrderEdit(created.id, 1, change);
    await api.updateOrder(created.id, 1, { items: change, expected_total: fresh.total.amount });
    const result = await api.getOrder(created.id);
    expect(result.id).toBe(created.id);
    expect(result.items[0]!.selected_options.map((o) => o.option_id)).toContain(other.id);
    expect(result.total).toEqual(fresh.total);
  });

  it("반반피자는 두 맛 중 비싼 쪽 추가 금액 하나만 더한다(price_rule max)", async () => {
    const { api } = setup();
    const expensive = group("반반피자메뉴 선택").options.reduce((a, b) =>
      b.price_delta.amount > a.price_delta.amount ? b : a,
    );
    const quote = await api.quoteOrder(halfHalfBody(["불고기", expensive.name]));
    const line = quote.items[0]!;
    expect(line.unit_price.amount).toBe(
      halfHalf.price.amount +
        coke.price_delta.amount +
        dough.price_delta.amount +
        expensive.price_delta.amount,
    );
    expect(line.selected_options.map((o) => o.option_group_name)).toContain("반반피자메뉴 선택");
  });

  it("sum 그룹은 price_delta × 수량을 더하고 줄 합계는 단가 × 수량", async () => {
    const { api } = setup();
    const sauce = option("소스 추가", "피클 추가");
    const body = halfHalfBody(["불고기", "콤비네이션"]);
    body.items[0]!.quantity = 3;
    body.items[0]!.options.push({ option_id: sauce.id });
    const quote = await api.quoteOrder(body);
    const unit = halfHalf.price.amount + coke.price_delta.amount + sauce.price_delta.amount;
    expect(quote.items[0]!.unit_price.amount).toBe(unit);
    expect(quote.total.amount).toBe(unit * 3);
  });

  it("필수 그룹을 안 고르면 422 OPTION_SELECTION_INVALID", async () => {
    const { api } = setup();
    const problem = await problemOf(api.quoteOrder(halfHalfBody(["불고기"])));
    expect(problem.code).toBe("OPTION_SELECTION_INVALID");
    expect(problem.errors?.[0]?.option_group_id).toBe(group("반반피자메뉴 선택").id);
  });

  it("가격·이름 같은 모르는 필드는 422 VALIDATION_FAILED", async () => {
    const { server } = setup();
    const response = await server.fetch(`/v1/stores/${MOCK_STORE_ID}/orders/quote`, {
      method: "POST",
      body: JSON.stringify({ items: [{ menu_item_id: halfHalf.id, quantity: 1, price: 1 }] }),
    });
    expect(response.status).toBe(422);
    expect((await response.json()).code).toBe("VALIDATION_FAILED");
  });
});

describe("Mock 주문 저장", () => {
  const simple = () => {
    const item = seed.menu_items.find((m) => m.option_group_ids.length === 0)!;
    return { item, body: { items: [{ menu_item_id: item.id, quantity: 2 }], memo: " 덜 맵게 " } };
  };

  it.each(orderCases.cases)("공통 주문 입력 $name", async ({ fields, valid, stored_label }) => {
    const { server, api } = setup();
    const body = JSON.stringify({ ...orderCases.base, ...fields });
    for (const suffix of ["/quote", ""]) {
      const response = await server.fetch(`/v1/stores/${MOCK_STORE_ID}/orders${suffix}`, {
        method: "POST",
        headers: { "Idempotency-Key": "contract-order" },
        body,
      });
      if (!valid) {
        expect(response.status).toBe(422);
        expect((await response.json()).code).toBe("VALIDATION_FAILED");
      } else {
        expect(response.status).toBe(suffix ? 200 : 201);
        if (!suffix && stored_label !== undefined) {
          const stored = await api.getOrder((await response.json()).id);
          expect(stored.table_label).toBe(stored_label);
        }
      }
    }
    expect((await api.listOrders()).items).toHaveLength(valid ? 1 : 0);
  });

  it("같은 멱등 키 + 같은 본문은 주문을 하나만 만들고 같은 응답을 돌려준다", async () => {
    const { api, server } = setup();
    const { body } = simple();
    const first = await api.createOrder(body, "key-1");
    const second = await server.fetch(`/v1/stores/${MOCK_STORE_ID}/orders`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Idempotency-Key": "key-1" },
    });
    expect(second.headers.get("Idempotent-Replayed")).toBe("true");
    expect(Object.keys(first).sort()).toEqual([
      "business_date",
      "channel",
      "id",
      "order_no",
      "ordered_at",
      "status",
      "total",
      "version",
    ]);
    expect(await second.json()).toEqual(first);
    expect((await api.getOrder(first.id)).memo).toBe("덜 맵게");
    expect((await api.listOrders()).items).toHaveLength(1);
  });

  it("주문 키는 다른 업무와 분리하고 성공 응답은 수정 후에도 처음 값만 재생한다", async () => {
    const { api } = setup();
    const { body } = simple();
    await api.createMenuGroup("테스트", "shared");
    const input = { ...body, contact: { phone: "01000001234" }, store_request: "연습 요청" };
    const first = await api.createOrder(input, "shared");
    expect(first.channel).toBe("pos");
    expect(first).not.toHaveProperty("contact");
    expect(first).not.toHaveProperty("store_request");
    await api.updateOrder(first.id, first.version, { memo: "변경" });
    expect(await api.createOrder(input, "shared")).toEqual(first);
    expect((await api.getOrder(first.id)).version).toBe(2);
  });

  it("품절 실패 후 같은 입력으로 재시도할 수 있고 다른 입력은 거부한다", async () => {
    const { api } = setup();
    const { item, body } = simple();
    const original = await api.getMenuItem(item.id);
    const sold = await api.updateMenuItem(item.id, original.version, { sale_status: "sold_out" });
    expect((await problemOf(api.createOrder(body, "retry"))).code).toBe("MENU_ITEM_SOLD_OUT");
    await api.updateMenuItem(item.id, sold.version, { sale_status: "on_sale" });
    expect((await problemOf(api.createOrder({ ...body, memo: "변경" }, "retry"))).code).toBe(
      "IDEMPOTENCY_KEY_REUSED",
    );
    const created = await api.createOrder(body, "retry");
    expect(created.order_no).toBe(1);
    expect((await api.listOrders()).items).toHaveLength(1);
  });

  it("같은 키 + 다른 본문은 422 IDEMPOTENCY_KEY_REUSED, 키 없으면 400", async () => {
    const { api, server } = setup();
    const { body } = simple();
    await api.createOrder(body, "key-1");
    const reused = await problemOf(api.createOrder({ ...body, memo: "다른 주문" }, "key-1"));
    expect(reused.code).toBe("IDEMPOTENCY_KEY_REUSED");
    const response = await server.fetch(`/v1/stores/${MOCK_STORE_ID}/orders`, {
      method: "POST",
      body: JSON.stringify(body),
    });
    expect(response.status).toBe(400);
  });

  it("서버가 금액·영업일·상태를 정하고 목록은 최근 주문부터 요약을 준다", async () => {
    // 한국 시간 12월 17일 01:30 → 마감 05:00 기준 12월 16일 영업일
    const { api } = setup(() => new Date("2026-12-16T16:30:00Z"));
    const { item, body } = simple();
    const created = await api.createOrder(body, "key-1");
    const order = await api.getOrder(created.id);
    expect(order).toMatchObject({
      status: "accepted",
      channel: "pos",
      business_date: "2026-12-16",
      memo: "덜 맵게",
      total: { amount: item.price.amount * 2, currency: "KRW" },
    });
    const list = await api.listOrders();
    expect(list.business_date).toBe("2026-12-16");
    expect(list.items[0]).toMatchObject({ id: order.id, item_count: 2 });
    expect(order).toMatchObject(created);
    expect((await api.listOrders({ business_date: "2026-12-17" })).items).toHaveLength(0);
  });

  it("목록 항목은 메뉴·옵션 이름을 주고, 응답 summary는 영업일 전체 건수·합계다", async () => {
    const { api } = setup();
    const first = await api.createOrder(
      {
        items: [
          {
            menu_item_id: halfHalf.id,
            quantity: 1,
            options: [
              { option_id: dough.id },
              { option_id: coke.id },
              { option_id: option("반반피자메뉴 선택", "불고기").id },
              { option_id: option("반반피자메뉴 선택", "페페로니").id },
            ],
          },
        ],
      },
      "key-a",
    );
    const { body } = simple();
    const second = await api.createOrder(body, "key-b");
    const list = await api.listOrders();
    expect(list.summary).toMatchObject({
      order_count: 2,
      total: { amount: first.total.amount + second.total.amount, currency: "KRW" },
    });
    const summary = list.items.find((o) => o.id === first.id)!;
    expect(summary.item_lines).toEqual([
      {
        name: halfHalf.name,
        quantity: 1,
        option_names: (await api.getOrder(first.id)).items[0]!.selected_options.map((o) => o.name),
      },
    ]);
    expect(summary.item_lines[0]!.option_names).toEqual(
      expect.arrayContaining([dough.name, coke.name, "불고기", "페페로니"]),
    );
    expect(summary).not.toHaveProperty("item_lines.0.line_total");
  });

  it("summary는 채널별·시간대별로 나눠 주고, 나눈 합은 전체와 같다(연습용 예시 주문 포함)", async () => {
    const { api, server } = setup(() => new Date("2026-12-17T12:30:00Z")); // 한국 21:30
    const added = server.loadDemoOrders(30);
    expect(added).toBeGreaterThan(10);
    await api.createOrder(simple().body, "key-pos");
    const { summary, items } = await api.listOrders();
    expect(summary.order_count).toBe(added + 1);
    const sum = (list: { order_count: number; total: { amount: number } }[]) =>
      list.reduce((a, b) => ({ n: a.n + b.order_count, won: a.won + b.total.amount }), {
        n: 0,
        won: 0,
      });
    expect(sum(summary.by_channel)).toEqual({ n: summary.order_count, won: summary.total.amount });
    expect(sum(summary.by_hour)).toEqual({ n: summary.order_count, won: summary.total.amount });
    expect(summary.by_hour.at(-1)!.hour).toBe(21);
    expect(items[0]!.ordered_at >= items[1]!.ordered_at).toBe(true);
    server.clearOrders();
    expect((await api.listOrders()).summary.order_count).toBe(0);
  });
});

describe("Mock 주문 방식·손님·결제(계약 3-3절 제안)", () => {
  const cokeOnly = { menu_item_id: menu("버팔로윙(8조각) 추가").id, quantity: 2 };

  it("합계 = 메뉴 합 + 배달비 − 할인, 미리 계산과 주문 생성이 같다", async () => {
    const { api } = setup();
    const body = {
      items: [cokeOnly],
      adjustments: [
        { kind: "delivery_fee" as const, name: "배달비", amount: 2000 },
        { kind: "discount" as const, name: "단골 할인", amount: 500 },
      ],
    };
    const quote = await api.quoteOrder(body);
    const itemsTotal = quote.items_total.amount;
    expect(quote.total.amount).toBe(itemsTotal + 2000 - 500);
    const order = await api.createOrder(body, "adj-1");
    expect(order.total).toEqual(quote.total);
    expect((await api.getOrder(order.id)).adjustments.map((a) => a.amount.amount)).toEqual([
      2000, 500,
    ]);
  });

  it("합계가 0 미만이 되는 할인은 422 ADJUSTMENT_INVALID, 주문이 남지 않는다", async () => {
    const { api } = setup();
    const body = {
      items: [cokeOnly],
      adjustments: [{ kind: "discount" as const, name: "할인", amount: 10_000_000 }],
    };
    expect((await problemOf(api.createOrder(body, "adj-2"))).code).toBe("ADJUSTMENT_INVALID");
    expect((await api.listOrders()).items).toHaveLength(0);
  });

  it("음수 금액·모르는 조정 종류는 422", async () => {
    const { api } = setup();
    for (const adj of [
      { kind: "discount", name: "x", amount: -1 },
      { kind: "tip", name: "x", amount: 1 },
    ]) {
      const body = { items: [cokeOnly], adjustments: [adj] } as never;
      expect((await problemOf(api.quoteOrder(body))).code).toBe("VALIDATION_FAILED");
    }
  });

  it("새 번호는 주문에만 기록하고 명부는 명시적으로 등록한다", async () => {
    const { api } = setup();
    const missing = { items: [cokeOnly], fulfillment_type: "delivery" as const };
    expect((await problemOf(api.createOrder(missing, "missing"))).code).toBe("VALIDATION_FAILED");
    const contact = { phone: "010-0000-1234", address: "예시동 1", address_detail: "1층" };
    const guest = await api.createOrder({ ...missing, contact }, "guest");
    expect(await api.getOrder(guest.id)).toMatchObject({
      customer_id: null,
      contact: { phone: "01000001234", address: "예시동 1" },
    });
    expect(await api.searchCustomers("1234")).toEqual([]);
    const c = await api.createCustomer(contact, "register");
    const known = await api.createOrder({ ...missing, customer_id: c.id }, "known");
    expect(await api.getOrder(known.id)).toMatchObject({
      customer_id: c.id,
      contact: { address: "예시동 1", address_detail: "1층" },
    });
    const moved = await api.createOrder(
      { ...missing, customer_id: c.id, contact: { address: "예시동 2" } },
      "new-address",
    );
    expect(await api.getOrder(moved.id)).toMatchObject({
      id: moved.id,
      contact: { phone: "01000001234", address: "예시동 2", address_detail: null },
    });
    expect(await api.getCustomer(c.id)).toMatchObject({
      order_count: 2,
      address: "예시동 1",
      address_detail: "1층",
    });
    expect((await api.getOrder(guest.id)).customer_id).toBeNull();
    const cleared = await api.createOrder(
      { ...missing, customer_id: c.id, contact: { address_detail: "" } },
      "clear",
    );
    expect((await api.getOrder(cleared.id)).contact?.address_detail).toBeNull();
  });

  it("등록 고객도 실제 배달 주소가 없거나 공백이면 접수하지 않는다", async () => {
    const { api } = setup();
    const c = await api.createCustomer({ phone: "01000007777" }, "customer");
    const body = { items: [cokeOnly], customer_id: c.id, fulfillment_type: "delivery" as const };
    expect((await problemOf(api.createOrder(body, "missing"))).status).toBe(422);
    expect(
      (await problemOf(api.createOrder({ ...body, contact: { address: "  " } }, "blank"))).status,
    ).toBe(422);
    expect((await api.listOrders()).items).toEqual([]);
    const saved = await api.createOrder({ ...body, contact: { address: "새 배송지" } }, "delivery");
    expect((await api.getOrder(saved.id)).contact?.address).toBe("새 배송지");
    expect((await api.getCustomer(c.id)).address).toBeNull();
  });

  it("주문 번호는 영업일마다 1부터 늘고, 목록 연락처는 가려서 준다", async () => {
    const { api } = setup();
    await api.createOrder(
      { items: [cokeOnly], fulfillment_type: "dine_in", table_label: "홀 2" },
      "n-1",
    );
    await api.createOrder(
      {
        items: [cokeOnly],
        fulfillment_type: "delivery",
        contact: {
          customer_name: "김예시",
          phone: "01000005678",
          address: "대전 유성구 봉명동 예시로 1",
        },
      },
      "n-2",
    );
    const page = await api.listOrders();
    expect(page.items.map((o) => o.order_no)).toEqual([2, 1]);
    expect(page.items[0]!.contact_masked).toEqual({
      customer_name: "김**",
      phone_last4: "5678",
      address_short: "봉명동",
    });
    expect(JSON.stringify(page.items)).not.toContain("01000005678");
    expect(page.items[1]!.table_label).toBe("홀 2");
  });

  it("미수 필터·요약, 수금 기록하면 받음으로 바뀐다", async () => {
    const { api } = setup();
    const order = await api.createOrder({ items: [cokeOnly], payment_method: "cash" }, "p-1");
    await api.createOrder(
      { items: [cokeOnly], payment_method: "card", payment_status: "paid" },
      "p-2",
    );
    const before = await api.listOrders({ payment_status: "unpaid" });
    expect(before.items.map((o) => o.id)).toEqual([order.id]);
    expect(before.summary.unpaid).toEqual({ order_count: 1, total: order.total });

    const paid = await api.recordPayment(
      order.id,
      {
        payment_method: "cash",
        payment_status: "paid",
      },
      "receipt",
      order,
    );
    expect(Object.keys(paid).sort()).toEqual([
      "id",
      "paid_at",
      "payment_method",
      "payment_status",
      "version",
    ]);
    expect(
      await api.recordPayment(
        order.id,
        { payment_method: "cash", payment_status: "paid" },
        "receipt",
        order,
      ),
    ).toEqual(paid);
    expect(paid.payment_status).toBe("paid");
    expect(paid.paid_at).not.toBeNull();
    expect((await api.listOrders({ payment_status: "unpaid" })).items).toHaveLength(0);
  });

  it("손님 정보 고치기는 버전이 맞아야 하고, 지난 주문 연락처는 그대로다", async () => {
    const { api } = setup();
    const saved = await api.createCustomer(
      { phone: "01000004321", address: "옛 주소 예시동" },
      "save",
    );
    const order = await api.createOrder(
      {
        customer_id: saved.id,
        items: [cokeOnly],
        fulfillment_type: "delivery",
        contact: { phone: "01000004321", address: "옛 주소 예시동" },
      },
      "c-1",
    );
    const customer = await api.getCustomer((await api.getOrder(order.id)).customer_id!);
    const updated = await api.updateCustomer(customer.id, customer.version, {
      address: "새 주소 예시동",
      memo: "벨 누르지 말기",
    });
    expect(Object.keys(updated).sort()).toEqual(["id", "updated_at", "version"]);
    expect(await api.getCustomer(updated.id)).toMatchObject({
      address: "새 주소 예시동",
      memo: "벨 누르지 말기",
      version: 2,
    });
    expect((await problemOf(api.updateCustomer(customer.id, 1, { memo: "x" }))).code).toBe(
      "VERSION_CONFLICT",
    );
    expect((await api.getOrder(order.id)).contact?.address).toBe("옛 주소 예시동");
  });

  it("등록과 재생은 연락처를 빼고 동일한 최초 결과만 준다", async () => {
    const { api } = setup();
    const body = { phone: "01000004321", name: "연습", address: "예시동", memo: "가상" };
    const customer = await api.createCustomer(body, "same");
    expect(Object.keys(customer).sort()).toEqual(["created_at", "id", "version"]);
    await api.updateCustomer(customer.id, customer.version, { name: "수정" });
    expect(await api.createCustomer(body, "same")).toEqual(customer);
    expect((await problemOf(api.createCustomer({ ...body, name: "다른 입력" }, "same"))).code).toBe(
      "IDEMPOTENCY_KEY_REUSED",
    );
    expect((await api.getCustomer(customer.id)).name).toBe("수정");
  });

  it("같은 번호로 손님을 두 번 등록하면 409", async () => {
    const { api } = setup();
    await api.createCustomer({ phone: "010-0000-1111", name: "예시" }, "k-1");
    expect((await problemOf(api.createCustomer({ phone: "01000001111" }, "k-2"))).code).toBe(
      "CUSTOMER_PHONE_TAKEN",
    );
  });

  it("예시 데이터는 가짜 번호만 쓴다", async () => {
    const { server, api } = setup();
    server.loadDemoOrders();
    const all = await api.searchCustomers("");
    expect(all.length).toBeGreaterThan(5);
    for (const c of all) expect(c.phone).toMatch(/^0100000\d{4}$/);
    expect(all.some((c) => c.order_count > 0)).toBe(true);
  });
});

describe("Mock 메뉴 고치기·손님 요약(계약 3-4절 제안)", () => {
  it("메뉴 가격·품절을 고치면 버전이 오르고, 지난 주문 스냅샷은 그대로다", async () => {
    const { api } = setup();
    const wing = menu("버팔로윙(8조각) 추가");
    const order = await api.createOrder({ items: [{ menu_item_id: wing.id, quantity: 1 }] }, "m-1");
    const before = await api.getMenuItem(wing.id);
    const updated = await api.updateMenuItem(wing.id, before.version, {
      price: { amount: before.price.amount + 1000, currency: "KRW" },
      sale_status: "sold_out",
    });
    expect(updated).toMatchObject({ version: before.version + 1, sale_status: "sold_out" });
    expect((await api.getOrder(order.id)).total).toEqual(order.total);
    expect((await problemOf(api.updateMenuItem(wing.id, before.version, { name: "x" }))).code).toBe(
      "VERSION_CONFLICT",
    );
    expect(
      (await problemOf(api.createOrder({ items: [{ menu_item_id: wing.id, quantity: 1 }] }, "m-2")))
        .code,
    ).toBe("MENU_ITEM_SOLD_OUT");
  });

  it("옵션을 품절로 바꾸면 그 옵션을 고른 주문이 막힌다", async () => {
    const { api } = setup();
    await api.setOptionSaleStatus(group("음료 변경").id, coke.id, "sold_out");
    const detail = await api.getMenuItem(halfHalf.id);
    const changed = detail.option_groups.find((g) => g.name === "음료 변경")!;
    expect(changed.options.find((o) => o.id === coke.id)!.sale_status).toBe("sold_out");
  });

  it("메뉴 등록은 이름·가격을 검사하고 목록에 더해진다", async () => {
    const { api } = setup();
    const created = await api.createMenuItem(
      { name: "예시 감자튀김", price: { amount: 3000, currency: "KRW" } },
      "new-1",
    );
    expect((await api.listMenuItems()).some((m) => m.id === created.id)).toBe(true);
    expect(
      (
        await problemOf(
          api.createMenuItem({ name: "", price: { amount: 1, currency: "KRW" } }, "new-2"),
        )
      ).code,
    ).toBe("VALIDATION_FAILED");
  });

  it("손님 상세에 미수 합계와 많이 시킨 메뉴가 온다", async () => {
    const { api } = setup();
    const wing = { menu_item_id: menu("버팔로윙(8조각) 추가").id, quantity: 3 };
    const contact = { phone: "01000007777", address: "예시동 1" };
    const saved = await api.createCustomer(contact, "save");
    const first = await api.createOrder(
      {
        customer_id: saved.id,
        items: [wing],
        fulfillment_type: "delivery",
        contact,
        payment_method: "cash",
      },
      "t-1",
    );
    await api.createOrder(
      {
        customer_id: saved.id,
        items: [wing],
        fulfillment_type: "delivery",
        contact,
        payment_status: "paid",
      },
      "t-2",
    );
    const detail = await api.getCustomer((await api.getOrder(first.id)).customer_id!);
    expect(detail.unpaid_total).toEqual(first.total);
    expect(detail.top_items[0]).toEqual({ name: "버팔로윙(8조각) 추가", quantity: 6 });
  });

  it("3-4 제안: 메뉴 분류를 만들고 이름·순서를 바꾸고, 빈 분류만 지운다", async () => {
    const { api } = setup();
    const before = await api.listMenuGroups();
    const made = await api.createMenuGroup("점심 세트", "group-1");
    expect(made.sort_order).toBeGreaterThan(before.at(-1)!.sort_order);
    expect((await problemOf(api.createMenuGroup("점심 세트", "group-2"))).code).toBe(
      "VALIDATION_FAILED",
    );

    const renamed = await api.updateMenuGroup(made.id, made.version, { name: "점심셋트" });
    expect(renamed).toMatchObject({ name: "점심셋트", version: 2 });
    expect((await problemOf(api.updateMenuGroup(made.id, 1, { name: "x" }))).code).toBe(
      "VERSION_CONFLICT",
    );

    const first = before[0]!;
    await api.updateMenuGroup(made.id, renamed.version, { sort_order: first.sort_order - 1 });
    expect((await api.listMenuGroups())[0]!.name).toBe("점심셋트");

    expect((await problemOf(api.deleteMenuGroup(first.id, first.version))).code).toBe(
      "MENU_GROUP_NOT_EMPTY",
    );
    const now = (await api.listMenuGroups())[0]!;
    await api.deleteMenuGroup(now.id, now.version);
    expect((await api.listMenuGroups()).map((g) => g.name)).not.toContain("점심셋트");
  });
});

describe("연습 주문 수정", () => {
  const menuId = seed.menu_items.find((m) => !m.option_group_ids.length && m.price.amount > 0)!.id;
  const items = [{ menu_item_id: menuId, quantity: 1 }];
  const twice = [{ menu_item_id: menuId, quantity: 2 }];
  it("접수한 수량을 유지하고 추가한 수량만 새 단가로 견적·저장한다", async () => {
    const { api } = setup();
    const body = { items, adjustments: [{ kind: "discount" as const, name: "할인", amount: 100 }] };
    const created = await api.createOrder(body, "initial");
    const before = await api.getOrder(created.id);
    const original = before.items[0]!;
    const menu = await api.getMenuItem(menuId);
    const price = { ...menu.price, amount: menu.price.amount + 2000 };
    await api.updateMenuItem(menuId, menu.version, { price });
    const next = [{ ...twice[0]!, order_item_id: original.id }];
    const quote = await api.quoteOrderEdit(created.id, 1, next);
    const amount = original.unit_price.amount + price.amount;
    expect(quote.total.amount).toBe(amount - 100);
    expect(quote.items[0]?.line_total.amount).toBe(amount);
    expect(await api.getOrder(created.id)).toEqual(before);
    expect(
      await api.updateOrder(created.id, 1, { items: next, expected_total: amount - 100 }),
    ).toEqual({ id: created.id, version: 2 });
    const edited = await api.getOrder(created.id);
    expect(edited).toMatchObject({
      ...created,
      version: 2,
      total: quote.total,
      items: [original, { unit_price: price, quantity: 1 }],
    });
    expect(edited.items[1]!.id).not.toBe(original.id);
    expect(await api.createOrder(body, "initial")).toEqual(created);
    expect((await api.listOrders()).items).toHaveLength(1);
    expect((await problemOf(api.quoteOrderEdit(created.id, 1, next))).status).toBe(412);
    const remaining = [{ ...items[0]!, order_item_id: edited.items[1]!.id }];
    await api.updateOrder(created.id, 2, { items: remaining, expected_total: price.amount - 100 });
    expect((await api.getOrder(created.id)).items).toEqual([edited.items[1]]);
  });

  it("기존 품절 메뉴는 유지하고 새 수량은 거부하며 다른 주문의 줄을 가져오지 않는다", async () => {
    const { api } = setup();
    const first = await api.createOrder({ items }, "a");
    const second = await api.createOrder({ items }, "b");
    const order = await api.getOrder(first.id);
    const menu = await api.getMenuItem(menuId);
    await api.updateMenuItem(menuId, menu.version, { sale_status: "sold_out" });
    const keep = { ...items[0]!, order_item_id: order.items[0]!.id };
    expect((await problemOf(api.quoteOrderEdit(second.id, 1, [keep]))).status).toBe(422);
    expect((await problemOf(api.quoteOrderEdit(first.id, 1, [keep, keep]))).status).toBe(422);
    expect(
      (await problemOf(api.quoteOrderEdit(first.id, 1, [{ ...keep, quantity: 2 }]))).code,
    ).toBe("MENU_ITEM_SOLD_OUT");
    const another = seed.menu_items.find(
      (m) => m.id !== menuId && !m.option_group_ids.length && m.sale_status === "on_sale",
    )!;
    const change = [keep, { menu_item_id: another.id, quantity: 1 }];
    const quote = await api.quoteOrderEdit(first.id, 1, change);
    await api.updateOrder(first.id, 1, { items: change, expected_total: quote.total.amount });
    const result = await api.getOrder(first.id);
    expect(result.items[0]).toEqual(order.items[0]);
    expect(result.id).toBe(first.id);
    expect(result.order_no).toBe(first.order_no);
  });

  it("기존 주문 한 건만 변경하고 버전과 견적이 다르면 거부한다", async () => {
    const { api } = setup();
    const adjustments = [{ kind: "delivery_fee" as const, name: "배달비", amount: 2100 }];
    const order = await api.createOrder({ items, adjustments }, "before");
    const priced = await api.quoteOrder({ items: twice, adjustments });
    const body = { items: twice, expected_total: priced.total.amount, memo: "연습 메모" };
    expect(
      (await problemOf(api.updateOrder(order.id, 1, { ...body, expected_total: 0 }))).code,
    ).toBe("QUOTE_CHANGED");
    expect(await api.updateOrder(order.id, 1, body)).toEqual({ id: order.id, version: 2 });
    expect((await problemOf(api.updateOrder(order.id, 1, body))).status).toBe(412);
    expect(await api.getOrder(order.id)).toMatchObject({
      order_no: order.order_no,
      ordered_at: order.ordered_at,
      total: priced.total,
      version: 2,
      memo: body.memo,
    });
    const list = await api.listOrders();
    expect(list.summary).toMatchObject({ order_count: 1, total: priced.total });
    expect(JSON.stringify(list)).not.toContain(body.memo);
  });
  it("받은 금액은 보호하고 메모만 고치면 주문 당시 항목을 그대로 둔다", async () => {
    const { api } = setup();
    const order = await api.createOrder(
      { items, payment_status: "paid", payment_method: "cash" },
      "paid",
    );
    const priced = await api.quoteOrder({ items: twice });
    expect(
      (
        await problemOf(
          api.updateOrder(order.id, 1, { items: twice, expected_total: priced.total.amount }),
        )
      ).code,
    ).toBe("PAID_TOTAL_CHANGED");
    const original = await api.getOrder(order.id);
    await api.updateOrder(order.id, 1, { store_request: "포크 제외" });
    expect(await api.getOrder(order.id)).toEqual({
      ...original,
      store_request: "포크 제외",
      version: 2,
    });
  });
});

describe("합성 매장별 영업일", () => {
  const body = {
    items: [
      { menu_item_id: seed.menu_items.find((m) => !m.option_group_ids.length)!.id, quantity: 1 },
    ],
  };
  it.each(hours.examples)("%s · %s", async (name, at, day) => {
    const store = name === "mock" ? hours.mock : hours.shift;
    const server = createMockServer({ store, now: () => new Date(at!) });
    const client = (storeId: string) =>
      createApiClient({ storeId, baseUrl: "", token: "dev", fetch: server.fetch });
    const api = client(store.storeId);
    const order = await api.createOrder(body, "test");
    expect((await api.getOrder(order.id)).business_date).toBe(day);
    expect((await api.listOrders()).business_date).toBe(day);
    const foreign = client(name === "mock" ? hours.shift.storeId : hours.mock.storeId);
    expect((await problemOf(foreign.listOrders())).code).toBe("STORE_NOT_FOUND");
  });
  it("분 단위 마감, 잘못된 매장 설정과 생성 뒤 설정 변조를 구별한다", async () => {
    const store = { ...hours.mock, cutoff: "04:31" };
    const now = () => new Date("2026-12-17T04:30:00+09:00");
    const server = createMockServer({ store, now });
    store.cutoff = "04:00";
    const api = createApiClient({
      storeId: store.storeId,
      baseUrl: "",
      token: "dev",
      fetch: server.fetch,
    });
    expect((await api.listOrders()).business_date).toBe("2026-12-16");
    for (const bad of [
      { cutoff: "24:00" },
      { cutoff: "04:60" },
      { timeZone: "UTC" },
      { storeId: "" },
    ]) {
      expect(() => createMockServer({ store: { ...store, ...bad } })).toThrow();
    }
  });
});

it("카탈로그 생성 키는 업무별로 독립이고 다른 입력을 재생하지 않는다", async () => {
  const { api } = setup();
  const item = {
    name: "합성 메뉴",
    price: { amount: 9000, currency: "KRW" as const },
    menu_group_id: null,
  };
  const a = await api.createMenuItem(item, "key");
  expect(await api.createMenuItem(item, "key")).toEqual(a);
  expect((await problemOf(api.createMenuItem({ ...item, name: "변경" }, "key"))).code).toBe(
    "IDEMPOTENCY_KEY_REUSED",
  );
  const group = await api.createMenuGroup("합성 분류", "key");
  expect(group.id).not.toBe(a.id);
  expect((await problemOf(api.createMenuGroup("변경", "key"))).code).toBe("IDEMPOTENCY_KEY_REUSED");
  expect(await api.createMenuGroup("합성 분류", "key")).toEqual(group);
});

it("한 연습 서버에서 다른 합성 세션의 생성 결과를 재생하지 않는다", async () => {
  const { api, server } = setup();
  const other = createApiClient({
    storeId: MOCK_STORE_ID,
    token: "other-demo",
    baseUrl: "",
    fetch: server.fetch,
  });
  const a = await api.createMenuGroup("세션 A", "same");
  expect((await other.createMenuGroup("세션 B", "same")).id).not.toBe(a.id);
});

it("메뉴와 분류 생성 키는 64자까지 허용한다", async () => {
  const { api } = setup();
  const key = "x".repeat(64);
  const menu = {
    name: "경계",
    price: { amount: 9000, currency: "KRW" as const },
    menu_group_id: null,
  };
  await api.createMenuGroup("경계", key);
  await api.createMenuItem(menu, key);
  for (const result of [
    api.createMenuGroup("긴 키", key + "y"),
    api.createMenuItem(menu, key + "y"),
  ])
    expect((await problemOf(result)).code).toBe("IDEMPOTENCY_KEY_REQUIRED");
});

describe("수금 직전의 주문 개정과 표시 금액", () => {
  const cokeOnly = { menu_item_id: menu("코카콜라500ml 추가").id, quantity: 1 };
  const cash = { payment_method: "cash", payment_status: "paid" } as const;
  it("주문 금액만 다르거나 버전만 달라도 수금하지 않고 같은 키에 선행조건을 바꿀 수 없다", async () => {
    const { api } = setup();
    const order = await api.createOrder({ items: [{ ...cokeOnly, quantity: 2 }] }, "order");
    const wrong = { version: order.version, total: { ...order.total, amount: 1 } };
    expect((await problemOf(api.recordPayment(order.id, cash, "wrong", wrong))).status).toBe(412);
    expect((await problemOf(api.recordPayment(order.id, cash, "wrong", order))).code).toBe(
      "IDEMPOTENCY_KEY_REUSED",
    );
    await api.updateOrder(order.id, order.version, { memo: "변경" });
    expect((await problemOf(api.recordPayment(order.id, cash, "old", order))).status).toBe(412);
    await expect(api.getOrder(order.id)).resolves.toMatchObject({
      version: 2,
      payment_status: "unpaid",
    });
  });

  it("서로 다른 키로 동시에 수금해도 한 번만 반영하고 성공 응답 유실 시 원래 응답만 재생한다", async () => {
    const { api } = setup();
    const order = await api.createOrder({ items: [{ ...cokeOnly, quantity: 2 }] }, "order");
    const pay = (key: string) => api.recordPayment(order.id, cash, key, order);
    const results = await Promise.allSettled([pay("a"), pay("b")]);
    expect(results.filter((r) => r.status === "fulfilled")).toHaveLength(1);
    const index = results.findIndex((r) => r.status === "fulfilled");
    const key = index === 0 ? "a" : "b";
    expect(await pay(key)).toMatchObject({ version: 2, payment_status: "paid" });
    const latest = await api.getOrder(order.id);
    expect((await problemOf(api.recordPayment(order.id, cash, key, latest))).code).toBe(
      "IDEMPOTENCY_KEY_REUSED",
    );
    expect((await problemOf(api.recordPayment(order.id, cash, "new", latest))).status).toBe(409);
    expect(
      (
        await problemOf(
          api.updateOrder(order.id, latest.version, {
            items: [cokeOnly],
            expected_total: order.total.amount / 2,
          }),
        )
      ).code,
    ).toBe("PAID_TOTAL_CHANGED");
    expect(await api.getOrder(order.id)).toEqual(latest);
  });

  it("버전·금액 없이 직접 보낸 요청은 보류한다", async () => {
    const { api, server } = setup();
    const order = await api.createOrder({ items: [cokeOnly] }, "order");
    const path = `/v1/stores/${MOCK_STORE_ID}/orders/${order.id}/payment`;
    const result = await server.fetch(path, {
      method: "POST",
      headers: { "Idempotency-Key": "no-proof" },
      body: JSON.stringify(cash),
    });
    expect(result.status).toBe(412);
    expect((await api.getOrder(order.id)).payment_status).toBe("unpaid");
  });
});

it.each(["메뉴", "분류"])(
  "주문만 비운 뒤에도 %s 생성 재시도는 원래 항목을 재생한다",
  async (kind) => {
    const { server, api } = setup();
    const create = (name: string) =>
      kind === "메뉴"
        ? api.createMenuItem(
            { name, price: { amount: 9000, currency: "KRW" }, menu_group_id: null },
            "lost",
          )
        : api.createMenuGroup(name, "lost");
    const original = await create("연습 추가");
    server.clearOrders();
    expect(await create("연습 추가")).toEqual(original);
    const rows = kind === "메뉴" ? await api.listMenuItems() : await api.listMenuGroups();
    expect(rows.filter((row) => row.name === "연습 추가")).toHaveLength(1);
    expect((await problemOf(create("다른 입력"))).code).toBe("IDEMPOTENCY_KEY_REUSED");
  },
);

it.each(["받음", "미수 복귀"])(
  "수금 이력이 있는 %s 주문은 같은 금액의 품목 교체도 보류한다",
  async (stage) => {
    const { api, server } = setup();
    const original = [{ menu_item_id: menu("불고기스파게티 추가").id, quantity: 1 }];
    const items = [{ menu_item_id: menu("미트볼스파게티 추가").id, quantity: 1 }];
    const order = await api.createOrder({ items: original }, "new");
    expect((await api.quoteOrderEdit(order.id, 1, items)).total.amount).toBe(7500);
    await api.recordPayment(
      order.id,
      { payment_status: "paid", payment_method: "cash" },
      "cash",
      order,
    );
    if (stage === "미수 복귀") {
      await api.recordPayment(
        order.id,
        { payment_status: "unpaid", payment_method: null },
        "undo",
        await api.getOrder(order.id),
      );
    }
    const before = await api.getOrder(order.id);
    const patch = { items, expected_total: 7500, memo: "보류해야 함" };
    expect(
      (
        await problemOf(
          api.updateOrder(order.id, before.version, { ...patch, expected_total: 7000 }),
        )
      ).code,
    ).toBe("QUOTE_CHANGED");
    const unchanged = [{ ...original[0]!, order_item_id: before.items[0]!.id }];
    expect(
      (await problemOf(api.updateOrder(order.id, before.version, { ...patch, items: unchanged })))
        .code,
    ).toBe("PAID_ITEMS_LOCKED");
    expect((await problemOf(api.updateOrder(order.id, before.version, patch))).code).toBe(
      "PAID_ITEMS_LOCKED",
    );
    expect((await problemOf(api.quoteOrderEdit(order.id, before.version, items))).code).toBe(
      "PAID_ITEMS_LOCKED",
    );
    expect(() => server.cancellation.cancel(order.id, before.version, "중복", true)).toThrow();
    expect(await api.getOrder(order.id)).toEqual(before);
    await api.updateOrder(order.id, before.version, { memo: "메모만" });
    expect(await api.getOrder(order.id)).toMatchObject({
      memo: "메모만",
      items: before.items,
      total: before.total,
    });
  },
);

it("분류와 메뉴가 같은 키를 써도 각각 한 번만 등록하고 최초 결과를 재생한다", async () => {
  const { api } = setup();
  const key = "shared-key";
  const item = { name: "연습 메뉴", price: { amount: 3200, currency: "KRW" as const } };
  const [group, replay, menu, menuReplay] = await Promise.all([
    api.createMenuGroup("연습 분류", key),
    api.createMenuGroup("연습 분류", key),
    api.createMenuItem(item, key),
    api.createMenuItem(item, key),
  ]);
  expect(replay).toEqual(group);
  expect(menuReplay).toEqual(menu);
  expect(menu.id).not.toBe(group.id);
  await api.updateMenuGroup(group.id, group.version, { name: "바꾼 분류" });
  await api.updateMenuItem(menu.id, menu.version, { name: "바꾼 메뉴" });
  expect(await api.createMenuGroup("연습 분류", key)).toEqual(group);
  expect(await api.createMenuItem(item, key)).toEqual(menu);
  expect((await problemOf(api.deleteMenuGroup(group.id, group.version))).code).toBe(
    "VERSION_CONFLICT",
  );
  expect(
    (await problemOf(api.updateMenuItem(menu.id, menu.version, { name: "예전 버전" }))).code,
  ).toBe("VERSION_CONFLICT");
  expect((await problemOf(api.createMenuGroup("다른 분류", key))).code).toBe(
    "IDEMPOTENCY_KEY_REUSED",
  );
  expect((await problemOf(api.createMenuItem({ ...item, name: "다른 메뉴" }, key))).code).toBe(
    "IDEMPOTENCY_KEY_REUSED",
  );
});
