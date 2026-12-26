import { describe, it, expect } from "vitest";
import { Oven, type Route } from "./oven";

const start = (route: Route = "platform", count = 2) =>
  new Oven("store-A", "00000000-0000-4000-8000-000000000042", count, route, () => 0);
describe("K1", () => {
  it("counts each pie once and extends an unexpired generation once", () => {
    const o = start();
    expect(o.load()).toEqual([2, 0, 0, 0]);
    expect(o.insert()).toBe(360);
    const old = o.ticket();
    o.advance(300);
    expect(o.insert()).toBe(360);
    expect(o.load()).toEqual([0, 0, 2, 0]);
    expect(o.extend("a", old, 120)).toBe(480);
    expect(o.extend("a", old, 120)).toBe(480);
    expect(o.extend("a", old, 60)).toBeNull();
    expect(o.extend("b", old, 120)).toBeNull();
    o.advance(60);
    o.elapsed(old);
    expect(o.attempts).toHaveLength(0);
    o.advance(60);
    o.staff();
    o.staff();
    o.advance(60);
    expect(o.actual).toBe(420);
    expect(o.attempts).toHaveLength(1);
    expect(o.load()).toEqual([0, 0, 0, 0]);
  });
  it("staff can complete a non-pizza order without a timer", () => {
    const o = start("internal", 0);
    expect(o.insert()).toBeNull();
    o.advance(360);
    expect(o.actual).toBeNull();
    o.staff();
    expect(o.status).toBe("internal");
    expect(o.attempts).toHaveLength(0);
  });
});
it("K2 distinguishes elapsed, processing, confirmation and late staff time", () => {
  const o = start();
  o.insert();
  o.advance(30);
  expect(o.load()).toEqual([0, 2, 0, 0]);
  o.advance(340);
  expect([o.elapsedAt, o.processedAt, o.actual]).toEqual([360, 370, null]);
  expect(o.load()).toEqual([0, 0, 0, 2]);
  o.advance(50);
  o.staff();
  o.staff();
  expect(o.actual).toBe(420);
  expect(o.attempts).toHaveLength(1);
});
describe("K3", () => {
  it("quarantines after the fourth confirmed transient failure", () => {
    const o = start();
    o.outcome = "temporary";
    o.insert();
    o.advance(360);
    for (let i = 0; i < 5; i++) o.advance(30);
    expect(o.attempts).toHaveLength(4);
    expect(new Set(o.attempts).size).toBe(1);
    expect(o.status).toBe("manual");
  });
  it.each(["confirmed", "unavailable"] as const)(
    "does not resend on lost response: %s",
    (answer) => {
      const o = start("agency");
      o.outcome = "lost";
      o.insert();
      o.advance(360);
      o.advance(600);
      o.staff();
      o.reconcile(answer);
      expect(o.attempts).toHaveLength(1);
      expect(o.attempts[0]).toContain("agency");
      expect(o.status).toBe(answer === "confirmed" ? "sent" : "manual");
    },
  );
  it.each(["cancel", "revise"] as const)("invalidates pending timers on %s", (change) => {
    const o = start();
    o.insert();
    const old = o.ticket();
    o[change]();
    o.advance(360);
    o.elapsed(old);
    expect(o.attempts).toHaveLength(0);
    expect(o.extend("late", old, 10)).toBeNull();
  });
  it("does not route to an unsupported provider", () => {
    const o = start("unsupported");
    o.insert();
    o.staff();
    expect(o.status).toBe("manual");
    expect(o.attempts).toEqual([]);
  });
});

it("rejects timers for another store, late extensions and a cancelled retry", () => {
  const o = start();
  o.insert();
  const ticket = o.ticket();
  o.elapsed({ ...ticket, store: "B" });
  expect(o.attempts).toEqual([]);
  o.outcome = "temporary";
  o.advance(360);
  expect(o.extend("late", ticket, 60)).toBeNull();
  o.cancel();
  o.advance(30);
  expect(o.attempts).toHaveLength(1);
});
it("reconciles confirmed non-delivery with one remaining retry chain", () => {
  const o = start("app_pickup");
  o.insert();
  o.outcome = "lost";
  o.staff();
  expect(o.attempts[0]).toContain("app_pickup");
  o.reconcile("not_delivered");
  o.outcome = "ok";
  o.advance(1);
  expect(o.attempts).toHaveLength(2);
  expect(o.status).toBe("sent");
  expect(o.attempts[1]).toBe(o.attempts[0]);
});

it("투입 전 직원 완료는 제조 수량과 통지 상태를 보존하고 투입 후에만 한 번 처리한다", () => {
  const o = start();
  o.advance(60);
  const before = o.ticket();
  o.staff();
  expect(o.actual).toBeNull();
  expect(o.status).toBe("idle");
  expect(o.ticket()).toEqual(before);
  expect(o.attempts).toHaveLength(0);
  expect(o.load()).toEqual([2, 0, 0, 0]);
  expect(o.insert()).toBe(420);
  o.staff();
  o.advance(360);
  o.staff();
  expect(o.actual).toBe(60);
  expect(o.attempts).toHaveLength(1);
});
