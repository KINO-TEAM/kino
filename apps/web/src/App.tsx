import { ConnectionStatus, useConnection } from "./pos/ConnectionStatus";
import { useClosingSession, locked } from "./pos/closingAccess";
import type { PracticeTerminal } from "./pos/terminal";
import { ClosingDialog } from "./pos/ClosingPreview";
import { Reservations, type Reservation } from "./pos/reservations/Reservations";
import {
  PopoverBody,
  PopoverContent,
  PopoverHeader,
  PopoverPositioner,
  PopoverRoot,
  PopoverTitle,
  PopoverTrigger,
} from "@seed-design/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useApi } from "./shared/api/context";
import type { DraftDevice, SavedDraft } from "./pos/deviceDraft";
import type { Order, OrderPage } from "./shared/api/types";
import { ChannelBars, HourColumns } from "./shared/charts";
import { formatBusinessDate, formatTime, formatWon, FULFILLMENT_LABEL } from "./shared/format";
import { Logo } from "./shared/Logo";
import { usePractice } from "./shared/practice";
import { characters, type Settings, useSettings } from "./shared/settings";
import { Icon } from "./shared/ui";
import { useNow } from "./shared/useNow";
import { PhoneWindow, useCalls } from "./pos/phone/PhoneWindow";
import { CustomerDialog } from "./pos/CustomerDialog";
import { CustomerScreen } from "./pos/CustomerScreen";
import { OpeningStock } from "./pos/OpeningStock";
import { MenuAdminScreen } from "./pos/MenuAdminScreen";
import type { OrderFocus } from "./pos/assistantFocus";
import { KinoDock } from "./pos/KinoDock";
import { OrderListScreen, type Filter } from "./pos/OrderListScreen";
import { type Intake, OrderScreen } from "./pos/OrderScreen";

import { OrderWindow } from "./pos/OrderWindow";
import { WorkHome, Tile } from "./pos/WorkHome";

type Screen = "home" | "kitchen" | "list" | "customers" | "menus";

