import type { PracticeTerminal, TicketHint } from "./terminal";
import type { WorkflowHistory } from "./workflowHistory";

// One coordinator per synthetic terminal. Only editor handles can change their own draft.
export function orderWindows(port: PracticeTerminal, history: WorkflowHistory) {
  const owners = new Map<string, string>();
  function editor(order: TicketHint | null = null) {
    const previous = order && owners.get(order.id);
    if (previous && history.owns(previous, port.store, port.device)) throw Error("existing owner");
    const workflow = history.create(order);
    if (!history.owns(workflow, port.store, port.device)) {
      history.close(workflow);
      throw Error("terminal mismatch");
    }
    let key = order?.id;
    if (key) owners.set(key, workflow);
    let closed = false;
    let saveSequence = 0;
    const active = () => !closed && history.current()?.workflow === workflow;
    return {
      focus: () => !closed && history.activate(workflow),
      edit() {
        if (!active()) return false;
        history.edit();
        return true;
      },
      save() {
        if (!active()) return;
        const sequence = ++saveSequence;
        const accept = history.beginSave();
        const valid = history.bindView(port.store, port.device);
        let pending = true;
        return (store: string, row: TicketHint) => {
          if (!pending || closed || !valid?.() || store !== port.store) return false;
          pending = false;
          if (sequence !== saveSequence) {
            // Refresh authorized views without rebinding the newer draft.
            if (!order || order.id === row.id) port.publish(row);
            return false;
          }
          const owner = owners.get(row.id);
          if (
            (owner && owner !== workflow && history.owns(owner, port.store, port.device)) ||
            !accept(row)
          )
            return false;
          key = row.id;
          owners.set(key, workflow);
          return port.publish(row);
        };
      },
      proposal(highlight: () => void) {
        if (!active()) return;
        const valid = history.beginHighlight();
        let pending = true;
        return () => {
          if (!pending || !active() || !valid()) return;
          pending = false;
          highlight();
        };
      },
      close() {
        if (closed) return;
        closed = true;
        history.close(workflow);
        if (key && owners.get(key) === workflow) owners.delete(key);
      },
    };
  }
  function observe(
    view: "ledger" | "queue",
    read: (store: string, id: string) => TicketHint | undefined,
    render: (row: TicketHint) => void,
  ) {
    const valid = history.bindView(port.store, port.device);
    if (!valid) return () => {};
    const rendered = new Map<string, number>();
    let subscribed = true;
    const disconnect = port.connect(view, (hint) => {
      if (!subscribed || !valid() || (rendered.get(hint.id) ?? 0) >= hint.version) return;
      const fresh = read(port.store, hint.id);
      // The read may revoke this session, or already include a newer notification.
      if (
        !subscribed ||
        !valid() ||
        fresh?.id !== hint.id ||
        !Number.isSafeInteger(fresh.version) ||
        fresh.version < hint.version ||
        (rendered.get(hint.id) ?? 0) >= fresh.version
      )
        return;
      rendered.set(fresh.id, fresh.version);
      render({ id: fresh.id, version: fresh.version });
    });
    return () => {
      subscribed = false;
      rendered.clear();
      disconnect();
    };
  }
  return { editor, observe };
}
