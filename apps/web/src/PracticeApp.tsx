import type { PracticeTerminal } from "./pos/terminal";
import { App } from "./App";
import { createApiClient } from "./shared/api/client";
import { ApiProvider } from "./shared/api/context";
import { createMockServer, MOCK_STORE_ID, MOCK_STORE_NAME } from "./shared/api/mock/server";
import { PracticeContext } from "./shared/practice";
export function createPracticeSession() {
  const mock = createMockServer({ latencyMs: 120 });
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev-mock-token",
    fetch: mock.fetch,
  });
  // 처음 열어도 매장처럼 보이게 예시 주문을 넣어 둔다(연습 모드 창에서 비울 수 있다).
  mock.loadDemoOrders();

  return { mock, api };
}

export function PracticeApp({
  session,
  terminal,
}: {
  terminal?: PracticeTerminal;
  session: ReturnType<typeof createPracticeSession>;
}) {
  const { mock, api } = session;
  return (
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App
          terminal={terminal}
          practiceName={MOCK_STORE_NAME}
          initialScreen={location.hash === "#orders" ? "list" : "home"}
        />
      </PracticeContext.Provider>
    </ApiProvider>
  );
}