/** 위 막대의 메뉴 하나. 누르면 그 아래에 작은 창이 뜬다(SEED Popover). */
function MenuWindow({
  label,
  icon,
  title,
  width = 360,
  tile,
  children,
}: {
  label: ReactNode;
  icon?: ReactNode;
  title: string;
  width?: number;
  tile?: ReactNode;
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
        <button type="button" className={tile ? "task-popup" : "topmenu"}>
          {tile ?? (
            <>
              {icon}
              {label}
              <Icon name="down" size={16} />
            </>
          )}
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

function SettingsWindow({ tile }: { tile?: ReactNode }) {
  const [settings, update] = useSettings();
  const set =
    <K extends keyof Settings>(key: K) =>
    (value: Settings[K]) =>
      update({ [key]: value } as Partial<Settings>);
  return (
    <MenuWindow
      tile={tile}
      label="설정"
      icon={<Icon name="gear" size={18} />}
      title="화면 설정"
      width={380}
    >
      <section className="character-settings">
        <h3>비서 캐릭터</h3>
        <div role="group" aria-label="캐릭터 선택" className="buddy-options">
          {characters.map((c) => (
            <button
              key={c.id}
              type="button"
              aria-label={c.name}
              aria-pressed={c.id === settings.character}
              onClick={() => {
                update({ character: c.id });
              }}
            >
              <img src={`/buddies/kino-${c.id}.png`} alt="" />
              {c.name}
              {c.id === "pizza" && <small>기본</small>}
              {c.id === settings.character && <Icon name="check" size={18} />}
            </button>
          ))}
        </div>
      </section>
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

function TodayWindow({ page, tile }: { page: OrderPage | null | undefined; tile?: ReactNode }) {
  const api = useApi();
  const practice = usePractice();
  const [closing, setClosing] = useState(false);
  const available = !!practice && !api.local;
  const s = locked(useClosingSession(), api.storeId) ? undefined : page?.summary;
  return (
    <>
      <MenuWindow
        tile={tile}
        label={
          <span className="topmenu__today" data-kino-target="sales">
            오늘 <strong className="num">{s ? formatWon(s.total) : "—"}</strong>
            <span className="topmenu__sub num">{s ? `${s.order_count}건` : ""}</span>
          </span>
        }
        title={page ? `${formatBusinessDate(page.business_date)} 영업일 매출` : "오늘 매출"}
        width={420}
      >
        {available && (
          <button type="button" className="wbtn" data-close onClick={() => setClosing(true)}>
            마감 비교 연습
          </button>
        )}
        {!s ? (
          <p className="muted">
            {page === undefined
              ? "오늘 주문 조회에 실패했어요. 장부에서 새로고침해 주세요."
              : "불러오는 중…"}
          </p>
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
      {available && closing && <ClosingDialog api={api} close={() => setClosing(false)} />}
    </>
  );
}

function PracticeWindow({
  onClear,
  onChanged,
  onRing,
}: {
  onChanged: () => void;
  onClear: () => void;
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
            onClear();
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

type Sheet = {
  restored?: SavedDraft;
  reservation?: Reservation;
  date?: string;
  converting?: boolean;
  id: number;
  intake: Intake | null;
  label: string;
};

export function App(props: Parameters<typeof PosApp>[0] = {}) {
  const api = useApi();
  return <PosApp key={api.connection?.key} {...props} />;
}

function PosApp({
  device,
  terminal,
  practiceName,
  localStore,
  demoQueue,
  externalHeader = false,
  initialScreen = "list",
}: {
  device?: DraftDevice;
  terminal?: PracticeTerminal;
  demoQueue?: (back: () => void, refreshKey: number, refresh: () => void) => ReactNode;
  externalHeader?: boolean;
  practiceName?: string;
  localStore?: "A" | "B";
  initialScreen?: "home" | "list";
} = {}) {
  const api = useApi();
  const [view, setView] = useState<{ filter: Filter; key: number; original?: Order }>({
    filter: "all",
    key: 0,
  });
  const [screen, setScreen] = useState<Screen>(initialScreen);
  const [dataVersion, setDataVersion] = useState(0);
  const [menuVersion, setMenuVersion] = useState(0);
  const connection = useConnection(api.connection);
  useEffect(() => {
    if (api.connection?.snapshot().status === "online") void api.connection.refresh();
  }, [api, menuVersion]);
  const [loadedPage, setToday] = useState<{
    api: typeof api;
    scope: string;
    page: OrderPage | undefined;
  } | null>(null);
  const session = useClosingSession();
  const blocked = locked(session, api.storeId);
  const scope = JSON.stringify([api.storeId, session?.actor, session?.epoch]);
  const today =
    blocked || loadedPage?.api !== api || loadedPage.scope !== scope ? null : loadedPage.page;
  const reason =
    session?.store !== api.storeId || session.status === "revoked"
      ? "세션 종료"
      : session.status === "expired"
        ? "세션 만료"
        : "추가 확인 대기";
  const now = useNow();
  const bump = () => setDataVersion((n) => n + 1);
  const demo = !!demoQueue;
  useEffect(() => {
    if (!demo) return;
    const refresh = () => {
      if (document.visibilityState === "visible") setDataVersion((n) => n + 1);
    };
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [demo]);
  const practice = usePractice();
  const queue = useCalls();
  const practiceTools = !localStore && !api.local && practice;
  const [ringing, setRinging] = useState<string | null>(null);
  // 주문서는 콜신저처럼 현황 위에 뜨는 창이다. 전화가 겹치면 여러 장을 탭으로 연다.
  const [focus, setFocus] = useState<OrderFocus | null>(null);
  const publishFocus = !practiceTools ? undefined : setFocus;
  const [sheets, setSheets] = useState<Sheet[]>(
    () =>
      device?.restored.map((restored, i) => ({
        id: i + 1,
        restored,
        intake: null,
        label: (restored.key ? "접수 확인 " : "초안 ") + (i + 1),
      })) ?? [],
  );
  const [active, setActive] = useState<number | null>(sheets[0]?.id ?? null);
  const [ask, setAsk] = useState(0);
  const [windowOpen, setWindowOpen] = useState(sheets.length > 0);
  const [toast, setToast] = useState<string | null>(null);
  const nextId = useRef(sheets.length + 1);
  const pendingOrders = useRef(new Set<number>());
  const draftClosers = useRef(new Map<number, () => void>());
  function requestClose(id: number) {
    const prompt = draftClosers.current.get(id);
    if (!prompt) return closeSheet(id);
    setActive(id);
    prompt();
  }

  const [book, setBook] = useState<Reservation[]>([]);
  const [showBook, setShowBook] = useState(false);
  const current = sheets.find((s) => s.id === active);
  const port = practiceTools && terminal?.store === api.storeId ? terminal : undefined;
  useEffect(() => {
    if (!port || (screen !== "list" && screen !== "kitchen")) return;
    return port.connect(screen === "list" ? "ledger" : "queue", () => setDataVersion((n) => n + 1));
  }, [port, screen]);
  const editor = windowOpen ? current?.id : undefined;
  useEffect(() => {
    if (!port || editor === undefined) return;
    // Re-read the summary only if no underlying list window is subscribed.
    return port.connect(`editor:${editor}`, () => {
      if (screen !== "list" && screen !== "kitchen") setDataVersion((n) => n + 1);
    });
  }, [port, editor, screen]);
  const due = book.filter((r) => Date.parse(r.date) <= now.getTime()).length;
  function setDate(date?: string) {
    if (active !== null && !pendingOrders.current.has(active))
      setSheets((prev) => prev.map((s) => (s.id === active ? { ...s, date } : s)));
  }
  function removeReservation(id: number) {
    setBook((prev) => prev.filter((r) => r.id !== id));
  }
  function openReservation(r: Reservation, converting: boolean) {
    const existing = sheets.find((s) => s.reservation?.id === r.id);
    const id = existing?.id ?? nextId.current++;
    if (!existing)
      setSheets((prev) => [
        ...prev,
        {
          id,
          intake: null,
          label: "예약 #" + r.id,
          reservation: r,
          converting,
          date: converting ? undefined : r.date,
        },
      ]);
    setActive(id);
    setWindowOpen(true);
    setShowBook(false);
  }
  function openSheet(customer?: Intake["customer"], reorder?: Intake["reorder"]) {
    if (screen === "home" || screen === "kitchen") setScreen("list");
    const id = nextId.current++;
    if (
      queue.selected !== null &&
      customer &&
      queue.calls.some((c) => c.id === queue.selected && c.phone === customer.phone)
    ) {
      queue.update(queue.selected, {
        sheet: id,
        name: customer.id ? customer.name || "이름 없음" : "미등록",
      });
    }
    const intake = customer ? { nonce: id, customer, reorder } : null;
    setSheets((prev) => [...prev, { id, intake, label: customer?.name ?? `주문서 ${id}` }]);
    setActive(id);
    setWindowOpen(true);
  }

  function closeSheet(id: number) {
    if (pendingOrders.current.has(id) && sheets.some((s) => s.id === id && s.converting)) {
      setToast("전환 결과 확인이 필요합니다. 같은 주문서에서 재시도하세요.");
      return;
    }
    if (
      pendingOrders.current.has(id) &&
      !window.confirm(
        device
          ? "접수 결과가 미확인입니다. 창을 닫고 장부에서 대조할까요?"
          : "저장 여부를 확인하지 못했어요. 닫으면 같은 키로 재시도할 수 없어요. 그래도 닫을까요?",
      )
    )
      return;
    pendingOrders.current.delete(id);
    setSheets((prev) => {
      const rest = prev.filter((s) => s.id !== id);
      setActive((current) => (current === id ? (rest.at(-1)?.id ?? null) : current));
      if (rest.length === 0) setWindowOpen(false);
      return rest;
    });
  }

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(timer);
  }, [toast]);

  // 장부의 필터와 독립적으로 업무 홈, 오늘 매출, 오더 대기창에서 같은 응답을 쓴다.
  useEffect(() => {
    if (blocked) {
      setToday(null);
      return;
    }
    let current = true;
    api.listOrders().then(
      (page) => current && setToday({ api, scope, page }),
      () => current && setToday({ api, scope, page: undefined }),
    );
    return () => {
      current = false;
    };
  }, [api, dataVersion, blocked, scope]);

  if (connection?.status === "expired")
    return <div role="alert">세션 종료 · 다시 로그인하세요.</div>;
  const nav: { id: Screen; label: string }[] = [
    { id: "home", label: "업무 홈" },
    { id: "list", label: "주문 장부" },
    { id: "customers", label: "손님 관리" },
    { id: "menus", label: "메뉴 관리" },
  ];

  return (
    <div className="app">
      {api.connection && <ConnectionStatus connection={api.connection} onRefresh={bump} />}
      <header className="topbar">
        <span className="topbar__brand">
          <Logo height={18} />
          <span className="topbar__store">
            {externalHeader ? null : localStore ? (
              "로컬 Core · 매장 " + localStore
            ) : practice ? (
              <>
                {practiceName}
                {blocked ? " · " + reason : ""}
              </>
            ) : null}
          </span>
        </span>
        {practiceTools && (
          <button
            className="topnav phone-order"
            type="button"
            onClick={() => {
              queue.select(null);
              setRinging("");
            }}
          >
            <Icon name="phone" size={16} /> 전화 주문
          </button>
        )}
        {practiceTools && (
          <button type="button" className="topnav phone-trigger" onClick={() => queue.show(true)}>
            전화 대기창
          </button>
        )}
        {practiceTools && (
          <button className="topnav" type="button" onClick={() => setShowBook(true)}>
            예약{" "}
            <span role="status" className={due ? "reservation-due" : undefined}>
              {due ? "도래 " + due : book.length}
            </span>
          </button>
        )}
        <button
          type="button"
          className="topbar__new"
          title="새 주문 (F2)"
          data-kino-target="new"
          onClick={() => (sheets.length && !windowOpen ? setWindowOpen(true) : openSheet())}
        >
          <Icon name="plus" size={18} />{" "}
          {sheets.length && !windowOpen ? `주문서 ${sheets.length}장 열기` : "새 주문"}
        </button>
        <nav className="topbar__nav" aria-label="화면">
          {nav
            .filter((n) => !localStore || n.id !== "customers")
            .map((n) => (
              <button
                key={n.id}
                data-kino-target={n.id}
                type="button"
                className="topnav"
                aria-current={screen === n.id && !windowOpen ? "page" : undefined}
                onClick={() => {
                  setScreen(n.id);
                  setWindowOpen(false);
                }}
              >
                {n.label}
                {n.id === "list" && today && today.summary.order_count > 0 && (
                  <span className="topnav__count">{today.summary.order_count}</span>
                )}
              </button>
            ))}
        </nav>
        <span className="topbar__right">
          <TodayWindow page={today} />
          {localStore && !externalHeader && (
            <a className="topnav" href="/?core">
              매장 변경
            </a>
          )}
          {practiceTools && (
            <PracticeWindow
              onChanged={bump}
              onClear={queue.clear}
              onRing={(phone) => {
                queue.select(queue.receive(phone));
                setRinging(phone);
              }}
            />
          )}
          <SettingsWindow />
          <time className="topbar__clock" dateTime={now.toISOString()}>
            {formatTime(now.toISOString())}
          </time>
        </span>
      </header>
      <main className="screen">
        {screen === "home" && (
          <WorkHome
            opening={
              practiceTools && !blocked && !windowOpen && today ? (
                <OpeningStock
                  key={JSON.stringify([scope, today.business_date])}
                  changed={() => setMenuVersion((n) => n + 1)}
                />
              ) : null
            }
            today={today}
            open={setScreen}
            ask={!practiceTools ? undefined : () => setAsk((n) => n + 1)}
            settings={
              <SettingsWindow
                tile={<Tile icon="gear" title="매장 관리" hint="화면 설정 · 캐릭터" />}
              />
            }
            sales={
              <TodayWindow
                page={today}
                tile={<Tile icon="chart" title="매출·마감" hint="주문 합계 · 시간대별 매출" />}
              />
            }
          />
        )}
        {(screen === "list" || screen === "kitchen") && (
          <div className="screen__pane" inert={windowOpen}>
            {screen === "kitchen" && demoQueue ? (
              demoQueue(() => setScreen("list"), dataVersion, bump)
            ) : (
              <OrderListScreen
                demo={!!demoQueue}
                today={today}
                kitchen={screen === "kitchen"}
                toggleKitchen={() => setScreen(screen === "kitchen" ? "list" : "kitchen")}
                publishFocus={publishFocus}
                key={view.key}
                initialFilter={view.filter}
                original={view.original}
                active={!windowOpen && ringing === null}
                onNew={() => openSheet()}
                refreshKey={dataVersion}
                onChanged={bump}
              />
            )}
          </div>
        )}
        {screen === "customers" && (
          <div className="screen__pane" inert={windowOpen}>
            <CustomerScreen refreshKey={dataVersion} onStartOrder={(c) => openSheet(c)} />
          </div>
        )}
        {screen === "menus" && (
          <div className="screen__pane" inert={windowOpen}>
            <MenuAdminScreen onChanged={() => setMenuVersion((n) => n + 1)} />
          </div>
        )}

        {/* 주문서 창. 숨겨도(현황 보기) 쓰던 주문서는 그대로 남는다. */}
        {sheets.length > 0 && (
          <OrderWindow
            title="주문서 창"
            hidden={!windowOpen}
            tabs={
              <div className="owin__tabs" role="tablist" aria-label="열린 주문서">
                {sheets.map((sh) => (
                  <span
                    key={sh.id}
                    className="owin__tab"
                    data-active={sh.id === active || undefined}
                  >
                    <button
                      type="button"
                      role="tab"
                      aria-selected={sh.id === active}
                      className="owin__tabbtn"
                      onClick={() => setActive(sh.id)}
                    >
                      {sh.label}
                    </button>
                    <button
                      type="button"
                      className="owin__x"
                      aria-label={`${sh.label} 닫기`}
                      onClick={() => requestClose(sh.id)}
                    >
                      <Icon name="close" size={14} />
                    </button>
                  </span>
                ))}
                <button
                  type="button"
                  className="owin__add"
                  aria-label="주문서 하나 더 열기"
                  onClick={() => openSheet()}
                >
                  <Icon name="plus" size={16} />
                </button>
              </div>
            }
            controls={
              <>
                {practiceTools && current && !current.converting && (
                  <>
                    {current.date !== undefined && (
                      <input
                        aria-label="예약 일시"
                        type="datetime-local"
                        value={current.date}
                        onPointerDown={(e) => e.stopPropagation()}
                        onDoubleClick={(e) => e.stopPropagation()}
                        onChange={(e) => setDate(e.target.value)}
                      />
                    )}
                    {!current.reservation && (
                      <button
                        type="button"
                        className="owin__btn"
                        onClick={() => setDate(current.date === undefined ? "" : undefined)}
                      >
                        {current.date === undefined ? "연습 예약" : "일반 주문으로"}
                      </button>
                    )}
                  </>
                )}
                <button type="button" className="owin__btn" onClick={() => setWindowOpen(false)}>
                  <Icon name="minus" size={16} />
                  <span aria-hidden="true">임시 보관 · </span>현황 보기
                </button>
                <button
                  type="button"
                  className="owin__btn"
                  onClick={() => active !== null && requestClose(active)}
                >
                  <Icon name="close" size={16} />
                  닫기 F12
                </button>
              </>
            }
          >
            <div className="owin__body">
              {sheets.map((sh) => (
                <div key={sh.id} className="owin__sheet" hidden={sh.id !== active}>
                  <OrderScreen
                    device={device}
                    restored={sh.restored}
                    openOriginal={(order) => {
                      pendingOrders.current.delete(sh.id);
                      closeSheet(sh.id);
                      setScreen("list");
                      setView((prev) => ({ key: prev.key + 1, filter: "all", original: order }));
                      setWindowOpen(false);
                      bump();
                    }}
                    draft={sh.reservation?.draft}
                    converting={sh.converting}
                    reserve={
                      practiceTools && sh.date !== undefined
                        ? {
                            date: sh.date,
                            save: (draft, summary) => {
                              const id = sh.reservation?.id ?? sh.id;
                              const date = sh.date;
                              if (!date) return;
                              setBook((prev) => [
                                ...prev.filter((r) => r.id !== id),
                                { id, date, draft, summary },
                              ]);
                              closeSheet(sh.id);
                              setShowBook(true);
                            },
                          }
                        : undefined
                    }
                    publishFocus={publishFocus}
                    sheetId={sh.id}
                    intake={sh.intake}
                    menuVersion={menuVersion}
                    active={windowOpen && ringing === null && sh.id === active}
                    onLabel={(label) =>
                      setSheets((prev) =>
                        prev.map((x) =>
                          x.id === sh.id ? { ...x, label: label ?? `주문서 ${sh.id}` } : x,
                        ),
                      )
                    }
                    onPending={(pending) => {
                      if (pending) pendingOrders.current.add(sh.id);
                      else pendingOrders.current.delete(sh.id);
                    }}
                    onClose={() => requestClose(sh.id)}
                    onDraftClose={(prompt) => {
                      if (prompt) draftClosers.current.set(sh.id, prompt);
                      else draftClosers.current.delete(sh.id);
                    }}
                    onDraftClosed={() => {
                      pendingOrders.current.delete(sh.id);
                      closeSheet(sh.id);
                    }}
                    onOrderPlaced={(order) => {
                      pendingOrders.current.delete(sh.id);
                      if (sh.reservation) removeReservation(sh.reservation.id);
                      bump();
                      setToast(
                        `접수 완료 · ${order.order_no}번 ${FULFILLMENT_LABEL[order.fulfillment_type]} · ${formatWon(order.total)}`,
                      );
                      closeSheet(sh.id);
                    }}
                  />
                </div>
              ))}
            </div>
          </OrderWindow>
        )}
        {practiceTools && showBook && ringing === null && (
          <Reservations
            now={now}
            rows={book}
            close={() => setShowBook(false)}
            busy={(id) => sheets.some((s) => s.reservation?.id === id)}
            open={openReservation}
            cancel={removeReservation}
          />
        )}
        {practiceTools && queue.visible && ringing === null && (
          <PhoneWindow
            queue={queue}
            ring={practiceTools.demoIncomingCall}
            onOpen={(call) => {
              if (call.sheet && sheets.some((s) => s.id === call.sheet)) {
                setActive(call.sheet);
                setWindowOpen(true);
                queue.show(false);
                return;
              }
              queue.select(call.id);
              setRinging(call.phone);
            }}
          />
        )}
        {toast && (
          <p className="toast" role="status">
            {toast}
          </p>
        )}
      </main>
      {practiceTools && (
        <KinoDock
          ask={ask}
          surface={ringing !== null ? "incoming" : windowOpen ? "draft" : screen}
          focus={focus}
          orderOpen={windowOpen}
          navigate={(dest) => {
            if (dest === "new") {
              openSheet();
              return;
            }
            setWindowOpen(false);
            if (dest === "menus" || dest === "customers") {
              setScreen(dest);
              return;
            }
            setView((prev) => ({ filter: dest, key: prev.key + 1 }));
            setScreen("list");
          }}
        />
      )}
      {ringing !== null && (
        <CustomerDialog
          key={ringing}
          incoming={!!ringing}
          onGuest={(guest) => {
            setRinging(null);
            openSheet(guest);
            queue.select(null);
            queue.show(false);
          }}
          initialQuery={ringing}
          onClose={() => {
            queue.select(null);
            setRinging(null);
          }}
          onPick={(c, reorder) => {
            setRinging(null);
            bump();
            openSheet(c, reorder);
            queue.select(null);
            queue.show(false);
          }}
        />
      )}
    </div>
  );
}
