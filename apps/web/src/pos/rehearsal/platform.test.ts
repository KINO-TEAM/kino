import profiles from "../../../../../fixtures/mvp/store-hours.json";
import { expect, it } from "vitest";
import { initial, reduce } from "./shift";
import { channels, summary, incoming } from "./platform";
it("같은 외부 번호의 네 앱 주문을 따로 저장하고 같은 채널 재수신은 무시한다", () => {
  let s = initial();
  for (const channel of channels) {
    const event = incoming(channel);
    const next = reduce(s, event);
    expect(next.orders.length).toBe(s.orders.length + 1);
    expect(reduce(next, event)).toBe(next);
    const ticket = next.orders[0]!;
    expect(ticket.payment).toBe("선결제");
    expect(reduce(next, { type: "collect", id: ticket.id, version: 1, method: "카드" })).toBe(next);
    expect(reduce(next, { type: "notify", id: ticket.id, version: 1, fail: false })).toBe(next);
    s = next;
  }
  expect(new Set(s.orders.map((t) => t.id)).size).toBe(4);
  expect(summary(s.orders)).toMatchObject({
    count: 4,
    prepaid: 95600,
    collected: 0,
    unpaid: 0,
    total: 95600,
  });
});
it("완료 후 모의 전송 실패와 재시도는 조리·주문·합계를 건드리지 않는다", () => {
  const event = incoming("배민");
  const received = reduce(initial(), event);
  const id = received.orders[0]!.id;
  const started = reduce(received, { type: "advance", id, from: "대기", version: 1 });
  const ready = reduce(started, { type: "advance", id, from: "조리 중", version: 2 });
  const attempt = { type: "notify" as const, id, version: 3, fail: true };
  const failed = reduce(ready, attempt);
  expect(failed.orders[0]).toMatchObject({ stage: "완료", app: { delivery: "실패" } });
  expect(reduce(failed, attempt)).toBe(failed);
  const retried = reduce(failed, { ...attempt, version: 4, fail: false });
  expect(retried.orders[0]).toMatchObject({ stage: "완료", app: { delivery: "전송됨" } });
  expect(reduce(retried, { ...attempt, version: 5 })).toBe(retried);
  expect(reduce(retried, event)).toBe(retried);
  expect(summary(retried.orders)).toEqual(summary(received.orders));
});
it("혼합 장부는 직접 미수·수금·앱 선결제를 한 번씩 합산한다", () => {
  let s = reduce(initial(), incoming("땡겨요"));
  s = reduce(s, { type: "sell", id: "one", sku: "combo", quantity: 1 });
  s = reduce(s, { type: "sell", id: "two", sku: "pasta", quantity: 1 });
  s = reduce(s, { type: "collect", id: "two", version: 1, method: "현금" });
  expect(summary(s.orders)).toEqual({
    count: 3,
    total: 54300,
    collected: 6500,
    unpaid: 23900,
    prepaid: 23900,
  });
});

it("다른 매장은 거부하고 내부 UUID가 바뀌어도 외부 키가 같으면 재접수하지 않는다", () => {
  const start = initial();
  const event = incoming("배민");
  const app = event.order.app!;
  expect(
    reduce(start, { ...event, order: { ...event.order, app: { ...app, storeId: "B" } } }),
  ).toBe(start);
  const saved = reduce(start, event);
  expect(reduce(saved, { ...event, order: { ...event.order, id: "another" } })).toBe(saved);
});

it("매장별로 같은 앱 번호를 받되 다른 매장의 사본은 차단한다", () => {
  const event = incoming("배민", profiles.mock.storeId);
  const other = initial([], profiles.shift.storeId);
  expect(event.order.app?.storeId).toBe(profiles.mock.storeId);
  expect(reduce(other, event)).toBe(other);
  expect(reduce(initial([], profiles.mock.storeId), event).orders).toHaveLength(1);
});
