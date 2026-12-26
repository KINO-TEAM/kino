import { expect, it, vi } from "vitest";
import examples from "../../../../fixtures/mvp/wire.json";
import { QuestionGate, projectRecent, type Frame } from "./questionWire";

function example<K extends Frame["type"]>(type: K) {
  return structuredClone(examples.find((x) => x.type === type)) as unknown as Extract<
    Frame,
    { type: K }
  >;
}
function start() {
  const query = example("agent.query");
  const action = example("action.request");
  const done = example("agent.completed");
  const request = example("context.request");
  const gate = new QuestionGate();
  const open = vi.fn(() => true);
  const highlight = vi.fn(() => true);
  const target = action.payload.target;
  const session = { store: "A", device: "pos1", session: "s1" };
  const question = gate.capture(query, session, target, { open, highlight }, () =>
    Date.parse("2026-12-25T09:30:10Z"),
  );
  return { gate, question, query, action, done, request, session, open, highlight };
}

it("freezes 42 separately from 43 and never executes a stream or repeated command", () => {
  const { question, query, session, action, done, open } = start();
  query.payload.entity = null;
  expect(question.notice(session, example("notification"))).toBe(action.payload.target.id);
  expect(question.selected()?.id.endsWith("042")).toBe(true);
  expect(question.delta(session, example("agent.delta"))).toBe("43번 주문을 열게요.");
  question.receive(session, action);
  expect(open).not.toHaveBeenCalled();
  question.receive(session, done);
  expect(question.receive(session, action)?.payload).toEqual({
    action_id: action.payload.action_id,
    status: "succeeded",
    code: "ok",
  });
  expect(question.receive(session, action)).toBeUndefined();
  expect(open).toHaveBeenCalledTimes(1);
  expect(open).toHaveBeenCalledWith(action.payload.target.id);
});

it("highlights only the selected line once", () => {
  const { question, session, action, done, highlight } = start();
  action.payload.target = question.selected()!;
  action.payload.name = "highlight_item";
  if (done.payload.response_type !== "action") throw Error();
  done.payload.message = "항목을 강조할게요.";
  done.payload.basis = "selection";
  question.receive(session, done);
  question.receive(session, action);
  question.receive(session, action);
  expect(highlight).toHaveBeenCalledTimes(1);
  expect(highlight).toHaveBeenCalledWith(action.payload.target.selected_item_id);
});

it("binds the sheet and requested fields without forwarding raw input", () => {
  const { question, session, request } = start();
  const lines = [{ menu_id: request.message_id, quantity: 1, options: [] }];
  expect(question.context(session, request, [{ ...lines[0]!, memo: "raw" }])).toBeUndefined();
  request.payload.draft_revision++;
  expect(question.context(session, request, lines)).toBeUndefined();
  request.payload.draft_revision--;
  expect(question.context(session, request, lines)?.payload.values).toEqual(lines);
});

it.each(["device", "store", "session"] as const)("discards a different %s", (key) => {
  const { question, session, done, action, open } = start();
  question.receive(session, done);
  question.receive({ ...session, [key]: "other" }, action);
  expect(open).not.toHaveBeenCalled();
});

it("invalidates old requests on switch, edit and lock even after return", () => {
  const { gate, question, session, request, done, action, open } = start();
  question.receive(session, done);
  gate.invalidate();
  gate.invalidate();
  expect(question.context(session, request, [])).toBeUndefined();
  expect(question.receive(session, action)).toBeUndefined();
  expect(open).not.toHaveBeenCalled();
});

it("rejects extra fields, expired actions, other targets and invalid capabilities", () => {
  for (const patch of [
    { approved: true },
    { name: "payment" },
    { expires_at: "2026-12-25T09:29:00Z" },
    { sheet_id: "sheet_03" },
  ]) {
    const { question, session, done, action, open } = start();
    question.receive(session, done);
    Object.assign(action.payload, patch);
    question.receive(session, action);
    expect(open).not.toHaveBeenCalled();
  }
});

