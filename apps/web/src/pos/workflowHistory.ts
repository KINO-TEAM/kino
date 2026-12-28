import { projectRecent, QuestionGate } from "./questionWire";

import type { ReviewSession as Session } from "./windowProposal";
type OrderRef = { id: string; version: number };
type Entry = {
  workflow: string;
  event: ReturnType<typeof projectRecent>[number]["event"];
  at: number;
};
type Task = {
  ownerWindow: string | null;
  workflow: string;
  sheet: string;
  revision: number;
  order: OrderRef | null;
  suspendedAt: number | null;
  resumedAt: number | null;
  noticeId: string | null;
  last: number;
  seen: boolean;
};
const uuid = (value: string) =>
  typeof value === "string" &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
function validOrder(row: OrderRef) {
  return (
    !!row &&
    Object.keys(row).length === 2 &&
    uuid(row.id) &&
    Number.isSafeInteger(row.version) &&
    row.version > 0
  );
}

// One collector per local practice session. No generic event, input or text ingestion.
export class WorkflowHistory {
  private tasks = new Map<string, Task>();
  private entries: Entry[] = [];
  private focus: Task | null = null;
  private locked = false;
  private closed = false;
  private generation = 0;
  private sessionEpoch = 0;
  private sheet = 0;
  private identity: Session;

  constructor(
    session: Session,
    private gate: QuestionGate,
    private clock: () => number,
    private idleMs: number,
    private verify: (task: Readonly<Task>) => boolean,
  ) {
    if (!Number.isFinite(idleMs) || idleMs <= 0) throw Error("invalid inactivity interval");
    this.identity = { ...session };
  }

  create(order: OrderRef | null = null, ownerWindow?: string) {
    if (this.closed || this.locked || (order !== null && !validOrder(order)))
      throw Error("unavailable workflow");
    const workflow = crypto.randomUUID();
    this.tasks.set(workflow, {
      ownerWindow: ownerWindow ?? null,
      workflow,
      sheet: "sheet_" + ++this.sheet,
      revision: 0,
      order: order ? { id: order.id, version: order.version } : null,
      suspendedAt: null,
      resumedAt: null,
      noticeId: null,
      last: this.clock(),
      seen: false,
    });
    return workflow;
  }

  private prune() {
    const now = this.clock();
    this.entries = this.entries.filter((row) => now - row.at <= 300000);
    if (this.focus && now - this.focus.last >= this.idleMs) {
      this.suspend(this.focus, null, this.focus.last + this.idleMs);
      this.focus = null;
      this.invalidate();
    }
  }
  private invalidate() {
    this.generation++;
    this.gate.invalidate();
  }
  private record(task: Task, event: Entry["event"], at = this.clock()) {
    this.entries.push({ workflow: task.workflow, event, at });
    this.entries.sort((a, b) => a.at - b.at);
    if (this.entries.length > 30) this.entries.shift();
  }
  private suspend(task: Task, noticeId: string | null, at = this.clock()) {
    task.suspendedAt = at;
    task.noticeId = noticeId;
    task.resumedAt = null;
    if (this.clock() - at <= 300000) this.record(task, "task.interrupted", at);
  }

  // Arrival is not a direct user transition.
  notice() {
    this.prune();
  }
  activate(workflow: string, noticeId: string | null = null) {
    this.prune();
    const next = this.tasks.get(workflow);
    if (this.closed || this.locked || !next || (noticeId !== null && !uuid(noticeId))) return false;
    if (next === this.focus) return true;
    if (!this.verify(structuredClone(next))) return false;
    if (this.focus) this.suspend(this.focus, noticeId);
    this.invalidate();
    this.focus = next;
    next.last = this.clock();
    if (next.seen) next.resumedAt = next.last;
    this.record(next, next.seen ? "task.resumed" : next.order ? "order.selected" : "draft.created");
    next.seen = true;
    return true;
  }

  current() {
    this.prune();
    return this.focus ? structuredClone(this.focus) : null;
  }
  size() {
    this.prune();
    return this.entries.length;
  }
  recent() {
    this.prune();
    const now = this.clock();
    return projectRecent(
      this.entries
        .filter((row) => row.workflow === this.focus?.workflow)
        .slice(-10)
        .map((row) => ({ event: row.event, seconds_ago: Math.floor((now - row.at) / 1000) })),
    ).sort((a, b) => b.seconds_ago - a.seconds_ago);
  }

