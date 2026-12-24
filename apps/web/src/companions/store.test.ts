import { expect, it } from "vitest";
import { update as transition } from "./store";

function memory() {
  let raw: string | null = null;
  return (
    expected?: Parameters<typeof transition>[1],
    command?: Parameters<typeof transition>[2],
  ) => {
    const next = transition(raw, expected, command);
    raw = JSON.stringify(next);
    return next;
  };
}
it("중복·오래된 화면과 리셋 이전 쓰기를 막고 새로 열어 복원한다", () => {
  const update = memory();
  const first = update();
  const next = update(first, { type: "start", id: "courier" });
  expect(update()).toEqual(next);
  expect(() => update(first, { type: "start", id: "courier" })).toThrow();
  const reset = update(next, "reset");
  expect(reset.rev).toBe(first.rev);
  expect(() => update(first, { type: "cancel", reason: "품절", id: "courier" })).toThrow();
});
it("손상 시 덮어쓰지 않고 명시적으로 복구한다", () => {
  expect(() => transition("{")).toThrow();
  expect(transition("{", null, "reset").orders).toHaveLength(7);
});
it("점주 확인 직전에 주방이 시작하면 이전 화면과 최신 화면 모두 취소를 거부한다", () => {
  const update = memory();
  const before = update();
  const started = update(before, { type: "start", id: "courier" });
  const cancel = { type: "cancel", id: "courier", reason: "품절" } as const;
  expect(() => update(before, cancel)).toThrow();
  expect(() => update(started, cancel)).toThrow();
  expect(update()).toEqual(started);
});
