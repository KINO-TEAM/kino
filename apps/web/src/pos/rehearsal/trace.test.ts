import { expect, it, vi } from "vitest";
import { TraceDrill, alerts } from "./fixtures/trace";
import { Oven } from "./oven";

const identity = {
  store: "A",
  device: "one",
  session: "s1",
  workflow: "w1",
  request: "q1",
  proposal: "p1",
} as const;
const event = (seq: number, kind: string, minutes: number | null = null) => ({
  seq,
  kind,
  minutes,
});
it("L1 separates observation, inference, rejection, choice and correction", async () => {
  const trace = new TraceDrill(identity, 8);
  for (const item of [
    event(1, "summary"),
    event(2, "recommend", 15),
    event(3, "reject"),
    event(4, "choose", 20),
    event(5, "correct", 18),
  ]) {
    expect(trace.offer(identity, item)).toBe(true);
    expect(trace.offer(identity, item)).toBe(false);
  }
  const seen: string[] = [];
  await trace.flush(async (row) => {
    seen.push(row.evidence + ":" + row.kind);
  });
  expect(seen).toEqual([
    "observed:summary",
    "inferred:recommend",
    "confirmed:reject",
    "confirmed:choose",
    "confirmed:correct",
  ]);
  expect(trace.result()).toEqual({ suggested: 15, reply: "reject", chosen: 20, corrected: 18 });
});
it.each(Object.keys(identity))("rejects cross-scope %s and raw fields", (key) => {
  const trace = new TraceDrill(identity, 3);
  expect(trace.offer(identity, event(1, "recommend", 10))).toBe(true);
  expect(trace.offer({ ...identity, [key]: "other" }, event(2, "accept"))).toBe(false);
  for (const data of [
    event(2, "click"),
    { ...event(2, "accept"), text: "raw" },
    event(2, "choose", -5),
    event(2, "choose", Infinity),
  ]) {
    expect(trace.offer(identity, data)).toBe(false);
  }
  expect(trace.offer(identity, event(2, "silent"))).toBe(true);
  expect(trace.result().reply).toBe("silent");
  expect(trace.offer(identity, event(3, "accept"))).toBe(false);
});
it("drops summaries before outcomes and isolates retry exhaustion", async () => {
  const trace = new TraceDrill(identity, 2);
  trace.offer(identity, event(1, "summary"));
  trace.offer(identity, event(2, "recommend", 15));
  trace.offer(identity, event(3, "accept"));
  expect(trace.dropped).toBe(1);
  expect(trace.offer(identity, event(4, "choose", 20))).toBe(false);
  const fail = vi.fn(async () => {
    throw Error("untrusted");
  });
  await trace.flush(fail);
  expect(fail).toHaveBeenCalledTimes(6);
  expect(trace.failed).toBe(2);
  expect(trace.result().chosen).toBeNull();
});
it("L2 never blocks staff or substitutes a timer for a measurement", async () => {
  const trace = new TraceDrill(identity, 2);
  const oven = new Oven("A", "42", 2, "internal", () => 0);
  oven.insert();
  oven.advance(360);
  expect(oven.actual).toBeNull();
  expect(trace.offer(identity, event(1, "timer", 6))).toBe(false);
  trace.offer(identity, event(1, "summary"));
  let release!: () => void;
  const waiting = new Promise<void>((resolve) => {
    release = resolve;
  });
  const sink = vi.fn(() => waiting);
  const draining = trace.flush(sink);
  await trace.flush(sink);
  expect(sink).toHaveBeenCalledTimes(1);
  oven.advance(60);
  oven.staff();
  expect(oven.actual).toBe(420);
  trace.disable();
  expect(trace.offer(identity, event(2, "summary"))).toBe(false);
  release();
  await draining;
  expect(trace.failed).toBe(0);
  expect(alerts(true, ["unaccepted", "suggest", "unaccepted"])).toEqual(["unaccepted"]);
});

it("keeps workflow counts only and does not retain arbitrary identity fields", async () => {
  expect(() => new TraceDrill({ ...identity, ...{ memo: "raw" } }, 2)).toThrow();
  const drill = new TraceDrill(identity, 2);
  expect(
    drill.summary(identity, 1, [
      { event: "order.selected", seconds_ago: 10 },
      { event: "task.interrupted", seconds_ago: 1 },
    ]),
  ).toBe(true);
  expect(drill.summary(identity, 2, [{ event: "search", seconds_ago: 0 }])).toBe(false);
  const sink = vi.fn(async () => {});
  await drill.flush(sink);
  expect(sink).toHaveBeenCalledWith({
    seq: 1,
    kind: "summary",
    minutes: null,
    evidence: "observed",
    count: 2,
    spanSeconds: 9,
  });
});

it("finishes the kitchen step before a stalled sink, times out and recovers", async () => {
  vi.useFakeTimers();
  try {
    const trace = new TraceDrill(identity, 1);
    const oven = new Oven("A", identity.workflow, 2, "internal", () => 0);
    oven.insert();
    oven.advance(400);
    const sink = vi.fn(() => new Promise<void>(() => {}));
    const result = trace.staff(oven, 1, sink);
    expect(result).toBe(400);
    expect(trace.offer(identity, event(2, "summary"))).toBe(false);
    await vi.advanceTimersByTimeAsync(4000);
    expect(trace.failed).toBe(1);
    expect(trace.offer(identity, event(2, "summary"))).toBe(true);
    const recovered = vi.fn(async () => {});
    await trace.flush(recovered);
    expect(recovered).toHaveBeenCalledTimes(1);
  } finally {
    vi.useRealTimers();
  }
});

it("bounds summary replacement and failure overflow and clears resulting state", async () => {
  const trace = new TraceDrill(identity, 1);
  const reject = async () => {
    throw Error();
  };
  trace.offer(identity, event(1, "summary"));
  trace.offer(identity, event(2, "summary"));
  await trace.flush(reject);
  trace.offer(identity, event(3, "recommend", 15));
  await trace.flush(reject);
  expect(trace.failed).toBe(1);
  expect(trace.dropped).toBe(2);
  trace.disable();
  expect(trace.result().suggested).toBeNull();
  expect(trace.failed).toBe(0);
});
