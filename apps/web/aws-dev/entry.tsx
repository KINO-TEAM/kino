import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { ActionButton, TextFieldInput, TextFieldRoot } from "@seed-design/react";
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
          <ActionButton
            type="button"
            variant="neutralWeak"
            onClick={async () => {
              try {
                await fetch("/logout", { method: "POST" });
              } finally {
                reset();
              }
            }}
          >
            로그아웃
          </ActionButton>
        </div>
        <PizzaSetLinks.Provider value={isPizzaNews ? pizzaSets : undefined}>
          <App localStore="A" externalHeader />
        </PizzaSetLinks.Provider>
      </ApiProvider>
    );
  return (
    <main className="aws-sign">
      <form onSubmit={submit} autoComplete="off">
        <strong>KINO · 서울 개발 서버</strong>
        <h1>{challenge ? "2단계 인증" : "매장 로그인"}</h1>
        {challenge ? (
          <div>
            <label htmlFor="otp">인증번호</label>
            <TextFieldRoot>
              <TextFieldInput
                id="otp"
                name="otp"
                type="text"
                required
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                autoFocus
                disabled={busy}
              />
            </TextFieldRoot>
          </div>
        ) : (
          <>
            <div>
              <label htmlFor="email">매장 이메일</label>
              <TextFieldRoot>
                <TextFieldInput
                  id="email"
                  name="email"
                  type="email"
                  required
                  autoFocus
                  autoComplete="off"
                  disabled={busy}
                />
              </TextFieldRoot>
            </div>
            <div>
              <label htmlFor="password">비밀번호</label>
              <TextFieldRoot>
                <TextFieldInput
                  id="password"
                  name="password"
                  type="password"
                  required
                  autoComplete="off"
                  disabled={busy}
                />
              </TextFieldRoot>
            </div>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <ActionButton type="submit" variant="brandSolid" disabled={busy}>
          {busy ? "확인 중…" : challenge ? "인증하고 매장 열기" : "로그인"}
        </ActionButton>
        {challenge && (
          <ActionButton type="button" variant="neutralWeak" disabled={busy} onClick={() => reset()}>
            다시 입력
          </ActionButton>
        )}
        <span className="muted">시험용 · 실제 고객 정보 입력 금지</span>
      </form>
    </main>
  );
}
createRoot(document.getElementById("root")!).render(
  <SettingsProvider>
    <Login />
  </SettingsProvider>,
);
