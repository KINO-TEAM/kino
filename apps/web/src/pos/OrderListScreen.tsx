import { RegisteredOrder } from "./RegisteredOrder";
import { readDemoPages } from "./readDemoPages";
import { CancelWindow } from "./cancellation/CancelWindow";
import { usePractice } from "../shared/practice";
import { Columns } from "./ledger/Columns";
import { columns, defaults, range, download, readColumns } from "./ledger/model";
import {
  ActionButton,
  BadgeLabel,
  BadgeRoot,
  DialogRoot,
  DialogPositioner,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogBody,
  DialogBackdrop,
} from "@seed-design/react";
import { LineTarget, useOrderFocus, type OrderFocus, type PublishFocus } from "./assistantFocus";
import { useMemo, useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type {
  Order,
  OrderChannel,
  OrderListQuery,
  OrderPage,
  OrderStatus,
  OrderSummary,
  PaymentMethod,
  Uuid,
} from "../shared/api/types";
import {
  formatBusinessDate,
  formatDelta,
  formatElapsed,
  formatPhone,
  formatTime,
  formatWon,
  FULFILLMENT_LABEL,
  PAYMENT_LABEL,
} from "../shared/format";
import { CHANNEL_LABEL } from "../shared/charts";
import { errorMessage, Icon, Notice } from "../shared/ui";
import { useNow } from "../shared/useNow";
import { ReceiptPreview } from "./ReceiptPreview";
import { OrderEditor } from "./OrderEditor";
import { ApiError } from "../shared/api/client";
import { confirmPayment, receivePayment } from "./payment";

// 상태 이름은 계약에 있는 것만 쓴다. 나머지 상태는 D02 결정 후 추가.
const STATUS: Record<OrderStatus, string> = {
  accepted: "접수",
};
const CHANNEL = CHANNEL_LABEL;
/** 이 시간 안에 들어온 주문은 "새 주문"으로 강조한다(화면 표시만). */
const NEW_MS = 3 * 60_000;

function StatusBadge({ status }: { status: OrderStatus }) {
  return (
    <BadgeRoot size="medium" variant="weak" tone="informative">
      <BadgeLabel>
        <span className="order-status">
          <Icon name="check" size={14} />
          {STATUS[status]}
        </span>
      </BadgeLabel>
    </BadgeRoot>
  );
}

function ChannelCell({ channel }: { channel: OrderChannel }) {
  return (
    <span className="channel" data-channel={channel}>
      {CHANNEL[channel]}
    </span>
  );
}

export type Filter = "all" | "delivery" | "takeout" | "dine_in" | "unpaid";

const FILTER_QUERY: Record<Filter, OrderListQuery> = {
  all: {},
  delivery: { fulfillment_type: "delivery" },
  takeout: { fulfillment_type: "takeout" },
  dine_in: { fulfillment_type: "dine_in" },
  unpaid: { payment_status: "unpaid" },
};

function PayCell({ o }: { o: Pick<OrderSummary, "payment_method" | "payment_status"> }) {
  return (
    <span className="paycell" data-unpaid={o.payment_status === "unpaid" || undefined}>
      {o.payment_method ? PAYMENT_LABEL[o.payment_method] : "—"}
      <span className="paycell__state">{o.payment_status === "paid" ? "받음" : "미수"}</span>
    </span>
  );
}

function kindText(o: Pick<OrderSummary, "fulfillment_type" | "table_label">) {
  return o.fulfillment_type === "dine_in" && o.table_label
    ? o.table_label
    : FULFILLMENT_LABEL[o.fulfillment_type];
}

function MenuSummary({ lines }: { lines: OrderSummary["item_lines"] }) {
  const [first, ...rest] = lines;
  if (!first) return <>—</>;
  return (
    <div className="mline">
      <div className="mline__main">
        <span className="mline__name">{first.name}</span>
        {first.quantity > 1 && <span className="num">×{first.quantity}</span>}
        {rest.length > 0 && (
          <span className="mline__more">
            외 {rest.reduce((sum, line) => sum + line.quantity, 0)}개
          </span>
        )}
      </div>
      {first.option_names.length > 0 && (
        <div className="mline__opts">ㄴ {first.option_names.join(", ")}</div>
      )}
    </div>
  );
}

export function OrderListScreen({
  original,
  today,
  kitchen = false,
  demo = false,
  toggleKitchen,
  publishFocus,
  initialFilter = "all",
  onNew,
  active = true,
  refreshKey = 0,
  onChanged,
}: {
  original?: Order;
  today?: OrderPage | null;
  kitchen?: boolean;
  demo?: boolean;
  toggleKitchen?: () => void;
  initialFilter?: Filter;
  onNew?: () => void;
  active?: boolean;
  publishFocus?: PublishFocus;
  refreshKey?: number;
  onChanged?: () => void;
}) {
  const api = useApi();
  const now = useNow();
  const [base, setPage] = useState<OrderPage | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [selected, setSelected] = useState<Uuid | null>(original?.id ?? null);
  const [reveal, setReveal] = useState(false);
  const [contactVisible, setContactVisible] = useState(false);
  const [preview, setPreview] = useState(false);
  const [editRequested, setEditRequested] = useState(false);
  const [reload, setReload] = useState(0);
  const [detail, setDetail] = useState<Order | null>(original ?? null);
  const initialOriginal = useRef(original);
  const [detailError, setDetailError] = useState<unknown>(null);
  const [filter, setFilter] = useState<Filter>(initialFilter);
  const [search, setSearch] = useState<string | null>(null);
  const [found, setFound] = useState<OrderSummary | null>(null);
  const [source, setSource] = useState<OrderChannel | null>(null);
  const practice = usePractice();
  const ledger = api.local ? undefined : practice?.ledger;
  const cancellation = api.local ? undefined : practice?.cancellation;
  const [targetOrder, setTargetOrder] = useState<Order | null>(null);
  const cancelled = !!(detail && cancellation?.has(detail.id));
  const [layout, setLayout] = useState(() => readColumns());
  const visible = (kitchen ? columns : layout).filter((c) => c.visible);
  const amountIndex = visible.findIndex((column) => column.id === 5);
  const totalWidth = visible.reduce((n, c) => n + c.width, 0);
  const [day, setDay] = useState("");
  const [period, setPeriod] = useState("day");
  const [end, setEnd] = useState("");
  const [criteria, setCriteria] = useState(defaults);
  const anchor = day || base?.business_date || "";
  const dates = range(anchor, period, end);
  const scope = useMemo(() => {
    if (!ledger || !base) return null;
    const span = range(day || base.business_date, period, end);
    if (!span) return null;
    return { ...FILTER_QUERY[filter], ...criteria, start: span[0], end: span[1] };
  }, [ledger, base, day, period, end, filter, criteria]);
  // Mock의 취소 기록은 같은 객체에서 바뀐다. 재조회 전에 표시와 합계를 함께 갱신한다.
  const [cancelRevision, setCancelRevision] = useState(0);
  const full = useMemo(
    () => (scope && ledger ? ledger(scope) : null),
    [ledger, scope, cancelRevision],
  );
  const refined = period !== "day" || Object.values(criteria).some(Boolean);
  const page =
    ledger &&
    (refined ||
      full?.items.some((o) => cancellation?.has(o.id)) ||
      base?.items.some((o) => cancellation?.has(o.id)))
      ? full
      : base;
  const excludesCancelled = page?.items.some((o) => cancellation?.has(o.id));
  function reset() {
    setCriteria(defaults);
    setPeriod("day");
    setEnd("");
  }
  function findOrders(channel: OrderChannel | null) {
    setSource(channel ?? ((criteria.channel as OrderChannel) || null));
    setSearch(criteria.text);
  }
  const query = search?.trim().toLowerCase() ?? "";
  const results =
    search === null
      ? []
      : scope && ledger
        ? ledger({ ...scope, text: query, channel: source ?? "" }).items
        : (page?.items.filter(
            (o) =>
              (!source || source === o.channel) &&
              (!query ||
                String(o.order_no) === query.replace(/^#/, "") ||
                o.contact_masked?.phone_last4 === query ||
                o.contact_masked?.customer_name?.toLowerCase().includes(query) ||
                o.contact_masked?.address_short?.toLowerCase().includes(query) ||
                o.table_label?.includes(query) ||
                o.item_lines.some((item) => item.name.toLowerCase().includes(query))),
          ) ?? []);

  const generation = useRef(0);
  const depth = useRef(1);
  const [pendingMethod, setPendingMethod] = useState<PaymentMethod | null>(null);
  const [paying, setPaying] = useState(false);

  const [paymentCheck, setPaymentCheck] = useState<
    "checking" | "unknown" | "paid" | "unpaid" | ApiError | null
  >(null);

  function changeView(nextFilter: Filter, nextDay: string) {
    if (nextFilter === filter && nextDay === day) return;
    if (paying) return;
    showOrder(null);
    depth.current = 1;
    setFilter(nextFilter);
    setDay(nextDay);
    setPage(null);
    setUpdatedAt(null);
    setError(null);
  }

  const load = useCallback(
    (more = false) => {
      const current = ++generation.current;
      setLoading(!more);
      setLoadingMore(more);
      const query = { ...FILTER_QUERY[filter], ...(day && { business_date: day }) };
      const same = () => current === generation.current;
      const request = demo
        ? readDemoPages(api, query, depth.current, same).then((result) => {
            if (same()) depth.current = result.depth;
            return result.page;
          })
        : api.listOrders(query);
      request.then(
        (result) => {
          if (current !== generation.current) return;
          setPage(result);
          setError(null);
          setUpdatedAt(new Date());
          setLoading(false);
          setLoadingMore(false);
        },
        (e: unknown) => {
          if (current !== generation.current) return;
          setError(e);
          setLoading(false);
          setLoadingMore(false);
        },
      );
    },
    [api, filter, day, demo],
  );

  useEffect(() => {
    load();
    return () => {
      generation.current++;
    };
  }, [load, refreshKey]);

  // Enter와 더블클릭은 상세 조회보다 먼저 올 수 있다. 조회로 수금을 확인한 주문만 연다.
  const editBlocked =
    cancelled ||
    paying ||
    !!pendingMethod ||
    paymentCheck === "checking" ||
    paymentCheck === "unknown";
  const canEdit = !api.local && !!detail && detail.id === selected && !editBlocked;
  const editing = editRequested && canEdit;
  const [selectedItem, selectItem] = useState<string | null>(null);
  const inspectable = active && !editRequested && !editBlocked && !preview && search === null;
  const target = useMemo<OrderFocus | null>(() => {
    if (!inspectable || !detail || detail.id !== selected) return null;
    const i = selectedItem ? detail.items.findIndex((item) => item.id === selectedItem) : -1;
    return {
      surface: "order",
      order: detail.id,
      version: detail.version,
      line: i < 0 ? null : i + 1,
      item: detail.items[i]?.id ?? null,
    };
  }, [inspectable, detail, selectedItem, selected]);
  const assistant = useOrderFocus(target, publishFocus);

  function showOrder(id: Uuid | null, edit = false) {
    initialOriginal.current = undefined;
    if (paying) return;
    if (id && cancellation?.has(id)) edit = false;
    setReveal(false);
    setContactVisible(false);
    setPreview(false);
    if (id && id === selected) {
      if (detailError) {
        setReload((n) => n + 1);
        return;
      }
      if (edit && !editBlocked) {
        setPaymentCheck(null);
        setEditRequested(true);
      }
      return;
    }
    selectItem(null);
    setEditRequested(edit);

    setPendingMethod(null);
    setDetail(null);
    setDetailError(null);
    setPaymentCheck(null);
    setSelected(id);
  }

  function closeEditor(fresh?: Order) {
    // 대기창이 있는 장부에서는 수정 종료와 함께 주문 선택도 해제한다.
    if (toggleKitchen) {
      showOrder(null);
      return;
    }
    setEditRequested(false);
    if (fresh) setDetail(fresh);
  }

  function refreshOrders() {
    if (onChanged) onChanged();
    else load();
  }

  // 응답이 유실됐어도 이미 기록됐을 수 있다. 확인 중에는 쓰지 않고 주문만 읽는다.
  async function checkPayment(id: Uuid) {
    setPaying(true);
    setPaymentCheck("checking");
    setPendingMethod(null);
    try {
      const order = await api.getOrder(id);
      confirmPayment(api, order);
      setDetail(order);
      setPaymentCheck(order.payment_status);
      refreshOrders();
    } catch {
      setPaymentCheck("unknown");
    } finally {
      setPaying(false);
    }
  }

  async function markPaid(method: PaymentMethod) {
    if (!detail || detail.id !== selected || paying || method !== pendingMethod) return;
    setPaying(true);
    setPaymentCheck(null);
    try {
      await receivePayment(api, detail, method);
    } catch (error) {
      // 명시적인 거절만 바로 표시한다. 충돌·시간 초과·서버 오류는 실제 상태를 확인한다.
      if (error instanceof ApiError && [400, 401, 403, 404, 422].includes(error.problem.status)) {
        setPaymentCheck(error);
        setPendingMethod(null);
        setPaying(false);
        return;
      }
      await checkPayment(detail.id);
      return;
    }
    setPaying(false);
    showOrder(null);
    refreshOrders();
  }

  // 한 영업일 주문이 한 페이지(100건)를 넘으면 다음 커서로 이어 받는다.
  function loadMore() {
    if (loading || loadingMore || !page?.next_cursor) return;
    if (demo) {
      depth.current++;
      load(true);
      return;
    }
    const current = generation.current;
    setLoadingMore(true);
    api
      .listOrders({
        ...FILTER_QUERY[filter],
        business_date: page.business_date,
        cursor: page.next_cursor,
      })
      .then(
        (next) => {
          if (current !== generation.current) return;
          setPage((prev) => (prev ? { ...next, items: [...prev.items, ...next.items] } : next));
          setError(null);
          setLoadingMore(false);
        },
        (e: unknown) => {
          if (current !== generation.current) return;
          setError(e);
          setLoadingMore(false);
        },
      );
  }

  useEffect(() => {
    if (!selected || initialOriginal.current?.id === selected) return;
    let current = true;
    setDetail(null);
    setDetailError(null);
    api.getOrder(selected).then(
      (order) => {
        if (!current) return;
        confirmPayment(api, order);
        setDetail(order);
      },
      (e: unknown) => {
        if (current) {
          setEditRequested(false);
          setDetailError(e);
        }
      },
    );
    return () => {
      current = false;
    };
  }, [api, selected, reload]);

  const index = page?.items.findIndex((o) => o.id === selected) ?? -1;
  const previous = page?.items[index - 1];
  const next = index >= 0 ? page?.items[index + 1] : undefined;
  const s = page?.summary;
  const countOf = (f: Filter) =>
    !s
      ? 0
      : f === "all"
        ? s.order_count
        : f === "unpaid"
          ? s.unpaid.order_count
          : (s.by_fulfillment.find((b) => b.fulfillment_type === f)?.order_count ?? 0);

  const current =
    page?.items.find((o) => o.id === selected) ??
    today?.items.find((o) => o.id === selected) ??
    (found?.id === selected ? found : null);
  const queue = today?.items.filter((o) => o.status === "accepted" && !cancellation?.has(o.id));
  // 같은 주문의 잠금은 showOrder에서 확인한다. 다른 주문에는 이전 수금 대기를 적용하지 않는다.
  const openTicket = (id: Uuid) => showOrder(id, !api.local);
  const showDetails = !!selected && (!editRequested || !!detailError || !!api.local || editBlocked);
  useEffect(() => {
    if (!active) {
      setReveal(false);
      setContactVisible(false);
    }
  }, [active]);
  useEffect(() => {
    if (targetOrder || !active || paying || editing || preview || search !== null) return;
    function onKey(e: KeyboardEvent) {
      if (
        e
          .composedPath()
          .some((n) => n instanceof Element && n.matches('[aria-modal="true"],.sheet'))
      )
        return;
      if (
        e.defaultPrevented ||
        e.altKey ||
        e.metaKey ||
        e.ctrlKey ||
        e.repeat ||
        document.querySelector('.topmenu[aria-expanded="true"],[aria-modal="true"]')
      )
        return;
      if (
        (e.target as HTMLElement)?.closest?.(
          "input,textarea,select,[contenteditable=true],.kino-dock",
        )
      )
        return;
      if (e.key === "F2" && onNew) {
        e.preventDefault();
        e.stopImmediatePropagation();
        onNew();
      }
      if (e.key === "/") {
        e.preventDefault();
        findOrders(null);
      }
      if (e.key === "Escape" && selected) showOrder(null);
      if (e.key === "ArrowUp" || e.key === "ArrowDown") {
        const to = e.key === "ArrowUp" ? previous : index < 0 ? page?.items[0] : next;
        if (to) {
          e.preventDefault();
          showOrder(to.id);
          document.getElementById("ledger-row-" + to.id)?.focus();
        }
      }
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });
  return (
    <div
      className="orders ledger"
      data-selected={showDetails || undefined}
      data-queue={!!toggleKitchen || undefined}
      data-kitchen={kitchen || undefined}
    >
      <div className="ledger-tools" inert={paying}>
        <header className="orders__head">
          <h1>{kitchen ? "주방·배달" : "주문 장부"}</h1>
          <label className="ledger__day">
            영업일
            <input
              type="date"
              value={anchor}
              onChange={(e) => changeView(filter, e.currentTarget.value)}
            />
          </label>
          {day && (
            <ActionButton
              variant="neutralWeak"
              size="small"
              onClick={() => {
                reset();
                changeView(filter, "");
              }}
            >
              오늘
            </ActionButton>
          )}
          <div className="status-tabs" role="tablist" aria-label="주문 거르기">
            {(["all", "delivery", "takeout", "dine_in", "unpaid"] as const).map((f) => (
              <button
                key={f}
                type="button"
                role="tab"
                data-kino-target={f}
                aria-selected={filter === f}
                className="status-tab"
                data-tone={f === "unpaid" && countOf(f) > 0 ? "warn" : undefined}
                onClick={() => changeView(f, day)}
              >
                {f === "all" ? "전체" : f === "unpaid" ? "미수" : FULFILLMENT_LABEL[f]}{" "}
                <span className="num">{countOf(f)}</span>
              </button>
            ))}
          </div>
          {api.desk && !kitchen && <RegisteredOrder key={api.desk.session} desk={api.desk} />}
          <span className="orders__updated muted">
            {updatedAt && `${formatTime(updatedAt.toISOString())} 갱신`}
          </span>
          <ActionButton
            variant="neutralWeak"
            size="small"
            onClick={() => findOrders(null)}
            aria-haspopup="dialog"
          >
            <Icon name="search" size={18} />
            주문 찾기
          </ActionButton>
          <ActionButton
            variant="neutralWeak"
            size="small"
            onClick={refreshOrders}
            disabled={loading}
          >
            <Icon name="refresh" size={16} />{" "}
            {loading ? "불러오는 중" : demo && error ? "다시 시도" : "새로고침"}
          </ActionButton>
        </header>

        {!kitchen && (
          <div className="ledger-controls">
            {ledger ? (
              <>
                <span>Mock</span>
                <select
                  aria-label="조회 기간"
                  value={period}
                  onChange={(e) => {
                    setPeriod(e.target.value);
                    if (!end) setEnd(anchor);
                  }}
                >
                  <option value="day">일별</option>
                  <option value="week">주별</option>
                  <option value="month">월별</option>
                  <option value="custom">직접 지정</option>
                </select>
                {period === "custom" && (
                  <input
                    aria-label="종료 영업일"
                    type="date"
                    value={end}
                    min={anchor}
                    onChange={(e) => setEnd(e.target.value)}
                  />
                )}
                <input
                  type="search"
                  aria-label="장부 검색"
                  autoComplete="off"
                  placeholder="번호 · 고객명 · 전화 · 주소 · 메뉴"
                  value={criteria.text}
                  onChange={(e) => setCriteria({ ...criteria, text: e.target.value })}
                />
                {(
                  [
                    ["channel", "플랫폼", CHANNEL],
                    ["method", "결제방식", PAYMENT_LABEL],
                    [
                      "status",
                      "주문상태",
                      cancellation ? { ...STATUS, cancelled: "취소" } : STATUS,
                    ],
                  ] as const
                ).map(([key, title, options]) => (
                  <select
                    key={key}
                    aria-label={title}
                    value={criteria[key]}
                    onChange={(e) => setCriteria({ ...criteria, [key]: e.target.value })}
                  >
                    <option value="">{title} 전체</option>
                    {Object.entries(options).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                ))}
                {refined && <button onClick={reset}>조건 해제</button>}
                <button
                  disabled={!full?.items.length || loading || !!error}
                  onClick={() => full && download(full.items, cancellation)}
                >
                  엑셀 XML
                </button>
                {period !== "day" && dates && (
                  <span className="ledger-range">{dates.join(" ~ ")}</span>
                )}
              </>
            ) : (
              <span>기본 조회 · 일별, 불러온 주문의 가린 정보만 검색</span>
            )}
            <Columns value={layout} change={setLayout} />
          </div>
        )}
        {page && page.summary.order_count > 0 && (
          <div className="kpis" aria-label={period === "day" ? "영업일 요약" : "기간 요약"}>
            {page.summary.unpaid.order_count > 0 && (
              <span className="kpi kpi--warn">
                <span className="kpi__label">미수</span>
                <span className="kpi__value num">
                  {page.summary.unpaid.order_count}건 {formatWon(page.summary.unpaid.total)}
                </span>
              </span>
            )}
            <span className="kpis__channels">
              {page.summary.by_channel.map((c) => (
                <button
                  type="button"
                  aria-haspopup="dialog"
                  onClick={() => findOrders(c.channel)}
                  key={c.channel}
                  className="channel channel--chip"
                  data-channel={c.channel}
                >
                  {CHANNEL[c.channel]} <span className="num">{c.order_count}</span>
                </button>
              ))}
            </span>
          </div>
        )}
      </div>
      <section className="orders__list" aria-label="주문 목록" inert={paying}>
        {error ? (
          <div className="pad-sm">
            <Notice tone="error">
              주문을 불러오지 못했어요. {errorMessage(error)}
              {updatedAt && ` 마지막 갱신 ${formatTime(updatedAt.toISOString())}`}
            </Notice>
          </div>
        ) : null}
        {base && ledger && !dates ? (
          <p role="alert">영업일과 종료일을 확인해 주세요.</p>
        ) : (
          !page && !error && <p className="muted pad">주문을 불러오고 있어요…</p>
        )}
        {page && page.items.length === 0 && (
          <p className="muted pad">{filter === "all" ? "주문 없음" : "해당 주문 없음"}</p>
        )}
        {page && page.items.length > 0 && (
          <div className="table-wrap">
            <table className="otable" style={{ minWidth: totalWidth + "rem" }}>
              <thead>
                <tr>
                  {visible.map((c) => (
                    <th
                      key={c.id}
                      style={{ width: (100 * c.width) / totalWidth + "%" }}
                      className={c.id === 5 ? "num" : c.id === 0 ? "otable__turn" : undefined}
                    >
                      {c.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {page.items.map((o) => {
                  const cells = [
                    <td key={0} className="otable__turn num">
                      {o.order_no}
                    </td>,
                    <td key={1} className="num">
                      {period !== "day" && (
                        <time
                          className="ledger-date"
                          dateTime={o.business_date}
                          title={o.business_date}
                        >
                          {dates && dates[0].slice(0, 4) === dates[1].slice(0, 4)
                            ? o.business_date.slice(5).replace("-", ".")
                            : o.business_date}
                        </time>
                      )}
                      {formatTime(o.ordered_at)}
                      <div className="otable__elapsed">{formatElapsed(o.ordered_at, now)}</div>
                    </td>,
                    <td key={2} className="otable__source">
                      <ChannelCell channel={o.channel} />
                      <div className="otable__kind">{kindText(o)}</div>
                    </td>,
                    <td key={3} className="otable__who">
                      <strong>
                        {o.contact_masked?.customer_name ??
                          (o.contact_masked?.phone_last4
                            ? "••••"
                            : (o.table_label ?? CHANNEL[o.channel] + " " + o.order_no))}{" "}
                        {o.contact_masked?.phone_last4}
                      </strong>
                      <div className="otable__elapsed">
                        {o.contact_masked?.address_short || kindText(o)}
                      </div>
                    </td>,
                    <td key={4} className="otable__menu">
                      <MenuSummary lines={o.item_lines} />
                      {o.has_note && (
                        <div className="ledger-note">
                          {toggleKitchen ? "요청·메모 있음" : "메모 있음"}
                        </div>
                      )}
                    </td>,
                    <td key={5} className="num otable__amount">
                      {formatWon(o.total)}
                      <div>{cancellation?.has(o.id) ? "합계 제외" : <PayCell o={o} />}</div>
                    </td>,
                    <td key={6}>
                      {cancellation?.has(o.id) ? "취소" : <StatusBadge status={o.status} />}
                      {toggleKitchen && (
                        <button
                          type="button"
                          className="ledger-detail"
                          aria-label={o.order_no + "번 상세 보기"}
                          onDoubleClick={(e) => e.stopPropagation()}
                          onClick={(e) => {
                            e.stopPropagation();
                            showOrder(o.id);
                          }}
                        >
                          상세
                        </button>
                      )}
                    </td>,
                  ];
                  return (
                    <tr
                      key={o.id}
                      className="otable__row"
                      data-new={
                        now.getTime() - new Date(o.ordered_at).getTime() < NEW_MS || undefined
                      }
                      aria-selected={o.id === selected}
                      id={"ledger-row-" + o.id}
                      onDoubleClick={() => openTicket(o.id)}
                      tabIndex={0}
                      onClick={() => (toggleKitchen ? openTicket(o.id) : showOrder(o.id))}
                      onKeyDown={(event) => {
                        if (event.target !== event.currentTarget) return;
                        if (event.key === "Enter" || event.key === " ") {
                          event.preventDefault();
                          if (event.key === "Enter") openTicket(o.id);
                          else showOrder(o.id);
                        }
                      }}
                    >
                      {visible.map((c) => cells[c.id])}
                    </tr>
                  );
                })}
              </tbody>
              <tfoot>
                <tr className="otable__sum">
                  {amountIndex !== 0 && (
                    <td colSpan={amountIndex < 0 ? visible.length : amountIndex}>
                      {excludesCancelled
                        ? "합계 (취소 제외)"
                        : filter === "all"
                          ? "합계"
                          : "이 목록"}{" "}
                      <span className="num">
                        {filter === "all" ? page.summary.order_count : countOf(filter)}
                      </span>
                      건
                      {page.next_cursor && (
                        <span className="muted"> · {page.items.length}건 표시 중</span>
                      )}
                    </td>
                  )}
                  {amountIndex >= 0 && (
                    <td className="num" data-column="5">
                      {filter === "all"
                        ? formatWon(page.summary.total)
                        : filter === "unpaid"
                          ? formatWon(page.summary.unpaid.total)
                          : formatWon(
                              page.summary.by_fulfillment.find((b) => b.fulfillment_type === filter)
                                ?.total ?? { amount: 0, currency: "KRW" },
                            )}
                    </td>
                  )}
                  {amountIndex >= 0 && amountIndex < visible.length - 1 && (
                    <td colSpan={visible.length - amountIndex - 1}>
                      {amountIndex === 0 && (
                        <>
                          합계{excludesCancelled ? " (취소 제외)" : ""}{" "}
                          {filter === "all" ? page.summary.order_count : countOf(filter)}건
                        </>
                      )}
                    </td>
                  )}
                </tr>
              </tfoot>
            </table>
            {page.next_cursor && (
              <div className="pad-sm">
                <ActionButton
                  variant="neutralWeak"
                  size="medium"
                  className="orders__more"
                  onClick={loadMore}
                  disabled={loading || loadingMore || (demo && !!error)}
                >
                  {loadingMore ? "불러오는 중…" : "이전 주문 더 보기"}
                </ActionButton>
              </div>
            )}
          </div>
        )}
      </section>

      {toggleKitchen && (
        <aside className="order-queue" aria-label="오더 대기창" inert={paying || showDetails}>
          <header>
            <h2>
              오더 대기창{" "}
              <b>
                {today?.next_cursor ? "최근 " : ""}
                {queue?.length ?? "—"}
              </b>
            </h2>
            <button
              type="button"
              onClick={toggleKitchen}
              aria-label={kitchen ? "주문 장부 돌아가기" : "오더 대기창 크게 보기"}
            >
              {kitchen ? "장부 보기" : "크게 보기"}{" "}
              <Icon name={kitchen ? "restore" : "expand"} size={15} />
            </button>
          </header>
          <div className="queue-caption">
            <span>오늘 접수분{today?.next_cursor ? " · 첫 페이지 기준" : ""}</span>
            <span>최신순</span>
          </div>
          <div className="queue-items">
            {!queue ? (
              <p role="status" className="pad-sm">
                {today === undefined
                  ? "오늘 주문을 불러오지 못했어요. 새로고침해 주세요."
                  : "오늘 주문 확인 중"}
              </p>
            ) : !queue.length ? (
              <p className="pad-sm">오늘 접수한 주문이 없어요.</p>
            ) : (
              queue.map((o) => (
                <button
                  type="button"
                  key={o.id}
                  aria-label={o.order_no + "번 주문 · " + CHANNEL[o.channel] + " · " + kindText(o)}
                  aria-pressed={o.id === selected}
                  onClick={() => openTicket(o.id)}
                >
                  <span className="queue-no">
                    <b>{o.order_no}</b>
                    <small>{formatTime(o.ordered_at)}</small>
                  </span>
                  <span className="queue-info">
                    <small>
                      {CHANNEL[o.channel]} · {kindText(o)}
                    </small>
                    <MenuSummary lines={o.item_lines} />
                  </span>
                  {cancellation?.has(o.id) ? "취소" : <StatusBadge status={o.status} />}
                  {o.has_note && <span className="ledger-note">요청·메모 있음</span>}
                </button>
              ))
            )}
          </div>
        </aside>
      )}

      {search !== null && (
        <DialogRoot
          open
          onOpenChange={(open) => {
            if (!open) setSearch(null);
          }}
        >
          <DialogBackdrop />
          <DialogPositioner>
            <DialogContent className="sheet finder" aria-labelledby="finder-title">
              <DialogHeader className="sheet__header">
                <DialogTitle id="finder-title" className="sheet__title">
                  <Icon name="search" />
                  {source ? CHANNEL[source] + " " : ""}주문 찾기
                </DialogTitle>
                <ActionButton
                  variant="neutralWeak"
                  size="medium"
                  aria-label="검색 닫기"
                  onClick={() => setSearch(null)}
                >
                  <Icon name="close" />
                </ActionButton>
              </DialogHeader>
              <DialogBody className="finder-body">
                <input
                  autoFocus
                  value={search}
                  autoComplete="off"
                  aria-label="주문 검색어"
                  placeholder={
                    ledger
                      ? "번호, 고객명, 전화번호, 주소, 테이블, 메뉴"
                      : "번호, 고객, 끝 4자리, 동, 테이블, 메뉴"
                  }
                  onChange={(e) => setSearch(e.target.value)}
                />
                <div className="muted" role="status">
                  {ledger
                    ? "Mock · 기간 전체 검색"
                    : "현재 목록 " + (page?.items.length ?? 0) + "건 중"}{" "}
                  {results.length}건 {!ledger && page?.next_cursor && "· 불러온 주문만 검색"}
                </div>
                {ledger && (
                  <button
                    className="ledger-export"
                    disabled={!results.length || loading || !!error}
                    onClick={() => download(results, cancellation)}
                  >
                    검색 결과 엑셀 XML
                  </button>
                )}
                {results.map((o) => (
                  <button
                    key={o.id}
                    type="button"
                    className="finder-row"
                    onClick={() => {
                      setSearch(null);
                      setFound(o);
                      showOrder(o.id);
                    }}
                  >
                    <strong>
                      #{o.order_no}
                      {cancellation?.has(o.id) ? " 취소" : ""}
                      {period !== "day" && <small> {o.business_date}</small>}
                    </strong>
                    <ChannelCell channel={o.channel} />
                    <span>{o.item_lines[0]?.name}</span>
                    <b className="num">{formatWon(o.total)}</b>
                    <Icon name="right" size={16} />
                  </button>
                ))}
                {!results.length && <p>일치하는 주문이 없어요.</p>}
              </DialogBody>
            </DialogContent>
          </DialogPositioner>
        </DialogRoot>
      )}

      {showDetails && (
        <section
          className="order-inspector"
          role="dialog"
          aria-modal="false"
          aria-label="주문 상세"
        >
          <div className="inspector-head">
            <strong>주문 상세</strong>{" "}
            <div className="lookup__nav">
              <button
                type="button"
                aria-label="이전 주문"
                disabled={!previous || paying}
                onClick={() => previous && showOrder(previous.id)}
              >
                <Icon name="left" />
              </button>
              <span className="num">
                {index < 0 ? "목록 밖" : `${index + 1} / ${page?.items.length}`}
              </span>
              <button
                type="button"
                aria-label="다음 주문"
                disabled={!next || paying}
                onClick={() => next && showOrder(next.id)}
              >
                <Icon name="right" />
              </button>
              <button
                type="button"
                aria-label="주문 상세 닫기"
                disabled={paying}
                onClick={() => showOrder(null)}
              >
                <Icon name="close" />
              </button>
            </div>
          </div>
          {detailError ? (
            <Notice tone="error">{errorMessage(detailError)}</Notice>
          ) : !detail ? (
            <p className="muted pad">불러오는 중…</p>
          ) : (
            <>
              <div className="inspector-scroll" key={selected}>
                <article className="receipt">
                  <header className="receipt__head">
                    <span className="receipt__turn num">#{detail.order_no}</span>
                    <span className="receipt__meta">
                      <ChannelCell channel={detail.channel} />
                      <span className="kindtag" data-kind={detail.fulfillment_type}>
                        {kindText(detail)}
                      </span>
                      {cancelled ? "취소" : <StatusBadge status={detail.status} />}
                    </span>
                    <span className="receipt__when muted">
                      {formatBusinessDate(detail.business_date)} 영업일 ·{" "}
                      {formatTime(detail.ordered_at)} · {formatElapsed(detail.ordered_at, now)}
                    </span>
                  </header>
                  <div className="guest-summary">
                    <b>
                      {current?.contact_masked?.customer_name ??
                        (current?.contact_masked?.phone_last4
                          ? "••••"
                          : (current?.table_label ?? kindText(detail)))}{" "}
                      {current?.contact_masked?.phone_last4}
                    </b>
                    <span>{current?.contact_masked?.address_short}</span>
                  </div>
                  <div className="lookup__info">
                    {detail.contact && (
                      <ActionButton
                        variant="neutralWeak"
                        size="medium"
                        aria-expanded={contactVisible}
                        onClick={() => setContactVisible(!contactVisible)}
                      >
                        연락처·주소 {contactVisible ? "가리기" : "보기"}
                      </ActionButton>
                    )}
                    {contactVisible && detail.contact && (
                      <dl className="rinfo">
                        {detail.contact.customer_name && (
                          <div>
                            <dt>손님</dt>
                            <dd>{detail.contact.customer_name}</dd>
                          </div>
                        )}
                        {detail.contact.phone && (
                          <div>
                            <dt>전화</dt>
                            <dd className="num">{formatPhone(detail.contact.phone)}</dd>
                          </div>
                        )}
                        {detail.contact.address && (
                          <div>
                            <dt>주소</dt>
                            <dd>
                              {detail.contact.address} {detail.contact.address_detail}
                            </dd>
                          </div>
                        )}
                      </dl>
                    )}

                    {(detail.store_request ||
                      detail.rider_request ||
                      detail.memo ||
                      detail.utensils_needed) && (
                      <ActionButton
                        variant="neutralWeak"
                        size="medium"
                        aria-expanded={reveal}
                        onClick={() => setReveal(!reveal)}
                      >
                        요청사항 {reveal ? "가리기" : "보기"}
                      </ActionButton>
                    )}
                    {reveal &&
                      (detail.store_request ||
                        detail.rider_request ||
                        detail.utensils_needed ||
                        detail.memo) && (
                        <dl className="rinfo rinfo--req">
                          {detail.store_request && (
                            <div>
                              <dt>가게 요청</dt>
                              <dd>{detail.store_request}</dd>
                            </div>
                          )}
                          {detail.rider_request && (
                            <div>
                              <dt>배달 요청</dt>
                              <dd>{detail.rider_request}</dd>
                            </div>
                          )}
                          {detail.utensils_needed && (
                            <div>
                              <dt>수저</dt>
                              <dd>필요</dd>
                            </div>
                          )}
                          {detail.memo && (
                            <div>
                              <dt>메모</dt>
                              <dd>{detail.memo}</dd>
                            </div>
                          )}
                        </dl>
                      )}
                  </div>

                  <div className="lookup__items">
                    <h3>주문 내역</h3>
                    <table className="rtable">
                      <tbody>
                        {detail.items.map((item, index) => (
                          <tr key={item.id}>
                            <td>
                              <div className="rtable__item">
                                {assistant ? (
                                  <LineTarget
                                    name={item.name}
                                    index={index}
                                    disabled={!target}
                                    selected={selectedItem === item.id}
                                    toggle={() =>
                                      selectItem(selectedItem === item.id ? null : item.id)
                                    }
                                  />
                                ) : (
                                  <span className="rtable__name">{item.name}</span>
                                )}
                                <span className="num rtable__qty">×{item.quantity}</span>
                                <span className="num rtable__amount">
                                  {formatWon(item.line_total)}
                                </span>
                              </div>
                              {item.selected_options.map((o) => (
                                <div
                                  key={`${o.option_group_id}-${o.option_id}-${o.name}`}
                                  className="rtable__opt"
                                >
                                  <span>
                                    {o.name}
                                    {o.quantity > 1 && ` ×${o.quantity}`}
                                  </span>
                                  <span className="num">{formatDelta(o.price_delta)}</span>
                                </div>
                              ))}
                              {item.quantity > 1 && (
                                <div className="rtable__opt">개당 {formatWon(item.unit_price)}</div>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {detail.adjustments.length > 0 && (
                      <dl className="breakdown breakdown--receipt">
                        <div>
                          <dt>메뉴</dt>
                          <dd className="num">{formatWon(detail.items_total)}</dd>
                        </div>
                        {detail.adjustments.map((a) => (
                          <div key={a.kind + a.name}>
                            <dt>{a.name}</dt>
                            <dd className="num">
                              {a.kind === "discount" ? "−" : "+"}
                              {formatWon(a.amount)}
                            </dd>
                          </div>
                        ))}
                      </dl>
                    )}
                  </div>
                </article>
              </div>
              <div className="inspector-foot">
                <footer className="receipt__total">
                  <span>주문 합계</span>
                  <span className="num">{formatWon(detail.total)}</span>
                </footer>
                {paymentCheck && (
                  <div role="status">
                    {paymentCheck instanceof ApiError && (
                      <Notice tone="error">{errorMessage(paymentCheck)}</Notice>
                    )}
                    {paymentCheck === "checking" && "수금 상태를 확인하고 있어요…"}
                    {paymentCheck === "unknown" && (
                      <Notice tone="error">
                        수금 결과를 확인할 수 없어요. 다시 받기 전에 상태를 확인해 주세요.
                      </Notice>
                    )}
                    {paymentCheck === "unpaid" && (
                      <Notice tone="error">
                        미수로 확인됐어요. 실제 수금 내역을 확인한 뒤 다시 기록해 주세요.
                      </Notice>
                    )}
                    {paymentCheck === "paid" && "이미 수금된 주문으로 확인됐어요."}
                  </div>
                )}
                <div className="receipt__pay">
                  {paymentCheck === "unknown" ? (
                    <ActionButton
                      size="medium"
                      variant="neutralWeak"
                      disabled={paying}
                      onClick={() => void checkPayment(detail.id)}
                    >
                      수금 상태 다시 확인
                    </ActionButton>
                  ) : cancelled ? (
                    "취소"
                  ) : (
                    paymentCheck !== "checking" && <PayCell o={detail} />
                  )}
                  {!api.local &&
                    paymentCheck !== "unknown" &&
                    paymentCheck !== "checking" &&
                    !cancelled &&
                    detail.payment_status === "unpaid" &&
                    (pendingMethod ? (
                      <span className="receipt__payact">
                        <ActionButton
                          size="medium"
                          variant="neutralWeak"
                          disabled={paying}
                          onClick={() => setPendingMethod(null)}
                        >
                          취소
                        </ActionButton>
                        <ActionButton
                          size="medium"
                          variant="brandSolid"
                          disabled={paying}
                          onClick={() => void markPaid(pendingMethod)}
                        >
                          {paying
                            ? "기록 중…"
                            : `${detail.order_no}번 ${formatWon(detail.total)} ${PAYMENT_LABEL[pendingMethod]} 수금 확정`}
                        </ActionButton>
                      </span>
                    ) : (
                      <span className="receipt__payact">
                        {(["card", "cash", "transfer"] as const).map((m) => (
                          <ActionButton
                            key={m}
                            variant={detail.payment_method === m ? "brandSolid" : "neutralWeak"}
                            size="medium"
                            disabled={paying}
                            onClick={() => setPendingMethod(m)}
                          >
                            {PAYMENT_LABEL[m]} 받음
                          </ActionButton>
                        ))}
                      </span>
                    ))}
                </div>

                <div className="inspector-actions">
                  {api.desk && !kitchen && detail.id === selected && (
                    <RegisteredOrder
                      key={api.desk.session + detail.id}
                      order={detail.id}
                      number={detail.order_no}
                      desk={api.desk}
                    />
                  )}
                  {cancellation && (
                    <ActionButton
                      size="medium"
                      variant="neutralWeak"
                      disabled={
                        !!targetOrder ||
                        (!cancelled &&
                          (!canEdit ||
                            detail.status !== "accepted" ||
                            detail.payment_status !== "unpaid"))
                      }
                      onClick={() => {
                        setTargetOrder(detail);
                        showOrder(null);
                      }}
                    >
                      {cancelled ? "취소 이력" : "주문 취소"}
                    </ActionButton>
                  )}
                  <ActionButton
                    size="medium"
                    variant="neutralWeak"
                    disabled={paying || cancelled}
                    onClick={() => {
                      setReveal(false);
                      setContactVisible(false);
                      setPreview(true);
                    }}
                  >
                    출력 보기
                  </ActionButton>
                  <ActionButton
                    size="medium"
                    variant="brandSolid"
                    disabled={!canEdit}
                    onClick={() => showOrder(detail.id, true)}
                  >
                    주문 수정
                  </ActionButton>
                </div>
              </div>
              {preview && !cancelled && (
                <ReceiptPreview order={detail} close={() => setPreview(false)} />
              )}
            </>
          )}
        </section>
      )}
      {targetOrder && cancellation && (
        <CancelWindow
          order={targetOrder}
          service={cancellation}
          close={() => setTargetOrder(null)}
          refresh={() => {
            setCancelRevision((n) => n + 1);
            refreshOrders();
          }}
        />
      )}
      {editing && detail && (
        <DialogRoot open>
          <DialogPositioner className="edit-layer">
            <DialogContent className="edit-shell" aria-label={"#" + detail.order_no + " 주문 수정"}>
              <OrderEditor
                order={detail}
                contact={current?.contact_masked}
                cancel={() => closeEditor()}
                finish={(fresh) => {
                  if (fresh) {
                    confirmPayment(api, fresh);
                    closeEditor(fresh);
                  } else {
                    setEditRequested(false);
                    setDetail(null);
                    setReload((n) => n + 1);
                  }
                  refreshOrders();
                }}
              />
            </DialogContent>
          </DialogPositioner>
        </DialogRoot>
      )}
    </div>
  );
}
