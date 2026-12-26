import type { Oven } from "../oven";
import { projectRecent } from "../../questionWire";
// Internal synthetic exercise only. One bounded collector per proposal, no public wire schema.
type Scope = {
  store: string;
  device: string;
  session: string;
  workflow: string;
  request: string;
  proposal: string;
};
const fields = ["store", "device", "session", "workflow", "request", "proposal"] as const;
const evidence = {
  summary: "observed",
  staff_ready: "confirmed",
  recommend: "inferred",
  accept: "confirmed",
  reject: "confirmed",
  silent: "observed",
  choose: "confirmed",
  correct: "confirmed",
} as const;
type Kind = keyof typeof evidence;
type Item = {
  count?: number;
  spanSeconds?: number;
  seq: number;
  kind: Kind;
  minutes: number | null;
  evidence: (typeof evidence)[Kind];
};
type Result = {
  suggested: number | null;
  reply: "accept" | "reject" | "silent" | null;
  chosen: number | null;
  corrected: number | null;
};
const empty = (): Result => ({ suggested: null, reply: null, chosen: null, corrected: null });

function select(input: unknown): Item | null {
  if (
    !input ||
    typeof input !== "object" ||
    Array.isArray(input) ||
    Object.keys(input).length !== 3 ||
    !["seq", "kind", "minutes"].every((k) => Object.hasOwn(input, k))
  )
    return null;
  const { seq, kind, minutes } = input as Item;
  if (
    !Number.isSafeInteger(seq) ||
    seq < 1 ||
    typeof kind !== "string" ||
    !Object.hasOwn(evidence, kind)
  )
    return null;
  if (kind === "recommend" || kind === "choose" || kind === "correct") {
    if (minutes === null || !Number.isSafeInteger(minutes) || minutes < 1 || minutes > 180)
      return null;
  } else if (minutes !== null) return null;
  return { seq, kind, minutes, evidence: evidence[kind] };
}

export function alerts(peak: boolean, candidates: ("unaccepted" | "suggest")[]) {
  return [
    ...new Set(candidates.filter((kind) => kind === "unaccepted" || (!peak && kind === "suggest"))),
  ];
}

export class TraceDrill {
  private queue: Item[] = [];
  private quarantine: Item[] = [];
  private latest = 0;
  private enabled = true;
  private busy = false;
  private pending = 0;
  private outcome = empty();
  private scope: Scope;
  dropped = 0;
  get failed() {
    return this.quarantine.length;
  }
  constructor(
    session: Scope,
    private capacity: number,
  ) {
    if (!Number.isSafeInteger(capacity) || capacity < 1 || capacity > 100)
      throw Error("invalid drill capacity");
    if (
      Object.keys(session).length !== fields.length ||
      fields.some(
        (k) =>
          !Object.hasOwn(session, k) ||
          typeof session[k] !== "string" ||
          !/^([A-Za-z0-9_-]){1,36}$/.test(session[k]),
      )
    )
      throw Error("invalid synthetic context");
    this.scope = { ...session };
  }
  result() {
    return { ...this.outcome };
  }
  summary(scope: Scope, seq: number, history: readonly unknown[]) {
    if (!history.length || history.length > 10) return false;
    const safe = projectRecent(history);
    if (safe.length !== history.length) return false;
    const spanSeconds = safe.at(-1)!.seconds_ago - safe[0]!.seconds_ago;
    return this.enqueue(
      scope,
      { seq, kind: "summary", minutes: null },
      { count: safe.length, spanSeconds },
    );
  }
  offer(scope: Scope, input: unknown) {
    return this.enqueue(scope, input);
  }
  private enqueue(
    scope: Scope,
    input: unknown,
    summary?: { count: number; spanSeconds: number } | { actualSeconds: number },
  ) {
    if (!this.enabled || fields.some((k) => scope[k] !== this.scope[k])) return false;
    const item = select(input);
    if (
      !item ||
      item.seq <= this.latest ||
      (item.kind === "staff_ready" && (!summary || !("actualSeconds" in summary)))
    )
      return false;
    const next = this.result();
    switch (item.kind) {
      case "recommend":
        if (next.suggested !== null) return false;
        next.suggested = item.minutes;
        break;
      case "accept":
      case "reject":
      case "silent":
        if (next.suggested === null || next.reply !== null) return false;
        next.reply = item.kind;
        break;
      case "choose":
        if (next.reply === null || next.chosen !== null) return false;
        next.chosen = item.minutes;
        break;
      case "correct":
        if (next.chosen === null || next.corrected !== null) return false;
        next.corrected = item.minutes;
        break;
    }
    if (this.queue.length + this.pending >= this.capacity) {
      const i = this.queue.findIndex((row) => row.kind === "summary");
      this.dropped++;
      if (i < 0) return false;
      this.queue.splice(i, 1);
    }
    this.queue.push({ ...item, ...summary });
    this.latest = item.seq;
    this.outcome = next;
    return true;
  }
  staff(oven: Oven, seq: number, sink: (row: Readonly<Item>) => Promise<void>) {
    const before = oven.actual;
    oven.staff();
    if (
      before === null &&
      oven.actual !== null &&
      oven.store === this.scope.store &&
      oven.order === this.scope.workflow
    ) {
      if (
        this.enqueue(
          this.scope,
          { seq, kind: "staff_ready", minutes: null },
          { actualSeconds: oven.actual },
        )
      ) {
        queueMicrotask(() => void this.flush(sink));
      }
    }
    return oven.actual;
  }
  async flush(accept: (row: Readonly<Item>) => Promise<void>) {
    if (this.busy || !this.enabled) return;
    this.busy = true;
    try {
      // Drain one bounded batch; new arrivals wait for another turn.
      const batch = this.queue.splice(0);
      this.pending = batch.length;
      for (const item of batch) {
        for (let attempt = 1; attempt <= 3 && this.enabled; attempt++) {
          try {
            let timer: ReturnType<typeof setTimeout> | undefined;
            const timeout = new Promise<never>((_, reject) => {
              timer = setTimeout(() => reject(new Error("sink timeout")), 1000);
            });
            try {
              await Promise.race([accept({ ...item }), timeout]);
            } finally {
              clearTimeout(timer);
            }
            break;
          } catch {
            if (this.enabled && attempt === 3) {
              if (this.failed === this.capacity) {
                this.quarantine.shift();
                this.dropped++;
              }
              this.quarantine.push(item);
            }
          }
        }
        this.pending--;
      }
    } finally {
      this.pending = 0;
      this.busy = false;
    }
  }
  disable() {
    this.enabled = false;
    this.queue = [];
    this.quarantine = [];
    this.outcome = empty();
  }
}
