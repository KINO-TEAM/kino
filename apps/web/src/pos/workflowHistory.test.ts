import { it, expect, vi } from "vitest";
import { QuestionGate } from "./questionWire";
import { WorkflowHistory } from "./workflowHistory";

const session = { store: "A", user: "u", device: "pos", session: "s1" };
const id = (n: number) => "00000000-0000-4000-8000-" + String(n).padStart(12, "0");
function setup() {
  let time = 0;
  const gate = new QuestionGate();
  const verify = vi.fn(() => true);
  const history = new WorkflowHistory(session, gate, () => time, 600000, verify);
  return {
    history,
    gate,
    verify,
    tick: (ms: number) => {
      time += ms;
    },
  };
}

it("G1 notification does not suspend, opening and returning invalidate the question once", () => {
  const { history, gate, tick } = setup();
  const a = history.create({ id: id(42), version: 2 });
  const b = history.create({ id: id(43), version: 1 });
  history.activate(a);
  const active = gate.begin();
  history.notice();
  expect(active()).toBe(true);
  expect(history.current()?.order?.id).toBe(id(42));
  tick(10);
  history.activate(b, id(7));
  expect(active()).toBe(false);
  tick(5);
  history.activate(a);
  history.activate(a);
  expect(history.current()).toMatchObject({ suspendedAt: 10, resumedAt: 15, noticeId: id(7) });
  expect(history.recent().map((x) => x.event)).toEqual([
    "order.selected",
    "task.interrupted",
    "task.resumed",
  ]);
  history.activate(b);
  expect(history.current()?.noticeId).toBeNull();
});

it("G2 isolates drafts, drops the oldest globally and expires strictly after 300s", () => {
  const { history, tick } = setup();
  const a = history.create(),
    b = history.create();
  history.activate(a);
  expect(history.current()?.order).toBeNull();
  for (let i = 0; i < 30; i++) {
    tick(1000);
    history.selectLine();
  }
  expect(history.size()).toBe(30);
  expect(history.recent().map((x) => x.seconds_ago)).toEqual([9, 8, 7, 6, 5, 4, 3, 2, 1, 0]);
  history.activate(b);
  expect(history.size()).toBe(30);
  expect(history.recent()).toEqual([{ event: "draft.created", seconds_ago: 0 }]);
  tick(300000);
  expect(history.size()).toBe(3);
  tick(1);
  expect(history.size()).toBe(0);
  expect(history.current()?.workflow).toBe(b);
});

it("ignores stale saves, never copies raw fields and preserves order identity", () => {
  const { history, gate } = setup();
  const task = history.create();
  history.activate(task);
  const pending = history.beginSave();
  const current = gate.begin();
  history.edit();
  expect(current()).toBe(false);
  expect(pending({ id: id(2), version: 1 })).toBe(false);
  expect(history.current()?.order).toBeNull();
  const saved = history.beginSave();
  expect(saved({ id: id(42), version: 1 })).toBe(true);
  expect(saved({ id: id(42), version: 1 })).toBe(false);
  expect(history.current()).toMatchObject({
    workflow: task,
    revision: 1,
    order: { id: id(42), version: 1 },
  });
  expect(history.beginSave()({ id: id(43), version: 2 })).toBe(false);
  expect(history.beginSave()(Object.assign({ id: id(42), version: 2 }, { memo: "raw" }))).toBe(
    false,
  );
  expect(JSON.stringify(history.current())).not.toContain("raw");
});

it("requires revalidation after inactivity and discards session history on lock", () => {
  const { history, verify, gate, tick } = setup();
  const a = history.create();
  history.activate(a);
  const active = gate.begin();
  tick(600001);
  expect(history.current()).toBeNull();
  expect(active()).toBe(false);
  verify.mockReturnValue(false);
  expect(history.activate(a)).toBe(false);
  verify.mockReturnValue(true);
  expect(history.activate(a)).toBe(true);
  history.edit();
  const pending = history.beginSave();
  history.lock();
  expect(history.current()).toBeNull();
  expect(history.size()).toBe(0);
  expect(history.unlock({ ...session, session: "s2" })).toBe(true);
  expect(history.activate(a)).toBe(true);
  expect(history.current()?.revision).toBe(1);
  expect(pending({ id: id(42), version: 1 })).toBe(false);
  history.lock();
  expect(history.unlock({ ...session, store: "B", session: "s3" })).toBe(false);
  expect(history.activate(a)).toBe(false);
});

it("passes only the active draft history to WIRE-02 and retires outstanding requests", async () => {
  const { history, tick } = setup();
  const fixture = await import("../../../../fixtures/mvp/wire.json");
  const query = structuredClone(fixture.default[1]) as unknown as Parameters<
    QuestionGate["capture"]
  >[0];
  const a = history.create(),
    b = history.create();
  history.activate(a);
  history.selectLine();
  history.activate(b);
  if (!query.payload.task) throw Error();
  const actions = { open: () => true, highlight: () => true };
  expect(history.capture(query, null, actions)).toBeUndefined();
  query.payload.task.sheet_id = history.current()!.sheet;
  query.payload.task.draft_revision = 0;
  const question = history.capture(query, null, actions)!;
  expect(question.recent()).toEqual([{ event: "draft.created", seconds_ago: 0 }]);
  tick(600001);
  expect(question.recent()).toEqual([]);
});

it("rejects search text and arbitrary keyboard events without retaining a field", () => {
  const { history } = setup();
  const a = history.create();
  history.activate(a);
  expect(history.activate(a, "raw search")).toBe(false);
  expect(history.recent()).toEqual([{ event: "draft.created", seconds_ago: 0 }]);
  history.logout();
  expect(history.activate(a)).toBe(false);
  expect(history.size()).toBe(0);
});

it("does not resurrect an old interruption on a delayed idle check", () => {
  const { history, tick } = setup();
  const a = history.create();
  history.activate(a);
  tick(900001);
  expect(history.size()).toBe(0);
  history.activate(a);
  expect(history.current()?.suspendedAt).toBe(600000);
  expect(history.recent()).toEqual([{ event: "task.resumed", seconds_ago: 0 }]);
});

it.each(["store", "user", "device"] as const)(
  "discards an unlocked session on %s change",
  (key) => {
    const { history, gate } = setup();
    const a = history.create();
    history.activate(a);
    const active = gate.begin();
    const pending = history.beginSave();
    expect(history.unlock({ ...session, [key]: "other" })).toBe(false);
    expect(history.current()).toBeNull();
    expect(history.size()).toBe(0);
    expect(active()).toBe(false);
    expect(pending({ id: id(42), version: 1 })).toBe(false);
    expect(history.activate(a)).toBe(false);
  },
);
it("attaches a successful save only to its unchanged original sheet", () => {
  const { history } = setup();
  const a = history.create(),
    b = history.create();
  history.activate(a);
  const pending = history.beginSave();
  history.selectLine();
  history.activate(b);
  expect(pending({ id: id(42), version: 1 })).toBe(true);
  expect(history.current()?.order).toBeNull();
  history.activate(a);
  expect(history.current()?.order?.id).toBe(id(42));
});

it("rejects a highlight when verification itself revokes the session", () => {
  const { history, verify } = setup();
  history.activate(history.create());
  const valid = history.beginHighlight();
  verify.mockImplementationOnce(() => {
    history.logout();
    return true;
  });
  expect(valid()).toBe(false);
});
