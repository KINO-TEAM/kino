import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import { StrictMode } from "react";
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

// 지금은 가짜 백엔드(Mock)만 있다. 실제 Core API가 생기면 fetch를 window.fetch로,
// baseUrl·storeId·token을 실제 값으로 바꾼다(D06·access 모듈 결정 후).
const mock = createMockServer({ latencyMs: 120 });
const api = createApiClient({
  baseUrl: "",
  storeId: MOCK_STORE_ID,
  token: "dev-mock-token",
  fetch: mock.fetch,
});
// 처음 열어도 매장처럼 보이게 예시 주문을 넣어 둔다(연습 모드 창에서 비울 수 있다).
mock.loadDemoOrders();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <SettingsProvider>
          <App />
        </SettingsProvider>
      </PracticeContext.Provider>
    </ApiProvider>
  </StrictMode>,
);
