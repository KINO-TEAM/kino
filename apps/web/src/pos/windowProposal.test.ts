import { expect, it, vi } from "vitest";
import examples from "../../../../fixtures/mvp/wire.json";
import { QuestionGate } from "./questionWire";
import { WorkflowHistory } from "./workflowHistory";

const session = { store: "A", user: "u", device: "pos", session: "s" };
function setup(index = 1) {
  const query = structuredClone(examples[index]) as unknown as Parameters<
    QuestionGate["capture"]
  >[0];
  const verify = vi.fn(() => true);
  const history = new WorkflowHistory(session, new QuestionGate(), () => 0, 60000, verify);
  const owner = history.create(
    index === 1 ? null : { id: examples[0]!.payload.entity!.id!, version: 3 },
    query.window_id,
  );
  history.activate(owner);
  const task = query.payload.task!;
  task.sheet_id = history.current()!.sheet;
  task.draft_revision = 0;
  const latest = examples.find((x) => x.type === "action.request")!.payload.target! as Parameters<
    QuestionGate["capture"]
  >[2];
  const actions = { open: vi.fn(() => true), highlight: vi.fn(() => true) };
  const question = history.capture(query, latest, actions, () => 100)!;
  const proposal = {
    window: query.window_id,
    sheet: task.sheet_id,
    revision: 0,
    request: query.request_id,
    expiresAt: 101,
    quantity: 2,
  };
  return { history, owner, verify, question, proposal, actions, query };
}

it.each([0, 1])(
  "reviews only the captured line once without editing or dispatching %i",
  (index) => {
    const { history, question, proposal, actions, query } = setup(index);
    const before = history.current();
    query.payload.entity = null;
    expect(question.review(session, proposal)).toEqual({
      target: index === 1 ? "line_01" : question.selected()?.selected_item_id,
      quantity: 2,
    });
    expect(question.review(session, proposal)).toBeUndefined();
    expect(actions.open).not.toHaveBeenCalled();
    expect(actions.highlight).not.toHaveBeenCalled();
    expect(history.current()).toEqual(before);
  },
);
it.each(["store", "user", "device", "session"])("rejects another %s", (key) => {
  const { question, proposal } = setup();
  expect(question.review({ ...session, [key]: "other" }, proposal)).toBeUndefined();
});
it.each([
  { window: "other" },
  { sheet: "other" },
  { revision: 1 },
  { request: "old" },
  { expiresAt: 100 },
  { quantity: 0 },
  { quantity: 1.2 },
  { save: true },
])("rejects %o", (patch) => {
  const { question, proposal } = setup();
  expect(question.review(session, { ...proposal, ...patch })).toBeUndefined();
});
it.each(["switch", "edit", "lock", "revoke", "during check", "new question"])(
  "retires on %s",
  (reason) => {
    const { history, owner, verify, question, proposal, query } = setup();
    if (reason === "switch") {
      history.activate(history.create());
      history.activate(owner);
    }
    if (reason === "edit") history.edit();
    if (reason === "lock") {
      history.lock();
      history.unlock({ ...session, session: "next" });
      history.activate(owner);
    }
    if (reason === "revoke") verify.mockReturnValueOnce(false);
    if (reason === "during check")
      verify.mockImplementationOnce(() => {
        history.logout();
        return true;
      });
    if (reason === "new question")
      history.capture(query, null, { open: () => true, highlight: () => true });
    expect(question.review(session, proposal)).toBeUndefined();
    expect(question.review(session, proposal)).toBeUndefined();
  },
);

it("rejects capture from a different editor even with the same sheet", () => {
  const { history, query, actions } = setup();
  query.window_id = "win_99";
  expect(history.capture(query, null, actions)).toBeUndefined();
});

it("accepts legacy replies without a user but requires one for review", () => {
  const { question, proposal } = setup(0);
  const source = { store: session.store, device: session.device, session: session.session };
  const delta = examples.find((frame) => frame.type === "agent.delta") as unknown as Parameters<
    typeof question.delta
  >[1];
  expect(question.delta({ ...source, user: "other" }, delta)).toBeUndefined();
  expect(question.delta(source, delta)).toBe(delta.payload.text);
  expect(question.review(source as typeof session, proposal)).toBeUndefined();
});
