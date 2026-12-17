import {
  PopoverBody,
  PopoverContent,
  PopoverHeader,
  PopoverPositioner,
  PopoverRoot,
  PopoverTitle,
  PopoverTrigger,
} from "@seed-design/react";
import { type ReactNode, useEffect, useState } from "react";
import { useApi } from "./shared/api/context";
import { MOCK_STORE_NAME } from "./shared/api/mock/server";
import type { OrderPage } from "./shared/api/types";
import { ChannelBars, HourColumns } from "./shared/charts";
import { formatBusinessDate, formatTime, formatWon } from "./shared/format";
import { Logo } from "./shared/Logo";
import { usePractice } from "./shared/practice";
import { type Settings, useSettings } from "./shared/settings";
import { Icon } from "./shared/ui";
import { useNow } from "./shared/useNow";
import { OrderListScreen } from "./pos/OrderListScreen";
import { OrderScreen } from "./pos/OrderScreen";

type Screen = "order" | "list";

/** 위 막대의 메뉴 하나. 누르면 그 아래에 작은 창이 뜬다(SEED Popover). */
function MenuWindow({
  label,
  icon,
  title,
  width = 360,
  children,
}: {
  label: ReactNode;
  icon?: ReactNode;
  title: string;
  width?: number;
  children: ReactNode;
}) {
  return (
    <PopoverRoot placement="bottom-end" gutter={6}>
      <PopoverTrigger asChild>
        <button type="button" className="topmenu">
          {icon}
          {label}
          <Icon name="down" size={16} />
        </button>
      </PopoverTrigger>
      <PopoverPositioner>
        <PopoverContent className="window" style={{ width }}>
          <PopoverHeader className="window__head">
            <PopoverTitle className="window__title">{title}</PopoverTitle>
          </PopoverHeader>
          <PopoverBody className="window__body">{children}</PopoverBody>
        </PopoverContent>
      </PopoverPositioner>
    </PopoverRoot>
  );
}

function Choice<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div className="choice">
      <span className="choice__label">{label}</span>
      <span className="choice__group" role="group" aria-label={label}>
        {options.map((o) => (
          <button
            key={String(o.value)}
            type="button"
            className="choice__btn"
            aria-pressed={o.value === value}
            onClick={() => onChange(o.value)}
          >
            {o.label}
          </button>
        ))}
      </span>
    </div>
  );
}

function SettingsWindow() {
  const [settings, update] = useSettings();
  const set =
    <K extends keyof Settings>(key: K) =>
    (value: Settings[K]) =>
      update({ [key]: value } as Partial<Settings>);
  return (
    <MenuWindow label="설정" icon={<Icon name="gear" size={18} />} title="화면 설정" width={380}>
      <Choice
        label="글자 크기"
        value={settings.textSize}
        options={[
          { value: "normal", label: "보통" },
          { value: "large", label: "크게" },
          { value: "xlarge", label: "아주 크게" },
        ]}
        onChange={set("textSize")}
      />
      <Choice
        label="메뉴 칸 (최대 열)"
        value={settings.tileCols}
        options={[
          { value: 4, label: "4열" },
          { value: 5, label: "5열" },
          { value: 6, label: "6열" },
        ]}
        onChange={set("tileCols")}
      />
      <Choice
        label="화면 밝기"
        value={settings.theme}
        options={[
          { value: "light", label: "밝게" },
          { value: "dark", label: "어둡게" },
        ]}
        onChange={set("theme")}
      />
      <Choice
        label="품절 메뉴"
        value={settings.hideSoldOut ? "hide" : "show"}
        options={[
          { value: "show", label: "보이기" },
          { value: "hide", label: "숨기기" },
        ]}
        onChange={(v) => update({ hideSoldOut: v === "hide" })}
      />
      <p className="window__note">이 기기에만 저장돼요. 창이 좁으면 메뉴 칸 수를 알아서 줄여요.</p>
    </MenuWindow>
  );
}

function TodayWindow({ page }: { page: OrderPage | null }) {
  const s = page?.summary;
  return (
    <MenuWindow
      label={
        <span className="topmenu__today">
          오늘 <strong className="num">{s ? formatWon(s.total) : "—"}</strong>
          <span className="topmenu__sub num">{s ? `${s.order_count}건` : ""}</span>
        </span>
      }
      title={page ? `${formatBusinessDate(page.business_date)} 영업일 매출` : "오늘 매출"}
      width={420}
    >
      {!s ? (
        <p className="muted">불러오는 중…</p>
      ) : s.order_count === 0 ? (
        <p className="muted">아직 주문이 없어요.</p>
      ) : (
        <>
          <div className="today__head">
            <span className="today__total num">{formatWon(s.total)}</span>
            <span className="today__count num">{s.order_count}건</span>
          </div>
          <h3 className="window__sub">채널별</h3>
          <ChannelBars rows={s.by_channel} />
          <h3 className="window__sub">시간대별</h3>
          <HourColumns rows={s.by_hour} />
        </>
      )}
    </MenuWindow>
  );
}

function PracticeWindow({ onChanged }: { onChanged: () => void }) {
  const practice = usePractice();
  const [note, setNote] = useState("");
  if (!practice) return null;
  return (
    <MenuWindow label="연습 모드" title="연습 모드" width={340}>
      <p className="window__note">
        실제 서버가 아니라 화면 확인용 가짜 데이터예요. 새로고침하면 처음 예시 주문으로 돌아가요.
      </p>
      <div className="window__actions">
        <button
          type="button"
          className="wbtn"
          onClick={() => {
            const n = practice.loadDemoOrders();
            setNote(`예시 주문 ${n}건을 넣었어요.`);
            onChanged();
          }}
        >
          예시 주문 넣기
        </button>
        <button
          type="button"
          className="wbtn wbtn--danger"
          onClick={() => {
            practice.clearOrders();
            setNote("주문을 모두 비웠어요.");
            onChanged();
          }}
        >
          주문 모두 비우기
        </button>
      </div>
      {note && (
        <p className="window__note" role="status">
          {note}
        </p>
      )}
    </MenuWindow>
  );
}

export function App() {
  const api = useApi();
  const [screen, setScreen] = useState<Screen>("order");
  const [dataVersion, setDataVersion] = useState(0);
  const [today, setToday] = useState<OrderPage | null>(null);
  const now = useNow();
  const bump = () => setDataVersion((n) => n + 1);

  // 위 막대의 "오늘" 숫자와 오늘 매출 창. 서버 summary만 쓴다.
  useEffect(() => {
    let current = true;
    api.listOrders().then(
      (page) => current && setToday(page),
      () => {},
    );
    return () => {
      current = false;
    };
  }, [api, dataVersion]);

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
            {today && today.summary.order_count > 0 && (
              <span className="topnav__count">{today.summary.order_count}</span>
            )}
          </button>
        </nav>
        <span className="topbar__right">
          <TodayWindow page={today} />
          <PracticeWindow onChanged={bump} />
          <SettingsWindow />
          <time className="topbar__clock" dateTime={now.toISOString()}>
            {formatTime(now.toISOString())}
          </time>
        </span>
      </header>
      <main className="screen">
        {/* 주문 받기 화면은 현황을 보고 와도 주문서가 남도록 숨기기만 한다. */}
        <div hidden={screen !== "order"} className="screen__pane">
          <OrderScreen onOrderPlaced={bump} />
        </div>
        {screen === "list" && (
          <div className="screen__pane">
            <OrderListScreen refreshKey={dataVersion} />
          </div>
        )}
      </main>
    </div>
  );
}
