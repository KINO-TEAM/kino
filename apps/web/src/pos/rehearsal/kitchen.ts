import type { Ticket } from "./shift";

// 합성 시연 전용. 주문 스냅샷에서 매번 계산하므로 완료·재렌더가 재차 소비하지 않는다.
type Quantities = [number, number, number];
export const ingredients = ["도우 (g)", "소스 (ml)", "포장 상자 (개)"];
const recipes = new Map<string, Quantities>([
  ["combo", [415, 80, 1]],
  ["beef", [240, 50, 1]],
  ["pasta", [0, 120, 1]],
]);
export function usage(orders: Ticket[]) {
  const held: Quantities = [0, 0, 0],
    used: Quantities = [0, 0, 0];
  let unknown = 0;
  for (const o of orders) {
    const quantities = o.stage === "대기" ? held : used;
    for (const line of o.lines) {
      if (!line.quantity) continue;
      const recipe = recipes.get(line.sku ?? "");
      if (!recipe || line.options.length) {
        unknown++;
        continue;
      }
      recipe.forEach((value, i) => {
        quantities[i] = (quantities[i] ?? 0) + value * line.quantity;
      });
    }
  }
  return { held, used, unknown };
}

export const localDate = (stamp: number) =>
  new Date(stamp + 9 * 3600000).toISOString().slice(0, 16);
export function toStamp(text: string) {
  const stamp = Date.parse(text + ":00+09:00");
  return Number.isFinite(stamp) && localDate(stamp) === text ? stamp : NaN;
}
export function alertFor(order: Ticket, now: number) {
  const booking = order.booking;
  if (!booking || order.stage !== "대기" || now < booking.at - booking.lead * 60000) return "";
  return now >= booking.at ? "예약 시각 도착" : "예약 임박";
}
export function validBooking(at: number, lead: number, now: number) {
  return (
    Number.isSafeInteger(at) &&
    at > now &&
    at <= 253402268340000 &&
    Number.isInteger(lead) &&
    lead >= 0 &&
    lead <= 1440
  );
}
