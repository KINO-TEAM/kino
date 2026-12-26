import { useEffect, useState } from "react";
import { ActionButton } from "@seed-design/react";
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
  const [loaded, setLoaded] = useState<{
    api: typeof api;
    device: DraftDevice;
    generation: number | null;
  }>();
  const [acknowledged, acknowledge] = useState<DraftDevice>();
  const generation = epoch();
  const readyForSession =
    loaded?.api === api &&
    loaded.device.book.actor === actor &&
    loaded.device.epoch === epoch &&
    (!loaded.device.failed || loaded.generation === generation);
  useEffect(() => {
    if (readyForSession || generation === null) return;
    let current = true;
    const book = createDraftBook(api.storeId, actor);

    function ready(restored: DraftDevice["restored"], failed = false) {
      if (current && epoch() === generation)
        setLoaded({ api, generation, device: { book, epoch, restored, failed } });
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
  if (loaded.device.book.corrupt() && acknowledged !== loaded.device)
    return (
      <main className="local-login">
        <div role="alert">
          초안을 읽지 못해 파일을 격리했어요. 새 주문을 입력하기 전에 주문 장부에서 접수 여부를
          대조하세요.
          <ActionButton onClick={() => acknowledge(loaded.device)}>장부 열기</ActionButton>
        </div>
      </main>
    );
  return <App localStore={store} externalHeader={externalHeader} device={loaded.device} />;
}
