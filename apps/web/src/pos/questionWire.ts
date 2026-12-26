import type { components } from "../../../../packages/api-client/schema";

type Schemas = components["schemas"];
export type Frame = Schemas["WireFrame"];
type Session = { store: string; device: string; session: string };
type Actions = { open: (id: string) => boolean; highlight: (item: string) => boolean };
type Recent = Schemas["RecentAction"];
type Target = Schemas["VersionedTarget"];
const events: readonly Recent["event"][] = [
  "order.selected",
  "order_item.selected",
  "draft.created",
  "draft.saved",
  "task.interrupted",
  "task.resumed",
];
const uuid = (value: unknown): value is string =>
  typeof value === "string" &&
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
function exact(value: unknown, ...keys: string[]): boolean {
  return (
    !!value &&
    typeof value === "object" &&
    Object.keys(value).length === keys.length &&
    keys.every((k) => Object.hasOwn(value, k))
  );
}
function future(value: string, now: number) {
  return (
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(value) &&
    Date.parse(value) > now
  );
}

// Input is already isolated to one task in one authenticated device session.
export function projectRecent(history: readonly unknown[]): Recent[] {
  return history
    .filter((v): v is Recent => {
      if (!exact(v, "event", "seconds_ago")) return false;
      const { event, seconds_ago } = v as Recent;
      return (
        events.includes(event) &&
        Number.isInteger(seconds_ago) &&
        seconds_ago >= 0 &&
        seconds_ago <= 300
      );
    })
    .sort((a, b) => a.seconds_ago - b.seconds_ago)
    .slice(0, 10)
    .map(({ event, seconds_ago }) => ({ event, seconds_ago }));
}

function safeLine(value: unknown): value is Schemas["QuoteLine"] {
  if (!exact(value, "menu_id", "quantity", "options")) return false;
  const { menu_id, quantity, options } = value as Schemas["QuoteLine"];
  return (
    uuid(menu_id) &&
    Number.isInteger(quantity) &&
    quantity >= 1 &&
    quantity <= 999 &&
    Array.isArray(options) &&
    options.length <= 32 &&
    options.every(
      (o) =>
        exact(o, "option_id", "quantity") &&
        uuid(o.option_id) &&
        Number.isInteger(o.quantity) &&
        o.quantity >= 1 &&
        o.quantity <= 10,
    ) &&
    new Set(options.map((o) => o.option_id)).size === options.length
  );
}

function sameTarget(target: Target, known: Target | null) {
  return (
    !!known &&
    exact(target, "id", "type", "version", "selected_item_id") &&
    target.type === "order" &&
    uuid(target.id) &&
    target.id === known.id &&
    target.version === known.version &&
    Number.isSafeInteger(target.version) &&
    target.version > 0 &&
    target.selected_item_id === known.selected_item_id
  );
}

// One gate per practice session. The GUI supplies trusted local snapshots, never network JSON.
export class QuestionGate {
  private epoch = 0;
  private consumed = new Set<string>();
  invalidate() {
    this.epoch++;
  }
  begin() {
    this.invalidate();
    const epoch = this.epoch;
    return () => epoch === this.epoch;
  }

