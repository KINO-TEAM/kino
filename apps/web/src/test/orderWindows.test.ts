import { expect, it, vi } from "vitest";
import { terminalBus } from "./fixtures/terminalBus";
import { orderWindows } from "../pos/orderWindows";
import { QuestionGate } from "../pos/questionWire";
import { WorkflowHistory } from "../pos/workflowHistory";

const id = (n: number) => "00000000-0000-4000-8000-" + String(n).padStart(12, "0");
const ticket = { id: id(42), version: 1 };
const session = { store: id(1), user: "u", device: "pos", session: "s1" };
function setup() {
  const bus = terminalBus(() => 0);
  const port = bus.bind(id(1), "pos");
  const gate = new QuestionGate();
  const history = new WorkflowHistory(
    session,
    gate,
    () => 0,
    600000,
    () => true,
  );
  const windows = orderWindows(port, history);
  return { bus, port, history, windows };
}

it("rejects foreign saves and stale edits, reads the committed revision once per view", () => {
  const { windows, bus, history } = setup();
  const ledger = vi.fn(),
    queue = vi.fn(),
    foreign = vi.fn();
  let row = ticket;
  windows.observe("ledger", () => row, ledger);
  windows.observe("queue", () => row, queue);
  bus.bind(id(2), "pos").connect("ledger", foreign);
  const a = windows.editor(ticket),
    b = windows.editor();
  a.focus();
  expect(b.edit()).toBe(false);
  expect(b.save()).toBeUndefined();
  expect(() => windows.editor(ticket)).toThrow(/owner/);
  const stale = a.save()!;
  a.edit();
  row = { ...ticket, version: 2 };
  expect(stale(id(1), row)).toBe(false);
  expect(a.save()!(id(2), row)).toBe(false);
  expect(queue).not.toHaveBeenCalled();
  const save = a.save()!;
  expect(save(id(1), row)).toBe(true);
  expect(save(id(1), row)).toBe(false);
  for (const view of [ledger, queue]) {
    expect(view).toHaveBeenCalledOnce();
    expect(view).toHaveBeenCalledWith(row);
  }
  expect(foreign).not.toHaveBeenCalled();
  expect(history.current()?.order).toEqual(row);
});

it("G1 keeps 42 on notice, rejects a delayed Host after switching back and closing", async () => {
  const { windows, port, history } = setup();
  const a = windows.editor(ticket),
    other = { id: id(43), version: 1 },
    b = windows.editor(other);
  a.focus();
  const highlight = vi.fn();
  const delayed = Promise.resolve().then(a.proposal(highlight)!);
  port.publish(other);
  expect(history.current()?.order).toEqual(ticket);
  b.focus();
  a.focus();
  await delayed;
  expect(history.recent().map((x) => x.event)).toEqual([
    "order.selected",
    "task.interrupted",
    "task.resumed",
  ]);
  const closed = Promise.resolve().then(a.proposal(highlight)!);
  a.close();
  windows.editor(ticket).focus();
  await closed;
  expect(highlight).not.toHaveBeenCalled();
});

it("G2 binds only saved draft and rejects cross-draft and previous session callbacks", async () => {
  const { windows, history } = setup();
  const a = windows.editor(),
    b = windows.editor();
  a.focus();
  const apply = vi.fn();
  const delayed = Promise.resolve().then(a.proposal(apply)!);
  b.focus();
  await delayed;
  expect(history.current()?.order).toBeNull();
  const beforeLock = b.proposal(apply)!;
  history.lock();
  history.unlock({ ...session, session: "s2" });
  b.focus();
  beforeLock();
  expect(apply).not.toHaveBeenCalled();
  expect(b.save()!(id(1), ticket)).toBe(true);
  a.focus();
  expect(history.current()?.order).toBeNull();
  const valid = a.proposal(apply)!;
  valid();
  valid();
  expect(apply).toHaveBeenCalledOnce();
});

it("replays a missed notice after reconnect without saving again or taking focus", () => {
  const { windows, history } = setup();
  const owner = windows.editor(ticket),
    other = windows.editor();
  owner.focus();
  const save = owner.save()!;
  other.focus();
  const committed = { ...ticket, version: 2 };
  expect(save(id(1), committed)).toBe(true);
  const render = vi.fn();
  const close = windows.observe("ledger", () => committed, render);
  expect(render).toHaveBeenCalledWith(committed);
  expect(save(id(1), committed)).toBe(false);
  expect(render).toHaveBeenCalledOnce();
  expect(history.current()?.order).toBeNull();
  close();
});

it("revokes view reads on lock and requires a new subscription after authentication", () => {
  const { windows, history, port } = setup();
  const read = vi.fn(() => ticket),
    render = vi.fn();
  windows.observe("ledger", read, render);
  history.lock();
  port.publish(ticket);
  expect(read).not.toHaveBeenCalled();
  history.unlock({ ...session, session: "s2" });
  const current = { ...ticket, version: 2 };
  port.publish(current);
  expect(read).not.toHaveBeenCalled();
  windows.observe("ledger", () => current, render);
  expect(render).toHaveBeenCalledExactlyOnceWith(current);
});

it("checks the session again after a read and never renders a revoked result", () => {
  const { windows, history, port } = setup();
  const render = vi.fn();
  windows.observe(
    "queue",
    () => {
      history.logout();
      return ticket;
    },
    render,
  );
  port.publish(ticket);
  expect(render).not.toHaveBeenCalled();
});

it("does not regress when the ledger already passed a notification", () => {
  const { windows, port } = setup();
  const current = { ...ticket, version: 3 };
  const render = vi.fn();
  windows.observe("ledger", () => current, render);
  port.publish(ticket);
  expect(render).toHaveBeenCalledExactlyOnceWith(current);
  port.publish(current);
  expect(render).toHaveBeenCalledTimes(1);
});

it("a superseded save cannot bind a fresh draft to the wrong order", () => {
  const { windows, history } = setup();
  const editor = windows.editor();
  editor.focus();
  const earlier = editor.save()!,
    later = editor.save()!;
  expect(earlier(session.store, ticket)).toBe(false);
  expect(history.current()?.order).toBeNull();
  expect(later(session.store, { id: id(43), version: 1 })).toBe(true);
});

it("does not bind a view while its session is locked", () => {
  const { windows, history, port } = setup();
  history.lock();
  const read = vi.fn(() => ticket);
  const off = windows.observe("ledger", read, vi.fn());
  history.unlock({ ...session, session: "s2" });
  port.publish(ticket);
  expect(read).not.toHaveBeenCalled();
  off();
});

it("refreshes the ledger on earlier success even if a later save never returns", () => {
  const { windows, history } = setup();
  const render = vi.fn();
  windows.observe("ledger", () => ticket, render);
  const editor = windows.editor();
  editor.focus();
  const earlier = editor.save()!;
  editor.save();
  expect(earlier(session.store, ticket)).toBe(false);
  expect(history.current()?.order).toBeNull();
  expect(render).toHaveBeenCalledExactlyOnceWith(ticket);
});
