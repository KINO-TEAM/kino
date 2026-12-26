import type { PracticeTerminal, TicketHint, WindowKey } from "../../pos/terminal";
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
type Event = TicketHint & { readonly at: number };
type Link = { store: string; receive: (event: Event) => void; seen: Map<string, number> };

export function terminalBus(clock: () => number) {
  const windows = new Map<string, Link>();
  const stores = new Map<string, Map<string, Event>>();
  function deliver(key: string, link: Link, event: Event) {
    if (windows.get(key) !== link || (link.seen.get(event.id) ?? 0) >= event.version) return;
    link.seen.set(event.id, event.version);
    try {
      link.receive(event);
    } catch {
      if (windows.get(key) === link) windows.delete(key);
    }
  }
  function bind(store: string, device: string): PracticeTerminal {
    if (!uuid.test(store) || !device) throw Error("invalid synthetic terminal");
    const tickets = stores.get(store) ?? new Map<string, Event>();
    stores.set(store, tickets);
    return Object.freeze({
      store,
      device,
      connect(window: WindowKey, receive: Link["receive"]) {
        const key = JSON.stringify([store, device, window]);
        const link = { store, receive, seen: new Map<string, number>() };
        windows.set(key, link);
        for (const event of [...tickets.values()]) deliver(key, link, event);
        return () => {
          if (windows.get(key) === link) windows.delete(key);
        };
      },
      publish(hint: TicketHint) {
        if (
          !hint ||
          Object.keys(hint).length !== 2 ||
          typeof hint.id !== "string" ||
          !uuid.test(hint.id) ||
          !Number.isSafeInteger(hint.version) ||
          hint.version < 1
        )
          return false;
        if ((tickets.get(hint.id)?.version ?? 0) >= hint.version) return false;
        const event = Object.freeze({ id: hint.id, version: hint.version, at: clock() });
        tickets.set(hint.id, event);
        for (const [key, link] of [...windows]) if (link.store === store) deliver(key, link, event);
        return true;
      },
    });
  }
  return { bind, count: () => windows.size };
}
