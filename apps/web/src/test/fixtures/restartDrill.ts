import type { TicketHint, WindowKey } from "../../pos/terminal";
import { terminalBus } from "./terminalBus";

const id = (n: number) => "00000000-0000-4000-8000-" + String(n).padStart(12, "0");
export function restartDrill(mode: "basic" | "five" | "delayed") {
  const bus = terminalBus(() => 0);
  const terminal = bus.bind(id(101), "practice");
  const other = bus.bind(id(102), "practice");
  const roles: WindowKey[] =
    mode === "basic" ? ["ledger"] : ["ledger", "queue", "editor:1", "editor:2", "editor:3"];
  const jobs = new Set<string>();
  const pending: Array<() => void> = [];
  const live: number[] = [];
  let processed = 0,
    discarded = 0,
    deliveries = 0,
    foreign = 0,
    resubscriptions = 0,
    generation = 0;
  const off = other.connect("ledger", () => {
    foreign++;
  });
  function open() {
    const epoch = ++generation;
    return roles.map((role) => {
      const detach = terminal.connect(role, (row: TicketHint) => {
        deliveries++;
        const handle = () => {
          if (epoch !== generation) {
            discarded++;
            return;
          }
          const key = JSON.stringify([terminal.store, row.id, row.version]);
          if (jobs.has(key)) return;
          jobs.add(key);
          processed++;
        };
        if (mode === "delayed") pending.push(handle);
        else handle();
      });
      if (epoch > 1) resubscriptions++;
      return detach;
    });
  }
  let close = open();
  for (let i = 1; i <= 100; i++) {
    const row = { id: id(i), version: 1 };
    terminal.publish(row);
    terminal.publish(row);
  }
  off();
  live.push(bus.count());
  // Simulate loss of renderer cleanup. Rebinding replaces each prior subscription.
  for (let restart = 0; restart < 2; restart++) {
    const stale = close;
    close = open();
    stale.forEach((stop) => stop());
    live.push(bus.count());
  }
  for (const finish of pending) finish();
  close.forEach((stop) => stop());
  live.push(bus.count());
  return {
    mode,
    live,
    resubscriptions,
    deliveries,
    processed,
    discarded,
    foreign,
    windows: { cpu: null, memory: null, latency: null, hours: null },
  };
}