  // Callers supply the explicitly selected task, not a stale suggestion from history.
  capture(
    query: Parameters<QuestionGate["capture"]>[0],
    latest: Parameters<QuestionGate["capture"]>[2],
    actions: Parameters<QuestionGate["capture"]>[3],
    now = Date.now,
  ) {
    const current = this.current();
    const { entity, task } = query.payload;
    if (
      !current ||
      !task ||
      !entity ||
      (current.ownerWindow !== null && query.window_id !== current.ownerWindow) ||
      task.sheet_id !== current.sheet ||
      task.draft_revision !== current.revision ||
      !this.verify(current)
    )
      return;
    if (
      entity.type === "draft"
        ? current.order !== null
        : entity.id !== current.order?.id || entity.version !== current.order.version
    )
      return;
    const snapshot = structuredClone(query);
    snapshot.payload.recent_actions = this.recent();
    const generation = this.generation;
    const question = this.gate.capture(
      snapshot,
      this.identity,
      latest,
      actions,
      now,
      () => {
        const active = this.current();
        return (
          !!active &&
          generation === this.generation &&
          active.workflow === current.workflow &&
          active.sheet === current.sheet &&
          active.revision === current.revision &&
          this.verify(active)
        );
      },
      current.ownerWindow ?? undefined,
    );
    return {
      ...question,
      recent: () => question.recent().sort((a, b) => b.seconds_ago - a.seconds_ago),
    };
  }

  edit() {
    this.prune();
    if (!this.focus) return;
    this.focus.revision++;
    this.focus.last = this.clock();
    this.invalidate();
  }
  selectLine() {
    this.prune();
    if (!this.focus) return;
    this.focus.last = this.clock();
    this.record(this.focus, "order_item.selected");
    this.invalidate();
  }
  owns(workflow: string, store: string, device: string) {
    return (
      this.identity.store === store && this.identity.device === device && this.tasks.has(workflow)
    );
  }
  bindView(store: string, device: string) {
    const epoch = this.sessionEpoch;
    const valid = () =>
      !this.locked &&
      !this.closed &&
      epoch === this.sessionEpoch &&
      this.identity.store === store &&
      this.identity.device === device;
    return valid() ? valid : null;
  }
  beginHighlight() {
    const valid = this.gate.begin();
    return () => {
      const current = this.current();
      return !!current && valid() && this.verify(current) && valid();
    };
  }
  beginSave() {
    this.prune();
    const task = this.focus;
    const epoch = this.sessionEpoch;
    const order = task?.order;
    const revision = task?.revision;
    return (result: OrderRef) => {
      this.prune();
      if (
        !task ||
        this.locked ||
        epoch !== this.sessionEpoch ||
        task !== this.tasks.get(task.workflow) ||
        revision !== task.revision ||
        order !== task.order ||
        !validOrder(result) ||
        !this.verify(structuredClone(task))
      )
        return false;
      if (task.order && (result.id !== task.order.id || result.version <= task.order.version))
        return false;
      task.order = { id: result.id, version: result.version };
      if (task === this.focus) task.last = this.clock();
      this.record(task, "draft.saved");
      if (task === this.focus) this.invalidate();
      return true;
    };
  }

  close(workflow: string) {
    if (this.locked) return;
    if (this.focus?.workflow === workflow) {
      this.focus = null;
      this.invalidate();
    }
    this.tasks.delete(workflow);
    this.entries = this.entries.filter((row) => row.workflow !== workflow);
  }
  lock() {
    this.sessionEpoch++;
    this.invalidate();
    this.locked = true;
    this.focus = null;
    this.entries = [];
    for (const [id, task] of this.tasks) {
      if (task.order) this.tasks.delete(id);
      else {
        task.noticeId = null;
        task.suspendedAt = null;
        task.resumedAt = null;
      }
    }
  }
  unlock(session: Session) {
    if (this.closed) return false;
    if (
      session.store !== this.identity.store ||
      session.user !== this.identity.user ||
      session.device !== this.identity.device
    ) {
      this.logout();
      return false;
    }
    if (session.session === this.identity.session) return false;
    if (!this.locked) this.lock();
    this.identity = { ...session };
    this.locked = false;
    this.invalidate();
    return true;
  }
  logout() {
    this.lock();
    this.tasks.clear();
    this.closed = true;
  }
}
