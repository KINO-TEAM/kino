import { expect, it } from "vitest";
import { apply, decode, seed } from "./model";

const now = Date.parse("2026-12-21T18:30:00+09:00");
const state = seed(now, "00112233-4455-4677-8899-aabbccddeeff");
const id = "courier";

it("합성 주문 이력 끝에서 이어가고 중복·역순·다시 열기를 거부한다", () => {
  expect(state.orders).toHaveLength(7);
  expect(() => apply(state, { type: "finish", id }, now)).toThrow();
  const started = apply(state, { type: "start", id }, now);
  expect(() => apply(started, { type: "start", id }, now)).toThrow();
  expect(() => apply(started, { type: "cancel", reason: "품절", id }, now)).toThrow();
  const ready = apply(started, { type: "finish", id }, now);
  expect(ready.orders.find((row) => row.id === id)?.status).toBe("ready");
  expect(ready.rev).toBe(2);
  expect(decode(JSON.stringify(ready))).toEqual(ready);
  expect(() => apply(ready, { type: "reopen", id }, now)).toThrow();
  expect(() => apply(ready, { type: "finish", id }, now)).toThrow();
  const cancelled = apply(state, { type: "cancel", reason: "품절", id }, now);
  expect(cancelled.orders.find((row) => row.id === id)?.status).toBe("cancelled");
  expect(() => apply(cancelled, { type: "start", id }, now)).toThrow();
  expect(() => apply(cancelled, { type: "reopen", id }, now)).toThrow();
});

it("알림 시각과 읽음·변경·취소를 같은 예약에서 관리하고 주문은 유지한다", () => {
  const read = { type: "read", id } as const;
  expect(() => apply(state, read, now)).toThrow();
  const opened = apply(state, read, now + 60000);
  expect(() => apply(opened, read, now + 60000)).toThrow();
  const at = now + 100000;
  const changed = apply(opened, { type: "reschedule", id, at }, now + 60000);
  expect(changed.bookings.find((row) => row.id === id)).toMatchObject({ read: false, at });
  expect(() => apply(changed, read, at - 1)).toThrow();
  expect(() => apply(changed, { type: "reschedule", id, at: now }, at)).toThrow();
  const cancelled = apply(changed, { type: "cancelBooking", id }, at);
  expect(cancelled.orders).toEqual(state.orders);
  expect(() => apply(cancelled, read, at)).toThrow();
  expect(() => apply(cancelled, { type: "reschedule", id, at: at + 1 }, at)).toThrow();
});

it("저장 데이터에서 추가 필드·중복·조작·미등록 주문을 차단한다", () => {
  for (const change of [
    { note: "원문" },
    { epoch: "임의" },
    { rev: -1 },
    { orders: [] },
    { bookings: [state.bookings[1], state.bookings[1]] },
    ...[{ status: "queued" }, { id: "unknown" }, { at: null }, { memo: "원문" }].map((fields) => ({
      orders: [{ ...state.orders[0], ...fields }, ...state.orders.slice(1)],
    })),
  ])
    expect(() => decode(JSON.stringify({ ...state, ...change }))).toThrow();
  expect(() => apply(state, { type: "start", id: "unknown" }, now)).toThrow();
});

it("대기 주문은 정해진 사유가 있어야 취소하며 임의 원문은 복원하지 않는다", () => {
  expect(() => apply(state, { type: "cancel", id }, now)).toThrow();
  const cancelled = apply(state, { type: "cancel", id, reason: "품절" }, now);
  const row = decode(JSON.stringify(cancelled)).orders.find((o) => o.id === id)!;
  expect(row.reason).toBe("품절");
  expect(() => decode(JSON.stringify(cancelled).replace("품절", "임의 입력"))).toThrow();
});
