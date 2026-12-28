import { ActionButton } from "@seed-design/react";
import { useSyncExternalStore } from "react";
import type { Connection } from "../shared/api/connection";
import "./connection.css";

const empty = () => undefined;
const noop = () => empty;
export function useConnection(connection?: Connection) {
  return useSyncExternalStore(connection?.subscribe ?? noop, connection?.snapshot ?? empty);
}
export function ConnectionStatus({
  connection,
  onRefresh,
}: {
  connection: Connection;
  onRefresh: () => void;
}) {
  const state = useConnection(connection);
  if (!state || state.status === "online") return null;
  if (state.status === "expired") return <div role="alert">세션 종료 · 다시 로그인하세요.</div>;
  return (
    <div className="pos-connection" role="status">
      <span>
        서버 연결 끊김 ·{" "}
        {state.menu
          ? "마지막 메뉴 " + new Date(state.menu.updatedAt).toLocaleString("ko-KR")
          : "저장된 메뉴 없음"}{" "}
        · 초안만 편집 가능
      </span>
      <ActionButton
        variant="neutralWeak"
        disabled={state.status === "checking"}
        onClick={async () => {
          await connection.refresh();
          if (connection.snapshot().status === "online") onRefresh();
        }}
      >
        {state.status === "checking" ? "확인 중…" : "다시 연결"}
      </ActionButton>
    </div>
  );
}
