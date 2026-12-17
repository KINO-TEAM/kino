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
import { CustomerDialog } from "./pos/CustomerDialog";
import { CustomerScreen } from "./pos/CustomerScreen";
import { OrderListScreen } from "./pos/OrderListScreen";
import { type Intake, OrderScreen } from "./pos/OrderScreen";

type Screen = "order" | "list" | "customers";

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
  const [open, setOpen] = useState(false);
  return (
    <PopoverRoot
      placement="bottom-end"
      gutter={6}
      open={open}
      onOpenChange={(next: boolean) => setOpen(next)}
    >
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
          {/* data-close가 붙은 버튼을 누르면 창을 닫는다(다른 창을 여는 동작). */}
          <PopoverBody
            className="window__body"
            onClick={(e) => {
              if ((e.target as HTMLElement).closest("[data-close]")) setOpen(false);
            }}
          >
            {children}
          </PopoverBody>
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
        <p className="muted">주문 없음</p>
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

function PracticeWindow({
  onChanged,
  onRing,
}: {
  onChanged: () => void;
  onRing: (phone: string) => void;
}) {
  const practice = usePractice();
  const [note, setNote] = useState("");
  if (!practice) return null;
  return (
    <MenuWindow label="연습 모드" title="연습 모드" width={340}>
      <p className="window__note">가짜 데이터 · 새로고침하면 처음으로</p>
      <div className="window__actions">
        <button
          type="button"
          className="wbtn wbtn--brand"
          data-close
          onClick={() => onRing(practice.demoIncomingCall())}
        >
          <Icon name="phone" size={16} /> 전화 울리기
        </button>
        <button
          type="button"
          className="wbtn"
          onClick={() => {
            const n = practice.loadDemoOrders();
            setNote(`예시 주문 ${n}건 추가`);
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
            setNote("전체 삭제됨");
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
  const [intake, setIntake] = useState<Intake | null>(null);
  const [ringing, setRinging] = useState<string | null>(null);
  const startOrder = (customer: Intake["customer"], reorder?: Intake["reorder"]) => {
    setIntake((prev) => ({ nonce: (prev?.nonce ?? 0) + 1, customer, reorder }));
    setScreen("order");
  };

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
          <button
            type="button"
            className="topnav"
            aria-current={screen === "customers" ? "page" : undefined}
            onClick={() => setScreen("customers")}
          >
            손님
          </button>
        </nav>
        <span className="topbar__right">
          <TodayWindow page={today} />
          <PracticeWindow onChanged={bump} onRing={setRinging} />
          <SettingsWindow />
          <time className="topbar__clock" dateTime={now.toISOString()}>
            {formatTime(now.toISOString())}
          </time>
        </span>
      </header>
      <main className="screen">
        {/* 주문 받기 화면은 현황을 보고 와도 주문서가 남도록 숨기기만 한다. */}
        <div hidden={screen !== "order"} className="screen__pane">
          <OrderScreen onOrderPlaced={bump} intake={intake} />
        </div>
        {screen === "list" && (
          <div className="screen__pane">
            <OrderListScreen refreshKey={dataVersion} onChanged={bump} />
          </div>
        )}
        {screen === "customers" && (
          <div className="screen__pane">
            <CustomerScreen refreshKey={dataVersion} onStartOrder={(c) => startOrder(c)} />
          </div>
        )}
      </main>
      {ringing && (
        <CustomerDialog
          key={ringing}
          incoming
          initialQuery={ringing}
          onClose={() => setRinging(null)}
          onPick={(c, reorder) => {
            setRinging(null);
            bump();
            startOrder(c, reorder);
          }}
        />
      )}
    </div>
  );
}
