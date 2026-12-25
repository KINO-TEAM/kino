import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { PizzaSetLinks } from "../src/shared/practice";
import pizzaSets from "../../../fixtures/seed/pizzanews-sets.json";
import { App } from "../src/App";
import { SettingsProvider } from "../src/shared/settings";
import { ApiProvider } from "../src/shared/api/context";
import { createApiClient, type ApiClient } from "../src/shared/api/client";
import "../src/shared/styles/tokens.css";
import "../src/shared/styles/app.css";
import "../src/pos/workspace.css";
import "../src/pos/desktop.css";
import "./style.css";

function Login() {
  const [api, setApi] = useState<ApiClient | null>(null);
  const [isPizzaNews, setPizzaNews] = useState(false);
  const [challenge, setChallenge] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function reset(msg = "") {
    setApi(null);
    setChallenge(false);
    setError(msg);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const f = e.currentTarget;
    const data = Object.fromEntries(new FormData(f));
    f.reset();
    setBusy(true);
    setError("");
    try {
      const response = await fetch(challenge ? "/verify" : "/login", {
        method: "POST",
        body: JSON.stringify(data),
      });
      if (!response.ok) {
        reset("로그인에 실패했어요. 계정 정보와 새 인증번호를 확인해 주세요.");
        return;
      }
      const result = await response.json();
      if (result.challenge) {
        setChallenge(true);
        return;
      }
      const client = createApiClient({
        local: true,
        storeId: result.store,
        baseUrl: "",
        token: "",
        fetch: async (url, init) => {
          const h = new Headers(init?.headers);
          h.delete("Authorization");
          const r = await fetch(url, {
            ...init,
            headers: h,
            cache: "no-store",
            redirect: "error",
            credentials: "omit",
          });
          if (r.status === 401) reset("로그인 시간이 끝났어요. 다시 로그인해 주세요.");
          return r;
        },
      });
      await client.listOrders({ limit: 1 });
      setPizzaNews(result.store === "00000000-0000-0000-0000-000000000001");
      setApi(client);
    } catch {
      await fetch("/logout", { method: "POST" }).catch(() => {});
      reset("매장 연결에 실패했어요. AWS 서버 연결을 확인해 주세요.");
    } finally {
      setBusy(false);
    }
  }
  if (api)
    return (
      <ApiProvider value={api}>
        <div className="aws-bar">
          <strong>서울 개발 서버 · {isPizzaNews ? "피자뉴스" : "기존 시험 매장"}</strong>
          <span>시험용 · 실제 고객 정보 입력 금지</span>
          <button
            onClick={async () => {
              try {
                await fetch("/logout", { method: "POST" });
              } finally {
                reset();
              }
            }}
          >
            로그아웃
          </button>
        </div>
        <PizzaSetLinks.Provider value={isPizzaNews ? pizzaSets : undefined}>
          <App localStore="A" externalHeader />
        </PizzaSetLinks.Provider>
      </ApiProvider>
    );
  return (
    <main className="aws-sign">
      <form onSubmit={submit} autoComplete="off">
        <b>KINO &nbsp; / &nbsp; POS</b>
        <h1>{challenge ? "2단계 인증" : "매장 로그인"}</h1>
        <p>
          {challenge
            ? "인증 앱에 표시된 6자리 번호를 입력하세요."
            : "AWS 서울 개발 서버 · 실제 고객 정보 입력 금지"}
        </p>
        {challenge ? (
          <label>
            인증번호
            <input
              name="otp"
              required
              inputMode="numeric"
              pattern="[0-9]{6}"
              maxLength={6}
              autoFocus
            />
          </label>
        ) : (
          <>
            <label>
              매장 이메일
              <input name="email" type="email" required autoFocus autoComplete="off" />
            </label>
            <label>
              비밀번호
              <input name="password" type="password" required autoComplete="off" />
            </label>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>
          {busy ? "확인 중…" : challenge ? "인증하고 매장 열기" : "로그인"}
        </button>
        {challenge && (
          <button type="button" disabled={busy} onClick={() => reset()}>
            다시 입력
          </button>
        )}
      </form>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(
  <SettingsProvider>
    <Login />
  </SettingsProvider>,
);
