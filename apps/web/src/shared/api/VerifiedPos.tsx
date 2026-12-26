import { useEffect, useState } from "react";
import { App } from "../../App";
import { createDraftBook, type DraftDevice } from "../../pos/deviceDraft";
import { useApi } from "./context";
import type { StoreName } from "./local";

// Only mount after the identity and the store's order-read access were checked.
export function VerifiedPos({
  actor,
  epoch,
  store,
  externalHeader = false,
}: {
  actor: string;
  epoch: DraftDevice["epoch"];
  store: StoreName;
  externalHeader?: boolean;
}) {
  const api = useApi();
  const [loaded, setLoaded] = useState<{ api: typeof api; device: DraftDevice }>();
  const generation = epoch();
  const readyForSession =
    loaded?.api === api && loaded.device.book.actor === actor && loaded.device.epoch === epoch;
  useEffect(() => {
    if (readyForSession || generation === null) return;
    let current = true;
    const book = createDraftBook(api.storeId, actor);

    function ready(restored: DraftDevice["restored"], failed = false) {
      if (current && epoch() === generation)
        setLoaded({ api, device: { book, epoch, restored, failed } });
    }
    void book.list().then(
      (rows) => ready(rows),
      () => ready([], true),
    );
    return () => {
      current = false;
    };
  }, [api, actor, epoch, generation, readyForSession]);
  if (!readyForSession) return <p>보관 주문 확인 중…</p>;
  return <App localStore={store} externalHeader={externalHeader} device={loaded.device} />;
}
