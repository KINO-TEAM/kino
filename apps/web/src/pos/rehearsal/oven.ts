// Local rehearsal only. Integer seconds since 18:00. No scheduler or network.
export type Route = "platform" | "agency" | "internal" | "app_pickup" | "unsupported";
type Ticket = { order: string; store: string; revision: number; generation: number };
type Outcome = "ok" | "temporary" | "lost" | "denied";
type Status = "idle" | "sent" | "unknown" | "waiting" | "manual" | "internal";

export class Oven {
  now = 0;
  inserted: number | null = null;
  due: number | null = null;
  actual: number | null = null;
  elapsedAt: number | null = null;
  processedAt: number | null = null;
  status: Status = "idle";
  outcome: Outcome = "ok";
  attempts: string[] = [];
  retryAt: number | null = null;
  cancelled = false;
  needsReview = false;
  private revision = 1;
  private generation = 0;
  lastExtension: number | null = null;
  private extensions = new Map<string, { input: string; due: number }>();
  constructor(
    readonly store: string,
    readonly order: string,
    readonly pies: number,
    readonly route: Route,
    private jitter: () => number,
  ) {
    if (!Number.isSafeInteger(pies) || pies < 0) throw Error("invalid count");
  }

  ticket(): Ticket {
    return {
      order: this.order,
      store: this.store,
      revision: this.revision,
      generation: this.generation,
    };
  }
  private valid(t: Ticket) {
    return (
      !this.cancelled &&
      !this.needsReview &&
      t.order === this.order &&
      t.store === this.store &&
      t.revision === this.revision &&
      t.generation === this.generation
    );
  }
  load() {
    if (this.cancelled || this.actual !== null) return [0, 0, 0, 0];
    if (this.elapsedAt !== null) return [0, 0, 0, this.pies];
    if (this.inserted === null) return [this.pies, 0, 0, 0];
    return this.now - this.inserted < 270 ? [0, this.pies, 0, 0] : [0, 0, this.pies, 0];
  }
  insert() {
    if (this.cancelled || this.needsReview || this.actual !== null || !this.pies) return null;
    if (this.inserted === null) {
      this.inserted = this.now;
      this.due = this.now + 360;
      this.generation++;
    }
    return this.due;
  }
  extend(key: string, t: Ticket, seconds: number) {
    const input = JSON.stringify([t.store, t.order, t.revision, t.generation, seconds]);
    const previous = this.extensions.get(key);
    if (previous) return previous.input === input ? previous.due : null;
    if (
      !key ||
      !this.valid(t) ||
      this.due === null ||
      this.due <= this.now ||
      this.actual !== null ||
      !Number.isSafeInteger(seconds) ||
      seconds <= 0 ||
      !Number.isSafeInteger(this.due + seconds)
    )
      return null;
    this.due += seconds;
    this.lastExtension = this.now;
    this.generation++;
    this.extensions.set(key, { input, due: this.due });
    return this.due;
  }
  advance(seconds: number) {
    if (!Number.isSafeInteger(seconds) || seconds < 0 || !Number.isSafeInteger(this.now + seconds))
      throw Error("invalid clock");
    this.now += seconds;
    this.elapsed(this.ticket());
    if (this.retryAt !== null && this.now >= this.retryAt) this.attempt();
  }
  elapsed(t: Ticket) {
    if (
      !this.valid(t) ||
      this.actual !== null ||
      this.elapsedAt !== null ||
      this.due === null ||
      this.now < this.due
    )
      return;
    this.elapsedAt = this.due;
    this.processedAt = this.now;
    this.ready();
  }
  canComplete() {
    return (
      !this.cancelled &&
      !this.needsReview &&
      this.actual === null &&
      (this.pies === 0 || this.inserted !== null)
    );
  }
  staff() {
    if (!this.canComplete()) return;
    this.actual = this.now;
    this.generation++;
    this.ready();
  }
  private ready() {
    if (this.status !== "idle") return;
    if (this.route === "internal") {
      this.status = "internal";
      return;
    }
    if (this.route === "unsupported") {
      this.status = "manual";
      return;
    }
    this.attempt();
  }
  private attempt() {
    this.retryAt = null;
    if (this.cancelled || this.needsReview || this.attempts.length >= 4) return;
    this.attempts.push(JSON.stringify([this.store, this.order, 1, this.route, "ready"]));
    if (this.outcome === "ok") this.status = "sent";
    else if (this.outcome === "lost") this.status = "unknown";
    else if (this.outcome === "denied") this.status = "manual";
    else this.retry();
  }
  private retry() {
    if (this.attempts.length >= 4) {
      this.status = "manual";
      return;
    }
    this.status = "waiting";
    this.retryAt = this.now + 2 ** (this.attempts.length - 1) + Math.floor(this.jitter() * 2);
  }
  reconcile(answer: "confirmed" | "unavailable" | "not_delivered") {
    if (this.status !== "unknown") return;
    if (answer === "confirmed") this.status = "sent";
    else if (answer === "unavailable" || this.cancelled || this.needsReview) this.status = "manual";
    else this.retry();
  }
  private retire() {
    this.generation++;
    this.retryAt = null;
    if (this.status === "waiting") this.status = "manual";
  }
  cancel() {
    this.cancelled = true;
    this.retire();
  }
  revise() {
    this.needsReview = true;
    this.revision++;
    this.retire();
  }
}
