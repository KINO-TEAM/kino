import { useEffect, useState } from "react";
import { Screen } from "./Screen";
import { decode, seed, type State } from "./model";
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
export function KitchenRecovery({ store, epoch, source }: Props) {
  const [loaded, set] = useState<{ snapshot: Snapshot; source: Props["source"] } | null>(null);
  useEffect(() => {
    let sequence = 0,
      live = true,
      floor = 0,
      waiting = false;
    let last: State | undefined;
    function refresh(rev: number | null) {
      if (!live) return;
      if (rev !== null && (!Number.isSafeInteger(rev) || rev < floor || (waiting && rev === floor)))
        return;
      const token = ++sequence;
      set(null);
      waiting = rev !== null;
      if (rev === null) return;
      floor = rev;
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
          if (result.store !== store || state.epoch !== epoch || state.rev < floor) return;
          if (
            last?.orders.some(
              (old) =>
                (old.status === "cancelled" || old.status === "ready") &&
                byId.get(old.id)?.status !== old.status,
            )
          )
            return;
          floor = state.rev;
          last = state;
          set({ source, snapshot: { store, state, timer: result.timer } });
        })
        .catch(() => {})
        .finally(() => {
          if (token === sequence) waiting = false;
        });
    }
    const off = source.subscribe(refresh);
    if (sequence === 0) refresh(0);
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
