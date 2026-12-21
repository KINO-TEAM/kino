import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { StrictMode, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { createApiClient } from "./shared/api/client";
import { ApiProvider } from "./shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "./shared/api/mock/server";
import { PracticeContext } from "./shared/practice";
import { SettingsProvider } from "./shared/settings";
import "./shared/styles/tokens.css";
import "./shared/styles/app.css";
import "./pos/workspace.css";
import "./pos/desktop.css";

function practice() {
  const mock = createMockServer({ latencyMs: 120 });
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev-mock-token",
    fetch: mock.fetch,
  });
  // 처음 열어도 매장처럼 보이게 예시 주문을 넣어 둔다(연습 모드 창에서 비울 수 있다).
  mock.loadDemoOrders();

  return (
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App initialScreen={location.hash === "#orders" ? "list" : "home"} />
      </PracticeContext.Provider>
    </ApiProvider>
  );
}
const local = new URLSearchParams(window.location.search).has("core");
const LocalSession = import.meta.env.DEV
  ? lazy(() => import("./shared/api/LocalSession").then((mod) => ({ default: mod.LocalSession })))
  : null;
createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <SettingsProvider>
      {local ? (
        LocalSession && location.hostname === "127.0.0.1" ? (
          <Suspense fallback={<p>로컬 연결 준비 중…</p>}>
            <LocalSession />
          </Suspense>
        ) : (
          <p>로컬 Core는 127.0.0.1 개발 서버에서만 열 수 있어요.</p>
        )
      ) : (
        practice()
      )}
    </SettingsProvider>
  </StrictMode>,
);
