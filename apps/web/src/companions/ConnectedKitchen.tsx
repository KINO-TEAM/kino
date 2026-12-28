import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "../shared/styles/tokens.css";
import "./screen.css";
import "./ticket.css";
import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { connectKitchen, type Board, type KitchenChannel } from "./kitchenChannel";
import { formatTime } from "../shared/format";
import { KitchenControls } from "./KitchenControls";

export function mountKitchen(element: HTMLElement, channel: KitchenChannel) {
  const root = createRoot(element);
  root.render(<ConnectedKitchen channel={channel} />);
  return () => root.unmount();
}

const progress = new Map([
  ["accepted", "○ 접수"],
  ["waiting", "○ 제조 대기"],
  ["baking", "◐ 오븐 투입"],
  ["cooking_side", "◐ 사이드 조리 중"],
  ["packing", "◷ 포장 대기"],
  ["cooking", "◐ 조리 중"],
  ["cancelled", "× 취소"],
  ["ready", "✓ 조리 완료"],
]);

type Props = { channel: KitchenChannel | undefined; onConnection?: (connected: boolean) => void };
export function ConnectedKitchen({ channel, onConnection }: Props) {
  return (
    <BoardSession
      key={JSON.stringify([channel?.origin, channel?.store, channel?.epoch])}
      channel={channel}
      onConnection={onConnection}
    />
  );
}

function BoardSession({ channel, onConnection }: Props) {
  const confirmed = useRef(new Map<string, Board["rows"][number]>());
  const [snapshot, set] = useState<{ channel: KitchenChannel; board: Board } | null>(null);
  useEffect(() => {
    set(null);
    if (channel)
      return connectKitchen(
        channel,
        (board) => set(board && { channel, board }),
        confirmed.current,
      );
  }, [channel]);
  const board =
    channel && !channel.logout?.aborted && snapshot?.channel === channel ? snapshot.board : null;
  useEffect(() => {
    onConnection?.(!!board?.connected);
  }, [onConnection, board?.connected]);
  return (
    <main className="kds">
      <header>
        <h1>주방</h1>
        <p role="status">
          {board
            ? (board.connected ? "실시간 연결" : "연결 끊김 · 주기 조회") +
              " · 마지막 조회 " +
              formatTime(board.checked.toISOString())
            : "주방 상태 미확인"}
        </p>
      </header>
      {board?.rows.length === 0 && <p>주문 없음</p>}
      <section className="board" aria-label="주방 티켓">
        {board?.rows.map((row) => (
          <article key={row.id} className="ticket-sheet">
            <div className="ticket-line">
              <strong className="ticket-number">{row.number}번</strong>
              <strong className="ticket-state">{progress.get(row.status) ?? "상태 미확인"}</strong>
            </div>
            <span>
              {row.channel} · 개정 {row.version}
            </span>
            {channel && (
              <KitchenControls key={row.id + ":" + row.version} channel={channel} row={row} />
            )}
          </article>
        ))}
      </section>
    </main>
  );
}
