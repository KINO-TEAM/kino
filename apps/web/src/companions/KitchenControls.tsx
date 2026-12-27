import { useRef, useState } from "react";
import type { Board, KitchenChannel } from "./kitchenChannel";

const moves = {
  start: "조리 시작",
  insert: "마지막 피자 투입",
  extend: "1분 연장",
  staff: "조리 완료",
};
type Move = keyof typeof moves;
function options(status: string): Move[] {
  switch (status) {
    case "waiting":
      return ["start"];
    case "cooking":
      return ["insert"];
    case "cooking_side":
    case "packing":
      return ["staff"];
    case "baking":
      return ["extend", "staff"];
    default:
      return [];
  }
}
type Props = { channel: KitchenChannel; row: Board["rows"][number] };
export function KitchenControls({ channel, row }: Props) {
  const [status, setStatus] = useState<"idle" | "busy" | "unknown" | "done" | "stale" | "denied">(
    "idle",
  );
  const pending = useRef<{ action: Move; key: string } | null>(null);
  const busy = useRef(false);
  if (
    channel.controls !== true ||
    channel.enabled !== true ||
    channel.logout.aborted ||
    channel.origin !== location.origin ||
    location.protocol !== "https:"
  )
    return null;
  async function submit(action: Move) {
    if (busy.current || channel.logout.aborted || !options(row.status).includes(action)) return;
    if (channel.expiresAt !== undefined && Date.now() >= channel.expiresAt) {
      channel.onDenied?.();
      return;
    }
    busy.current = true;
    setStatus("busy");
    const current = (pending.current ??= { action, key: crypto.randomUUID() });
    try {
      const result = await fetch(
        channel.origin + "/v1/stores/" + channel.store + "/kitchen/" + channel.epoch + "/" + row.id,
        {
          method: "POST",
          credentials: "same-origin",
          mode: "same-origin",
          redirect: "error",
          cache: "no-store",
          headers: { "Content-Type": "application/json", "Idempotency-Key": current.key },
          body: JSON.stringify({
            action: current.action,
            version: row.version,
            seconds: current.action === "extend" ? 60 : 0,
          }),
          signal: AbortSignal.any([channel.logout, AbortSignal.timeout(channel.timeoutMs)]),
        },
      );
      if (result.status === 401 || result.status === 403) channel.onDenied?.();
      setStatus(
        result.status === 204
          ? "done"
          : [401, 403].includes(result.status)
            ? "denied"
            : [409, 422].includes(result.status)
              ? "stale"
              : "unknown",
      );
    } catch {
      setStatus("unknown");
    } finally {
      busy.current = false;
    }
  }
  return (
    <div className="kitchen-controls">
      {status === "idle" &&
        options(row.status).map((action) => (
          <button type="button" key={action} onClick={() => void submit(action)}>
            {moves[action]}
          </button>
        ))}
      {status === "unknown" && pending.current && (
        <button type="button" onClick={() => void submit(pending.current!.action)}>
          같은 요청 다시 확인
        </button>
      )}
      <span role="status">
        {
          {
            idle: "",
            busy: "처리 중",
            unknown: "응답 미확인",
            done: "반영됨 · 목록 갱신 중",
            denied: "권한 확인 필요",
            stale: "변경된 주문을 다시 확인하세요",
          }[status]
        }
      </span>
    </div>
  );
}
