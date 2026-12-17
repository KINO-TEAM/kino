import { useState } from "react";
import { MOCK_STORE_NAME } from "./shared/api/mock/server";
import { Logo } from "./shared/Logo";
import { OrderListScreen } from "./pos/OrderListScreen";
import { OrderScreen } from "./pos/OrderScreen";

type Screen = "order" | "list";

export function App() {
  const [screen, setScreen] = useState<Screen>("order");
  const [placed, setPlaced] = useState(0);

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar__brand">
          <span className="topbar__logo">
            <Logo height={22} />
            <span className="topbar__product">POS</span>
          </span>
          <span className="topbar__store">{MOCK_STORE_NAME}</span>
        </div>
        <nav className="topbar__nav" aria-label="화면">
          <button
            type="button"
            className={`nav-btn ${screen === "order" ? "nav-btn--on" : ""}`}
            aria-current={screen === "order" ? "page" : undefined}
            onClick={() => setScreen("order")}
          >
            주문 받기
          </button>
          <button
            type="button"
            className={`nav-btn ${screen === "list" ? "nav-btn--on" : ""}`}
            aria-current={screen === "list" ? "page" : undefined}
            onClick={() => setScreen("list")}
          >
            주문 목록
            {placed > 0 && <span className="nav-btn__count">{placed}</span>}
          </button>
        </nav>
        <span className="topbar__mode" title="실제 서버가 아니라 화면 확인용 가짜 데이터예요">
          연습 모드 · 새로고침하면 주문이 사라져요
        </span>
      </header>
      <main className="screen">
        {/* 주문 받기 화면은 목록을 보고 와도 장바구니가 남도록 숨기기만 한다. */}
        <div hidden={screen !== "order"} className="screen__pane">
          <OrderScreen onOrderPlaced={() => setPlaced((n) => n + 1)} />
        </div>
        {screen === "list" && (
          <div className="screen__pane">
            <OrderListScreen />
          </div>
        )}
      </main>
    </div>
  );
}
