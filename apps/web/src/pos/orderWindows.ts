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
        const accept = history.beginSave();
        let pending = true;
        return (store: string, row: TicketHint) => {
          if (!pending || closed || store !== port.store) return false;
          pending = false;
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
    return port.connect(view, (hint) => {
      const fresh = read(port.store, hint.id);
      if (fresh?.id === hint.id && fresh.version === hint.version)
        render({ id: fresh.id, version: fresh.version });
    });
  }
  return { editor, observe };
}
