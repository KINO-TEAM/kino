import { act, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { apply, seed } from "../companions/model";
import { KitchenRecovery, type Snapshot } from "../companions/KitchenRecovery";
const epoch = "00000000-0000-4000-8000-000000000042";
function device() {
  let receive: (rev: number | null) => void = () => {};
  const requests: Array<(value: Snapshot) => void> = [];
  const source = {
    subscribe(fn: typeof receive) {
      receive = fn;
      return () => {
        receive = () => {};
      };
    },
    read: () => new Promise<Snapshot>((resolve) => requests.push(resolve)),
  };
  return {
    source,
    hint: (rev: number | null) => act(() => receive(rev)),
    reply: (value: Snapshot) =>
      act(async () => {
        requests.shift()!(value);
      }),
  };
}
const original = seed(Date.now(), epoch);
const snapshot: Snapshot = { store: "A", state: original, timer: "running" };
it("two devices reconcile cancellation, timer and staff after disconnect", async () => {
  const a = device(),
    b = device();
  const show = (d: ReturnType<typeof device>) => (
    <KitchenRecovery store="A" epoch={epoch} source={d.source} />
  );
  const one = render(show(a)),
    two = render(show(b));
  expect(screen.getAllByText(/미확인/)).toHaveLength(2);
  await a.reply(snapshot);
  await b.reply(snapshot);
  const count = (view: typeof one) => view.container.querySelectorAll(".slot").length;
  const start = count(one);
  expect(start).toBeGreaterThan(1);
  b.hint(null);
  const queued = original.orders.find((o) => o.status === "queued")!;
  const state = apply(original, { type: "cancel", id: queued.id, reason: "품절" }, Date.now());
  const next: Snapshot = { ...snapshot, state, timer: "elapsed" };
  a.hint(1);
  await a.reply(next);
  expect(count(one)).toBe(start - 1);
  expect(count(two)).toBe(0);
  b.hint(1);
  b.hint(1);
  await b.reply(next);
  expect(count(two)).toBe(start - 1);
  expect(screen.getAllByText(/타이머 만료/)).toHaveLength(2);
  const started = state.orders.find((o) => o.status === "started")!;
  const done = apply(state, { type: "finish", id: started.id }, Date.now());
  b.hint(2);
  await b.reply({ ...snapshot, state: done, timer: "staff" });
  expect(within(two.container).getByText(/직원 완료/)).toBeVisible();
  expect(count(two)).toBe(start - 2);
});
it("discards superseded and foreign reads", async () => {
  const d = device();
  render(<KitchenRecovery store="A" epoch={epoch} source={d.source} />);
  d.hint(1);
  await d.reply(snapshot);
  await d.reply({ ...snapshot, store: "B", state: { ...original, rev: 1 } });
  expect(screen.getByText(/미확인/)).toBeVisible();
});

it("never resurrects a cancelled ticket on reconnect", async () => {
  const d = device();
  render(<KitchenRecovery store="A" epoch={epoch} source={d.source} />);
  const queued = original.orders.find((o) => o.status === "queued")!;
  const state = apply(original, { type: "cancel", id: queued.id, reason: "품절" }, Date.now());
  await d.reply({ ...snapshot, state });
  d.hint(null);
  d.hint(2);
  await d.reply({ ...snapshot, state: { ...original, rev: 2 } });
  expect(screen.getByText(/미확인/)).toBeVisible();
});

it("matches by ID across reorder and rejects missing history or a ready reversal", async () => {
  const d = device();
  render(<KitchenRecovery store="A" epoch={epoch} source={d.source} />);
  await d.reply(snapshot);
  d.hint(1);
  await d.reply({
    ...snapshot,
    state: { ...original, rev: 1, orders: [...original.orders].reverse() },
  });
  expect(screen.getByText("타이머 진행 중")).toBeVisible();
  d.hint(2);
  await d.reply({ ...snapshot, state: { ...original, rev: 2, orders: original.orders.slice(1) } });
  expect(screen.getByText(/미확인/)).toBeVisible();
  const started = original.orders.find((o) => o.status === "started")!;
  const finished = apply(original, { type: "finish", id: started.id }, Date.now());
  d.hint(3);
  await d.reply({ ...snapshot, state: { ...finished, rev: 3 }, timer: "staff" });
  expect(screen.getByText("직원 완료")).toBeVisible();
  d.hint(4);
  await d.reply({ ...snapshot, state: { ...original, rev: 4 } });
  expect(screen.getByText(/미확인/)).toBeVisible();
});
