import { useEffect, useState } from "react";
import { useApi } from "../shared/api/context";
import type { OrderEditItem, OrderEditQuote } from "../shared/api/types";

type Result = { key: string } & (
  { status: "ok"; quote: OrderEditQuote } | { status: "error"; error: unknown }
);

/** 기존 줄과 조정은 서버의 주문 스냅샷으로 계산한다. 이전 견적으로 저장할 수 없다. */
export function useOrderEditQuote(id: string, version: number, items: OrderEditItem[] | null) {
  const api = useApi();
  const [result, setResult] = useState<Result | null>(null);
  const key = items ? JSON.stringify([id, version, items]) : "";
  useEffect(() => {
    let active = true;
    setResult(null);
    if (items)
      api.quoteOrderEdit(id, version, items).then(
        (quote) => {
          if (active) setResult({ key, status: "ok", quote });
        },
        (error) => {
          if (active) setResult({ key, status: "error", error });
        },
      );
    return () => {
      active = false;
    };
  }, [api, id, version, items, key]);
  if (!key) return { status: "idle" } as const;
  return result?.key === key ? result : ({ status: "loading" } as const);
}
