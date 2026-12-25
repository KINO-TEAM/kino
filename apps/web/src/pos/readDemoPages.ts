import type { ApiClient } from "../shared/api/client";
import type { OrderListQuery, OrderPage, OrderSummary } from "../shared/api/types";

// 갱신할 때는 첫 장부터 다시 순회한다. 이전 조회의 커서는 새 장부에 쓸 수 없다.
export async function readDemoPages(
  api: ApiClient,
  query: OrderListQuery,
  depth: number,
  current: () => boolean,
) {
  const rows = new Map<string, OrderSummary>();
  const visited = new Set<string>();
  let day = query.business_date;
  let cursor: string | undefined;
  for (let n = 1; ; n++) {
    const part: OrderPage = await api.listOrders({ ...query, business_date: day, cursor });
    if (!current()) throw new Error("조회가 바뀌었어요.");
    day ??= part.business_date;
    if (!day || part.business_date !== day) throw new Error("영업일이 바뀌었어요.");
    for (const row of part.items) {
      if (row.business_date !== day) throw new Error("영업일이 다른 주문이 있어요.");
      if (!rows.has(row.id)) rows.set(row.id, row);
    }
    const next = part.next_cursor;
    if (next !== null && (!next || visited.has(next) || !part.items.length))
      throw new Error("다음 주문을 확인할 수 없어요.");
    if (!next) {
      const expected = query.fulfillment_type
        ? (part.summary.by_fulfillment.find((x) => x.fulfillment_type === query.fulfillment_type)
            ?.order_count ?? 0)
        : query.payment_status === "unpaid"
          ? part.summary.unpaid.order_count
          : part.summary.order_count;
      if (rows.size !== expected) throw new Error("장부 건수가 달라졌어요. 다시 조회해 주세요.");
    }
    if (!next || n >= depth) return { page: { ...part, items: [...rows.values()] }, depth: n };
    visited.add(next);
    cursor = next;
  }
}
