import hours from "../../../../../fixtures/mvp/store-hours.json";
import { amount, type Ticket } from "./shift";

export const channels = ["배민", "쿠팡이츠", "요기요", "땡겨요"] as const;
export type Channel = (typeof channels)[number];
export type AppOrder = {
  storeId: string;
  channel: Channel;
  external: string;
  delivery: "대기" | "실패" | "전송됨";
};

// Each fixture represents a confirmed, prepaid order. No notification or receipt inference.
export function incoming(
  channel: Channel,
  storeId = hours.shift.storeId,
): { type: "copy"; order: Ticket } {
  const external = "042";
  return {
    type: "copy",
    order: {
      id: "00000000-0000-4000-8000-00000000007" + channels.indexOf(channel),
      label: channel + " " + external,
      version: 1,
      stage: "대기",
      payment: "선결제",
      app: { storeId, channel, external, delivery: "대기" },
      lines: [
        {
          sku: "combo",
          name: "콤비네이션 L",
          price: 23900,
          quantity: 1,
          cancelled: 0,
          options: [],
        },
      ],
    },
  };
}
export function summary(orders: Ticket[]) {
  const result = { count: orders.length, total: 0, collected: 0, unpaid: 0, prepaid: 0 };
  for (const ticket of orders) {
    const value = amount(ticket);
    result.total += value;
    if (ticket.payment === "선결제") result.prepaid += value;
    else if (ticket.payment) result.collected += value;
    else result.unpaid += value;
  }
  return result;
}