  capture(
    local: Schemas["AgentQueryFrame"],
    session: Session,
    latest: Target | null,
    actions: Actions,
    now = Date.now,
  ) {
    const active = this.begin();
    const q = structuredClone(local);
    const identity = { ...session };
    const last = structuredClone(latest);
    const { entity, task, device } = q.payload;
    const chosen =
      entity?.type === "order" && entity.version !== null
        ? { ...entity, version: entity.version }
        : null;
    const envelope = {
      schema_version: q.schema_version,
      request_id: q.request_id,
      conversation_id: q.conversation_id,
      window_id: q.window_id,
      focus_epoch: q.focus_epoch,
    };
    const matches = (source: Session, f: Frame) =>
      active() &&
      source.device === identity.device &&
      source.store === identity.store &&
      source.session === identity.session &&
      exact(f, ...Object.keys(envelope), "type", "message_id", "payload") &&
      uuid(f.message_id) &&
      "request_id" in f &&
      f.schema_version === "1.0" &&
      f.request_id === q.request_id &&
      f.conversation_id === q.conversation_id &&
      f.window_id === q.window_id &&
      f.focus_epoch === q.focus_epoch;
    let completed: Schemas["ActionResponse"] | undefined;
    let ended = false;
    const consumed = this.consumed;
    return {
      selected: () => (active() && chosen ? { ...chosen } : null),
      recent: () => (active() ? projectRecent(q.payload.recent_actions) : []),
      context(
        source: Session,
        f: Schemas["ContextRequestFrame"],
        lines: unknown[],
      ): Schemas["ContextResponseFrame"] | undefined {
        if (ended || !matches(source, f) || f.type !== "context.request" || !task) return;
        const p = f.payload;
        if (
          !exact(p, "context_id", "sheet_id", "draft_revision", "expires_at", "fields") ||
          !uuid(p.context_id) ||
          p.sheet_id !== task.sheet_id ||
          p.draft_revision !== task.draft_revision ||
          !future(p.expires_at, now()) ||
          !Array.isArray(p.fields) ||
          p.fields.length !== 3 ||
          !p.fields.includes("menu_id") ||
          !p.fields.includes("options") ||
          !p.fields.includes("quantity")
        )
          return;
        if (!Array.isArray(lines) || !lines.length || lines.length > 100 || !lines.every(safeLine))
          return;
        return {
          ...envelope,
          type: "context.response",
          message_id: crypto.randomUUID(),
          payload: {
            context_id: p.context_id,
            sheet_id: p.sheet_id,
            draft_revision: p.draft_revision,
            status: "ok",
            values: structuredClone(lines),
          },
        };
      },
      receive(source: Session, f: Frame): Schemas["ActionResultFrame"] | undefined {
        if (!matches(source, f)) return;
        if (f.type === "agent.cancel") {
          ended = true;
          completed = undefined;
          return;
        }
        if (f.type === "agent.completed" && !ended) {
          ended = true;
          const p = f.payload;
          if (
            exact(p, "response_type", "message", "basis", "as_of", "action_id") &&
            p.response_type === "action" &&
            uuid(p.action_id) &&
            future(p.as_of, 0) &&
            Date.parse(p.as_of) <= now()
          )
            completed = { ...p };
          return;
        }
        if (f.type !== "action.request" || !completed) return;
        const p = f.payload;
        if (
          !exact(p, "name", "action_id", "target", "expires_at", "sheet_id", "draft_revision") ||
          p.action_id !== completed.action_id ||
          consumed.has(p.action_id) ||
          !device.capabilities.includes(p.name) ||
          p.sheet_id !== (task?.sheet_id ?? null) ||
          p.draft_revision !== (task?.draft_revision ?? null) ||
          !future(p.expires_at, now())
        )
          return;
        let execute: () => boolean;
        if (
          p.name === "open_order_window" &&
          completed.message === "43번 주문을 열게요." &&
          completed.basis === "latest_accepted" &&
          sameTarget(p.target, last)
        ) {
          execute = () => actions.open(p.target.id);
        } else if (
          p.name === "highlight_item" &&
          completed.message === "항목을 강조할게요." &&
          completed.basis === "selection" &&
          sameTarget(p.target, chosen) &&
          uuid(p.target.selected_item_id)
        ) {
          const item = p.target.selected_item_id;
          execute = () => actions.highlight(item);
        } else return;
        // Reserve before invoking a callback that can itself switch the active window.
        consumed.add(p.action_id);
        completed = undefined;
        let ok = false;
        try {
          ok = execute() === true;
        } catch {
          /* Do not expose callback errors or replay. */
        }
        return {
          ...envelope,
          type: "action.result",
          message_id: crypto.randomUUID(),
          payload: ok
            ? { action_id: p.action_id, status: "succeeded", code: "ok" }
            : { action_id: p.action_id, status: "failed", code: "unavailable" },
        };
      },
    };
  }
}
