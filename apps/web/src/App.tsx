import { useEffect, useState } from "react";
import { MOCK_STORE_NAME } from "./shared/api/mock/server";
import { formatTime } from "./shared/format";
import { Logo } from "./shared/Logo";
import { useNow } from "./shared/useNow";
import { OrderListScreen } from "./pos/OrderListScreen";
import { OrderScreen } from "./pos/OrderScreen";

type Screen = "order" | "list";
type TextSize = "normal" | "large";

const TEXT_SIZE_KEY = "kino.pos.textSize";

function readTextSize(): TextSize {
  try {
    return window.localStorage.getItem(TEXT_SIZE_KEY) === "large" ? "large" : "normal";
  } catch {
    return "normal";
  }
}

export function App() {
  const [screen, setScreen] = useState<Screen>("order");
  const [placed, setPlaced] = useState(0);
  const [textSize, setTextSize] = useState<TextSize>(readTextSize);
  const now = useNow();

  // 글자 크기는 기기마다 다르게 쓴다(오케이포스식 설정). 기기에만 저장한다.
  useEffect(() => {
    document.documentElement.dataset.kinoText = textSize;
    try {
      window.localStorage.setItem(TEXT_SIZE_KEY, textSize);
    } catch {
      // 저장이 막힌 기기에서는 이번 화면에만 적용한다.
    }
  }, [textSize]);

  return (
    <div className="app">
      <header className="topbar">
        <span className="topbar__brand">
          <Logo height={18} />
          <span className="topbar__store">{MOCK_STORE_NAME}</span>
        </span>
        <nav className="topbar__nav" aria-label="화면">
          <button
            type="button"
            className="topnav"
            aria-current={screen === "order" ? "page" : undefined}
            onClick={() => setScreen("order")}
          >
            주문 받기
          </button>
          <button
            type="button"
            className="topnav"
            aria-current={screen === "list" ? "page" : undefined}
            onClick={() => setScreen("list")}
          >
            주문 현황
            {placed > 0 && <span className="topnav__count">{placed}</span>}
          </button>
        </nav>
        <span className="topbar__right">
          <span
            className="topbar__mode"
            title="실제 서버가 아니라 화면 확인용 가짜 데이터예요. 새로고침하면 주문이 사라져요."
          >
            연습 모드
          </span>
          <span className="textsize" role="group" aria-label="글자 크기">
            <button
              type="button"
              className="textsize__btn"
              aria-pressed={textSize === "normal"}
              aria-label="글자 보통"
              onClick={() => setTextSize("normal")}
            >
              가
            </button>
            <button
              type="button"
              className="textsize__btn textsize__btn--large"
              aria-pressed={textSize === "large"}
              aria-label="글자 크게"
              onClick={() => setTextSize("large")}
            >
              가
            </button>
          </span>
          <time className="topbar__clock" dateTime={now.toISOString()}>
            {formatTime(now.toISOString())}
          </time>
        </span>
      </header>
      <main className="screen">
        {/* 주문 받기 화면은 현황을 보고 와도 주문서가 남도록 숨기기만 한다. */}
        <div hidden={screen !== "order"} className="screen__pane">
          <OrderScreen
            pageSize={textSize === "large" ? 20 : 30}
            onOrderPlaced={() => setPlaced((n) => n + 1)}
          />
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
