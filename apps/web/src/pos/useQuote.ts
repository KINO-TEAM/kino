import { useEffect, useState } from "react";
import { useApi } from "../shared/api/context";
import type { OrderCreateRequest, OrderQuote } from "../shared/api/types";

export type QuoteState =
  | { status: "idle" }
  | { status: "loading"; previous: OrderQuote | null }
  | { status: "ok"; quote: OrderQuote }
  | { status: "error"; error: unknown };

/** 요청이 바뀔 때마다 서버에 금액을 물어본다. 늦게 온 옛 응답은 버린다. */
export function useQuote(request: OrderCreateRequest | null): QuoteState {
  const api = useApi();
  const [state, setState] = useState<QuoteState>({ status: "idle" });
  const requestKey = request ? JSON.stringify(request) : "";

  useEffect(() => {
    if (!requestKey) {
      setState({ status: "idle" });
      return;
    }
    let current = true;
    setState((prev) => ({
      status: "loading",
      previous:
        prev.status === "ok" ? prev.quote : prev.status === "loading" ? prev.previous : null,
    }));
    api.quoteOrder(JSON.parse(requestKey) as OrderCreateRequest).then(
      (quote) => current && setState({ status: "ok", quote }),
      (error: unknown) => current && setState({ status: "error", error }),
    );
    return () => {
      current = false;
    };
  }, [api, requestKey]);

  return state;
}
