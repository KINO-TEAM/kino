import { expect, it } from "vitest";
import { initial, reduce } from "./shift";
import { usage, alertFor, localDate, toStamp } from "./kitchen";
function setup() {
  return reduce(initial(), { type: "sell", id: "a", sku: "combo", quantity: 2 });
}
it("부분 취소분을 빼고 한 번만 소비한다", () => {
  const shift = setup();
  expect(usage(shift.orders).held).toEqual([830, 160, 2]);
  const revised = reduce(shift, { type: "adjust", id: "a", line: 0, version: 1, delta: -1 });
  expect(usage(revised.orders).held).toEqual([415, 80, 1]);
  const start = { type: "advance" as const, id: "a", version: 2, from: "대기" as const };
  const cooking = reduce(revised, start);
  expect(usage(cooking.orders)).toEqual({ held: [415, 80, 1], used: [0, 0, 0], unknown: 0 });
  expect(reduce(cooking, start)).toBe(cooking);
  expect(reduce(cooking, { ...start, version: 3 })).toBe(cooking);
  expect(reduce(cooking, { type: "adjust", id: "a", line: 0, version: 3, delta: 1 })).toBe(cooking);
  const ready = reduce(cooking, { ...start, version: 3, from: "조리 중" });
  expect(ready.orders[0]?.stage).toBe("완료");
  expect(usage(ready.orders)).toEqual({ held: [0, 0, 0], used: [415, 80, 1], unknown: 0 });
});
it("예시 레시피에 없는 메뉴에는 양을 배정하지 않는다", () => {
  const source = setup().orders[0]!;
  const line = { ...source.lines[0]!, sku: "other" };
  expect(usage([{ ...source, lines: [line] }])).toEqual({
    held: [0, 0, 0],
    used: [0, 0, 0],
    unknown: 1,
  });
});
it("서울 시각과 알림 구간을 확인하고 예약 변경과 해제로 이전 알림을 폐기한다", () => {
  const shift = setup();
  const now = Date.parse("2026-12-25T12:00:00+09:00");
  expect(localDate(now)).toBe("2026-12-25T12:00");
  expect(toStamp(localDate(now))).toBe(now);
  expect(Number.isNaN(toStamp("2026-02-31T12:00"))).toBe(true);
  const reservation = {
    type: "reserve" as const,
    id: "a",
    version: 1,
    at: now + 1800000,
    lead: 30,
    now,
  };
  expect(reduce(shift, { ...reservation, lead: -1 })).toBe(shift);
  expect(reduce(shift, { ...reservation, at: now - 1 })).toBe(shift);
  const set = reduce(shift, reservation);
  expect(alertFor(set.orders[0]!, now - 1)).toBe("");
  expect(alertFor(set.orders[0]!, now)).toBe("예약 임박");
  expect(alertFor(set.orders[0]!, now + 1800000)).toBe("예약 시각 도착");
  const change = reduce(set, { ...reservation, version: 2, lead: 5 });
  expect(alertFor(change.orders[0]!, now)).toBe("");
  expect(alertFor(change.orders[0]!, now + 1500000)).toBe("예약 임박");
  const cleared = reduce(change, { ...reservation, version: 3, at: null });
  expect(alertFor(cleared.orders[0]!, now + 1800000)).toBe("");
});

it("조리 중 예약 알림을 종료하고 수금 여부와 관계없이 완료한다", () => {
  const now = Date.parse("2026-12-25T12:00:00+09:00");
  const set = reduce(setup(), {
    type: "reserve",
    id: "a",
    version: 1,
    at: now + 60000,
    lead: 30,
    now,
  });
  const paid = reduce(set, { type: "collect", method: "현금", version: 2, id: "a" });
  const cooking = reduce(paid, { type: "advance", id: "a", version: 3, from: "대기" });
  expect(alertFor(cooking.orders[0]!, now + 60000)).toBe("");
  const done = reduce(cooking, { type: "advance", id: "a", version: 4, from: "조리 중" });
  expect(done.orders[0]).toMatchObject({ stage: "완료", payment: "현금", id: "a" });
  expect(reduce(done, { type: "advance", id: "a", version: 5, from: "대기" })).toBe(done);
});
