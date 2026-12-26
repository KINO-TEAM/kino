import hours from "../../../../../fixtures/mvp/store-hours.json";
import { Rehearsal } from "../../pos/rehearsal/Rehearsal";
import { DemoQueue } from "../../pos/DemoQueue";
import { useState, type FormEvent } from "react";
import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
import { App } from "../../App";
import { ApiProvider } from "./context";
import { createApiClient, type ApiClient, type FetchLike } from "./client";
import "./local.css";
import "./demo.css";

export function demoApi(token: string, transport: FetchLike) {
  if (!token.trim()) throw new Error("데모 세션을 입력해 주세요.");
  return createApiClient({
    local: true,
    storeId: hours.shift.storeId,
    baseUrl: "http://127.0.0.1:8197",
    token: token.trim(),
    fetch: (url, init) =>
      transport(url, {
        ...init,
        mode: "cors",
        redirect: "error",
        credentials: "omit",
        cache: "no-store",
      }),
  });
}

const title = "피자뉴스 · Supabase 데모";
const warning = "실제 고객 정보 입력 금지";

export function DemoSession() {
  const [show, setShow] = useState(false);
  const [connected, setConnected] = useState<ApiClient | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const token = String(new FormData(form).get("demo-session") ?? "");
    form.reset();
    setAttempt((n) => n + 1);
    setShow(false);
    setBusy(true);
    setError(false);
    try {
      const api = demoApi(token, async (url, init) => {
        const response = await window.fetch(url, init);
        if (response.status === 401) {
          setConnected((current) => (current === api ? null : current));
        }
        return response;
      });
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
      <div className="demo-pos">
        <header>
          <strong>{title}</strong>
          <span>{warning}</span>
          <ActionButton variant="neutralWeak" onClick={() => setShow(true)}>
            업무 시연
          </ActionButton>
          <ActionButton variant="neutralWeak" onClick={() => setConnected(null)}>
            연결 종료
          </ActionButton>
        </header>
        <ApiProvider value={connected}>
          {show && <Rehearsal close={() => setShow(false)} />}
          <App
            localStore="A"
            initialScreen="list"
            demoQueue={(back, key, refresh) => (
              <DemoQueue back={back} refreshKey={key} refresh={refresh} />
            )}
            externalHeader
          />
        </ApiProvider>
      </div>
    );
  return (
    <main className="local-login">
      <form onSubmit={connect} autoComplete="off" method="post">
        <h1>{title}</h1>
        <p>매장 A · 합성 데이터만 사용 · {warning}</p>
        <label htmlFor="demo-session">데모 세션</label>
        <TextFieldRoot key={attempt}>
          <TextFieldInput
            id="demo-session"
            aria-label="데모 세션"
            type="password"
            name="demo-session"
            autoComplete="off"
            disabled={busy}
            required
          />
        </TextFieldRoot>
        <p>브라우저를 새로고침하거나 연결을 종료하면 세션을 다시 입력해야 해요.</p>
        {error && (
          <p role="alert">인증할 수 없어요. 데모 서버와 세션을 확인하고 다시 시도하세요.</p>
        )}
        <ActionButton type="submit" disabled={busy} variant="brandSolid">
          {busy ? "연결 확인 중…" : error ? "다시 시도" : "매장 열기"}
        </ActionButton>
        <a href="/">연습 모드로 이동</a>
      </form>
    </main>
  );
}
