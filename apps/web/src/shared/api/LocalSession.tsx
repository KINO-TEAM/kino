import { useEffect, useState, type FormEvent } from "react";
import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
import { VerifiedPos } from "./VerifiedPos";
import { uuid } from "../../pos/deviceDraft";
import { ApiProvider } from "./context";
import { localApi, type StoreName } from "./local";
import type { ApiClient } from "./client";
import "./local.css";

export function LocalSession() {
  const [store, setStore] = useState<StoreName>("A");
  const [connected, setConnected] = useState<{
    api: ApiClient;
    actor: string;
    expires: number;
    epoch: () => number | null;
  } | null>(null);
  useEffect(() => {
    if (!connected) return;
    const check = () => {
      if (connected.epoch() === null) setConnected(null);
    };
    const timer = window.setTimeout(check, Math.max(0, connected.expires - Date.now()));
    window.addEventListener("focus", check);
    document.addEventListener("visibilitychange", check);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("focus", check);
      document.removeEventListener("visibilitychange", check);
    };
  }, [connected]);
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
      let valid = true;
      const api = localApi(store, token, async (url, init) => {
        const response = await window.fetch(url, init);
        if (
          response.status === 401 ||
          ([403, 404].includes(response.status) && /\/orders(?:\?|\/recover)/.test(url))
        ) {
          valid = false;
          setConnected((current) => (current?.api === api ? null : current));
        }
        return response;
      });
      // Local Core validates this exact bearer and store before we use its subject.
      await api.listOrders({ limit: 1 });
      const payload = token.trim().split(".")[1]!;
      const { sub, exp, iss, aud } = JSON.parse(
        atob(payload.replaceAll("-", "+").replaceAll("_", "/")),
      );
      if (
        !valid ||
        !uuid(sub) ||
        iss !== "kino-dev" ||
        aud !== "kino-core-api" ||
        !Number.isFinite(exp) ||
        exp * 1000 <= Date.now()
      )
        throw Error("identity");
      const expires = exp * 1000;
      setConnected({
        api,
        actor: sub,
        expires,
        epoch: () => (valid && Date.now() < expires ? 0 : null),
      });
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  if (connected)
    return (
      <ApiProvider value={connected.api}>
        <VerifiedPos actor={connected.actor} store={store} epoch={connected.epoch} />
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
            aria-label="개발용 토큰"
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
