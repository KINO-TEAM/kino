import { useEffect, useRef, useState } from "react";
import { Screen } from "./Screen";
import { ConnectedKitchen } from "./ConnectedKitchen";
import type { KitchenChannel } from "./kitchenChannel";
import { decode, follows, seed, type State } from "./model";
import { practice } from "./store";

export type Snapshot = { store: string; state: State; timer: "running" | "elapsed" | "staff" };
type Props = {
  store: string;
  epoch: string;
  source: {
    subscribe: (fn: (rev: number | null) => void) => () => void;
    read: () => Promise<Snapshot>;
  };
};
export function KitchenRecovery(props: Props | { channel: KitchenChannel | undefined }) {
  if ("channel" in props) return <ConnectedKitchen channel={props.channel} />;
  return <RecoverySession key={JSON.stringify([props.store, props.epoch])} {...props} />;
}

function RecoverySession({ store, epoch, source }: Props) {
  // Replacing a transport must not reset the store/session high water mark.
  const progress = useRef<{ hint: number; last?: Snapshot }>({ hint: 0 });
  const [loaded, set] = useState<{ snapshot: Snapshot; source: Props["source"] } | null>(null);
  useEffect(() => {
    let sequence = 0,
      live = true,
      waiting = false;
    const cursor = progress.current;
    function refresh(rev: number | null) {
      if (!live) return;
      if (
        rev !== null &&
        (!Number.isSafeInteger(rev) ||
          rev < (cursor.last?.state.rev ?? 0) ||
          (waiting && rev <= cursor.hint))
      )
        return;
      const token = ++sequence;
      set(null);
      waiting = rev !== null;
      if (rev === null) return;
      cursor.hint = rev;
      void source
        .read()
        .then((result) => {
          if (!live || token !== sequence) return;
          const expected = seed(0, epoch).orders;
          const byId = new Map(result.state.orders.map((row) => [row.id, row]));
          if (result.state.orders.length !== expected.length || byId.size !== expected.length)
            return;
          const state = decode(
            JSON.stringify({ ...result.state, orders: expected.map((row) => byId.get(row.id)) }),
          );
          if (result.store !== store || state.epoch !== epoch || state.rev < rev) return;
          const last = cursor.last;
          const timer = result.timer;
          if (timer !== "running" && timer !== "elapsed" && timer !== "staff") return;
          if (
            last &&
            (!follows(last.state, state) ||
              (last.timer === "staff" && timer !== "staff") ||
              (last.state.rev === state.rev && last.timer === "elapsed" && timer === "running"))
          )
            return;
          cursor.hint = state.rev;
          cursor.last = { store, state, timer };
          set({ source, snapshot: cursor.last });
        })
        .catch(() => {})
        .finally(() => {
          if (live && token === sequence) {
            waiting = false;
            // An unconfirmed hint cannot permanently raise the recovery floor.
            cursor.hint = cursor.last?.state.rev ?? 0;
          }
        });
    }
    cursor.hint = cursor.last?.state.rev ?? 0;
    const off = source.subscribe(refresh);
    if (sequence === 0) refresh(cursor.hint);
    return () => {
      live = false;
      off();
    };
  }, [store, epoch, source]);
  const data = loaded?.snapshot;
  if (!data || loaded?.source !== source || data.store !== store || data.state.epoch !== epoch)
    return <p role="status">주방 상태 미확인</p>;
  return (
    <>
      <p role="status">
        {data.timer === "elapsed"
          ? "타이머 만료 · 직원 확인 대기"
          : data.timer === "staff"
            ? "직원 완료"
            : "타이머 진행 중"}
      </p>
      <Screen kitchen port={practice} mirror={data.state} />
    </>
  );
}