it("projects the latest ten allowed events within five minutes", () => {
  const row = { event: "order.selected", seconds_ago: 300 };
  const saved = projectRecent([
    row,
    { ...row, seconds_ago: 301 },
    { ...row, event: "raw" },
    { ...row, memo: "x" },
  ]);
  expect(saved).toEqual([row]);
  expect(
    projectRecent(Array.from({ length: 31 }, (_, seconds_ago) => ({ ...row, seconds_ago }))),
  ).toHaveLength(10);
});

it("never retries a failed display operation and allows the next manual focus", () => {
  const { question, session, action, done, open, gate } = start();
  open.mockImplementation(() => {
    throw Error("raw");
  });
  question.receive(session, done);
  expect(question.receive(session, action)?.payload.status).toBe("failed");
  expect(question.receive(session, action)).toBeUndefined();
  expect(open).toHaveBeenCalledTimes(1);
  expect(gate.begin()()).toBe(true);
});
it("rejects stale window, version, expiration and cancellation", () => {
  const { question, session, action, request, done, open } = start();
  const values = [{ menu_id: request.message_id, quantity: 1, options: [] }];
  expect(question.context(session, { ...request, window_id: "win_99" }, values)).toBeUndefined();
  expect(question.context(session, { ...request, focus_epoch: 99 }, values)).toBeUndefined();
  request.payload.expires_at = "2026-12-25T09:29:00Z";
  expect(question.context(session, request, values)).toBeUndefined();
  question.receive(session, done);
  action.payload.target.version++;
  question.receive(session, action);
  action.payload.target.version--;
  question.receive(session, { ...done, type: "agent.cancel", payload: {} });
  question.receive(session, action);
  expect(open).not.toHaveBeenCalled();
});

it("reserves before a reentrant callback and scopes action IDs to a question", () => {
  const { question, gate, session, query, action, done, open, highlight } = start();
  open.mockImplementationOnce(() => {
    expect(question.receive(session, action)).toBeUndefined();
    return true;
  });
  question.receive(session, done);
  expect(question.receive(session, action)?.payload.status).toBe("succeeded");
  expect(open).toHaveBeenCalledTimes(1);
  const request_id = crypto.randomUUID();
  const next = gate.capture(
    { ...query, request_id },
    session,
    action.payload.target,
    { open, highlight },
    () => Date.parse("2026-12-25T09:30:10Z"),
  );
  next.receive(session, { ...done, request_id });
  expect(next.receive(session, { ...action, request_id })?.payload.status).toBe("succeeded");
  expect(open).toHaveBeenCalledTimes(2);
});

it("distinguishes a standalone notification from a correlated stream", () => {
  const { question, session } = start();
  const notice = example("notification");
  expect(question.notice(session, notice)).toBe(notice.payload.entity_id);
  expect(question.notice({ ...session, store: "B" }, notice)).toBeUndefined();
  expect(
    question.notice(session, Object.assign({}, notice, { request_id: notice.message_id })),
  ).toBeUndefined();
  const delta = example("agent.delta");
  expect(question.delta(session, { ...delta, window_id: "win_03" })).toBeUndefined();
  expect(question.delta(session, delta)).toBe(delta.payload.text);
  expect(question.delta(session, delta)).toBeUndefined();
});

it("rejects a completion predating the query", () => {
  const { question, session, action, done, open } = start();
  done.payload.as_of = "2026-12-25T09:29:59Z";
  question.receive(session, done);
  question.receive(session, action);
  expect(open).not.toHaveBeenCalled();
});

it("preserves WIRE-02 newest-first ordering and trims an unsorted 12-event input", () => {
  const events = [11, 1, 10, 0, 2, 3, 4, 5, 6, 7, 8, 9].map((seconds_ago) => ({
    event: "order.selected",
    seconds_ago,
  }));
  expect(projectRecent(events).map((row) => row.seconds_ago)).toEqual([
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9,
  ]);
});
