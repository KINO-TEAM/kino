import type { Order } from "../shared/api/types";
import { FULFILLMENT_LABEL, formatTime, formatWon } from "../shared/format";
import type { Practice } from "../shared/practice";

type Copy = "주방용" | "고객용";
type Target = Readonly<{ orderId: string; version: number; copy: Copy }>;
type Paper = Target & { readonly lines: readonly string[] };
type Issue = Target &
  Readonly<{
    store: string;
    actor: string;
    key: string;
    id: string;
    at: string;
    sequence: number;
    original: string | null;
    action: "original" | "reissue";
  }>;

// Select display fields at the UI boundary. Never pass Order or free-form notes to the printer.
export function receiptFor(order: Order, copy: Copy): Paper {
  const priced = copy === "고객용";
  const lines = [
    "#" + order.order_no + " · " + FULFILLMENT_LABEL[order.fulfillment_type] + " · " + copy,
    order.business_date + " " + formatTime(order.ordered_at),
  ];
  for (const item of order.items) {
    lines.push(item.name + " ×" + item.quantity + (priced ? " " + formatWon(item.line_total) : ""));
    for (const option of item.selected_options)
      lines.push("└ " + option.name + " ×" + option.quantity);
  }
  if (order.utensils_needed) lines.push("수저 필요");
  if (priced) {
    for (const a of order.adjustments)
      lines.push(a.name + " " + (a.kind === "discount" ? "−" : "+") + formatWon(a.amount));
    lines.push("합계 " + formatWon(order.total));
  }
  return { orderId: order.id, version: order.version, copy, lines };
}

function targetOf(paper: Target) {
  return JSON.stringify([paper.orderId, paper.version, paper.copy]);
}

// Bound once to a single mock session. No persistence, network or device driver.
export class PracticePrinter {
  readonly session = crypto.randomUUID();
  private stopped = false;
  private requests = new Map<string, { issue: Issue; body: string }>();
  private records = new Map<string, Issue[]>();
  constructor(
    private readonly store: string,
    private readonly actor: string,
  ) {}

  history(paper: Target): readonly Issue[] {
    return this.records.get(targetOf(paper))?.slice() ?? [];
  }

  issue(paper: Paper, key: string, original: string | null): Issue | null {
    if (this.stopped || !key.trim()) return null;
    const action = original === null ? "original" : "reissue";
    const target = targetOf(paper);
    const body = JSON.stringify(paper.lines);
    const request = JSON.stringify([action, key]);
    const existing = this.requests.get(request);
    if (existing) {
      return targetOf(existing.issue) === target &&
        existing.issue.original === original &&
        existing.body === body
        ? existing.issue
        : null;
    }
    const events = this.records.get(target) ?? [];
    const first = events[0];
    if (original === null) {
      if (first) return null;
    } else if (
      !first ||
      first.id !== original ||
      this.requests.get(JSON.stringify(["original", first.key]))?.body !== body
    ) {
      return null;
    }
    const issue: Issue = Object.freeze({
      store: this.store,
      actor: this.actor,
      key,
      original,
      action,
      at: new Date().toISOString(),
      id: crypto.randomUUID(),
      orderId: paper.orderId,
      version: paper.version,
      copy: paper.copy,
      sequence: events.length + 1,
    });
    this.requests.set(request, { issue, body });
    events.push(issue);
    this.records.set(target, events);
    return issue;
  }

  stop() {
    this.stopped = true;
  }
}

const sessions = new WeakMap<Practice, PracticePrinter>();
export function printerFor(practice: Practice) {
  let printer = sessions.get(practice);
  if (!printer) {
    printer = new PracticePrinter("practice-store", "practice-operator");
    sessions.set(practice, printer);
  }
  return printer;
}
