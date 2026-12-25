import { describe, it, expect } from "vitest";
import { initial, reduce, amount, copyOrder } from "./shift";
import type { Order } from "../../shared/api/types";

function first() {
  return reduce(initial(), { type: "sell", sku: "combo", id: "a", quantity: 2 });
}
describe("ADR-027 시연 가정 · 운영 취소 집계와 무관한 임시 장부", () => {
  it("관리자만 가격과 품절을 변경하며 기존 주문은 원래 가격을 유지한다", () => {
    const start = first();
    const change = { type: "menu" as const, sku: "combo", price: 24900, soldOut: false };
    expect(reduce(start, change)).toBe(start);
    const updated = reduce(reduce(start, { type: "role", manager: true }), change);
    expect(amount(updated.orders[0]!)).toBe(47800);
    expect(
      amount(reduce(updated, { type: "sell", sku: "combo", id: "b", quantity: 1 }).orders[0]!),
    ).toBe(24900);
    const sold = reduce(updated, { ...change, soldOut: true });
    expect(reduce(sold, { type: "sell", sku: "combo", id: "b", quantity: 1 })).toBe(sold);
    expect(reduce(updated, { ...change, price: -1 })).toBe(updated);
  });
  it("같은 UUID를 유지하고 중복 접수와 오래된 수정, 전량 초과 취소 및 이중 수금을 거절한다", () => {
    const start = first();
    const cancel = { type: "adjust" as const, id: "a", version: 1, line: 0, delta: -1 as const };
    expect(reduce(start, { type: "sell", sku: "combo", id: "a", quantity: 2 })).toBe(start);
    const changed = reduce(start, cancel);
    expect(changed.orders[0]).toMatchObject({
      id: "a",
      version: 2,
      lines: [{ quantity: 1, cancelled: 1 }],
    });
    expect(reduce(changed, cancel)).toBe(changed);
    expect(reduce(changed, { ...cancel, version: 2 })).toBe(changed);
    expect(reduce(changed, { ...cancel, version: 2, delta: 1 }).orders[0]?.lines[0]?.quantity).toBe(
      2,
    );
    const paid = reduce(changed, { type: "collect", id: "a", version: 2, method: "현금" });
    expect(paid.orders[0]?.payment).toBe("현금");
    expect(reduce(paid, { type: "collect", id: "a", version: 3, method: "카드" })).toBe(paid);
    expect(reduce(paid, { ...cancel, version: 3, delta: 1 })).toBe(paid);
  });
  it("직접 포장 상세만 복사하고 원본 금액·연락처를 보호한다", () => {
    const order = {
      id: "ab",
      order_no: 17,
      business_date: "2026-12-25",
      status: "accepted",
      channel: "pos",
      fulfillment_type: "takeout",
      payment_status: "unpaid",
      version: 3,
      contact: { name: "연락처" },
      adjustments: [],
      total: { amount: 12000 },
      items: [
        {
          menu_item_id: "x",
          name: "불고기",
          unit_price: { amount: 12000 },
          quantity: 1,
          selected_options: [{ name: "팬", quantity: 1 }],
        },
      ],
    } as unknown as Order;
    const copy = copyOrder(order, {
      id: order.id,
      business_date: order.business_date,
      order_no: 17,
    });
    expect(copy?.lines[0]?.options).toEqual(["팬 × 1"]);
    expect(JSON.stringify(copy)).not.toContain("연락처");
    expect(copyOrder(order, { ...order, id: "other" })).toBeNull();
    expect(copyOrder({ ...order, channel: "baemin" }, order)).toBeNull();
    expect(copyOrder({ ...order, total: { amount: 1, currency: "KRW" } }, order)).toBeNull();
  });
});
it("새 단가로 추가하고 이전 두 판은 보존한다", () => {
  const order = reduce(first(), { type: "role", manager: true });
  const edited = reduce(order, { type: "menu", sku: "combo", price: 25900, soldOut: false });
  const result = reduce(edited, { type: "adjust", id: "a", version: 1, line: 0, delta: 1 });
  expect(amount(result.orders[0]!)).toEqual(73700);
  expect(result.orders[0]?.lines.map((l) => [l.price, l.quantity])).toEqual([
    [23900, 2],
    [25900, 1],
  ]);
});
