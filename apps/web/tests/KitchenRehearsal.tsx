// ADR-016 KDS-02. Test-only projection of the last signal per synthetic ticket.
// All symbols and notifications are injected in memory. No transport or new kitchen states.
import { formatTime } from "../src/shared/format";
import { ActionButton } from "@seed-design/react";
import { useEffect, useState } from "react";

export type Snapshot = {
  store: string;
  tickets: readonly { order: number; seq: number }[];
};
export type Notice = { store: string } & ({ online: false } | { online: true; id: string });
type Props = {
  store: string;
  source: {
    now: () => string;
    load: (store: string) => Promise<Snapshot>;
    subscribe: (notify: (hint: Notice) => void) => () => void;
  };
};

export function KitchenRehearsal(props: Props) {
  return <TicketList key={props.store} {...props} />;
}

function TicketList({ store, source }: Props) {
  const [updated, setUpdated] = useState<string>();
  const [tickets, setTickets] = useState<Snapshot["tickets"]>([]);
  const [connection, setConnection] = useState<"loading" | "stale" | "fresh">("loading");
  const [attempt, retry] = useState(0);

  useEffect(() => {
    let stopped = false;
    let revision = 0;
    let unsubscribe: (() => void) | undefined;
    const seen = new Set<string>();
    function detach() {
      stopped = true;
      const close = unsubscribe;
      unsubscribe = undefined;
      close?.();
    }
    function disconnect() {
      detach();
      setConnection("stale");
    }
    async function refresh() {
      const mine = ++revision;
      setConnection("loading");
      try {
        const snapshot = await source.load(store);
        if (stopped || mine !== revision) return;
        if (snapshot.store !== store) {
          disconnect();
          return;
        }
        setUpdated(formatTime(source.now()));
        setTickets(snapshot.tickets);
        setConnection("fresh");
      } catch {
        if (!stopped && mine === revision) disconnect();
      }
    }
    unsubscribe = source.subscribe((notice) => {
      if (stopped || notice.store !== store) return;
      if (!notice.online) {
        disconnect();
        return;
      }
      if (seen.has(notice.id)) return;
      seen.add(notice.id);
      void refresh();
    });
    if (!stopped) void refresh();
    else detach();
    return detach;
  }, [store, source, attempt]);

  return (
    <section aria-label="주방 티켓 예행">
      <h2>주방 티켓</h2>
      <p role="status">
        {connection === "stale"
          ? updated
            ? "연결 끊김 · 마지막 조회 " + updated
            : "연결 끊김"
          : connection === "loading"
            ? "조회 중"
            : "조회 완료"}
      </p>
      {connection === "stale" && (
        <ActionButton onClick={() => retry((n) => n + 1)}>다시 연결</ActionButton>
      )}
      {connection === "fresh" && !tickets.length && <p>표시할 티켓이 없습니다</p>}
      <ul>
        {tickets.map(({ order, seq }) => (
          <li key={order}>
            {order}번 · 순번 {seq}
          </li>
        ))}
      </ul>
    </section>
  );
}
