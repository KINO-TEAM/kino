import { useState, type FormEvent } from "react";
import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
import { App } from "../../App";
import { ApiProvider } from "./context";
import { localApi, type StoreName } from "./local";
import type { ApiClient } from "./client";
import "./local.css";

export function LocalSession() {
  const [store, setStore] = useState<StoreName>("A");
  const [connected, setConnected] = useState<ApiClient | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const token = String(new FormData(form).get("token") ?? "");
    form.reset();
    setBusy(true);
    setError(false);
    try {
      const api = localApi(store, token, window.fetch.bind(window));
      await api.listOrders({ limit: 1 });
      setConnected(api);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  if (connected)
    return (
      <ApiProvider value={connected}>
        <App localStore={store} />
      </ApiProvider>
    );
  return (
    <main className="local-login">
      <form onSubmit={connect} autoComplete="off">
        <span className="muted">KINO · 로컬 Core</span>
        <h1>개발용 매장 연결</h1>
        <p>로컬 개발 DB에 메뉴와 포장 주문이 저장돼요. 실제 고객 정보는 입력하지 마세요.</p>
        <div className="local-stores" role="group" aria-label="개발용 매장">
          {(["A", "B"] as const).map((id) => (
            <ActionButton
              key={id}
              type="button"
              disabled={busy}
              variant={store === id ? "brandSolid" : "neutralWeak"}
              aria-pressed={store === id}
              onClick={() => {
                setStore(id);
                setError(false);
              }}
            >
              매장 {id}
            </ActionButton>
          ))}
        </div>
        <label htmlFor="local-token">개발용 토큰</label>
        <TextFieldRoot>
          <TextFieldInput
            id="local-token"
            type="password"
            name="token"
            autoComplete="off"
            disabled={busy}
            required
          />
        </TextFieldRoot>
        <p className="muted">
          터미널에서 <code>./kino token {store === "A" ? "owner" : "other-owner"}</code> 실행 후
          붙여 넣으세요.
        </p>
        {error && <p role="alert">연결할 수 없어요. 로컬 서버와 매장별 토큰을 확인해 주세요.</p>}
        <ActionButton type="submit" disabled={busy} variant="brandSolid">
          {busy ? "연결 확인 중…" : "매장 열기"}
        </ActionButton>
        <a href="/">연습 모드로 돌아가기</a>
      </form>
    </main>
  );
}
