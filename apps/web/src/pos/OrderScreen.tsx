import { ActionButton, SearchInput } from "@seed-design/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import { useSettings } from "../shared/settings";
import { useGridFit } from "../shared/useFit";
import { NetworkError } from "../shared/api/client";
import type {
  Customer,
  CustomerDetail,
  FulfillmentType,
  MenuGroup,
  MenuItem,
  Order,
  OrderCreateRequest,
  OrderCreated,
  PaymentMethod,
  SelectedOptionInput,
} from "../shared/api/types";
import {
  formatDay,
  formatDelta,
  formatPhone,
  formatWon,
  FULFILLMENT_LABEL,
  PAYMENT_LABEL,
} from "../shared/format";
import { errorMessage, Icon, Notice, Stepper } from "../shared/ui";
import { buildBoard } from "./board";
import { addLine, type CartLine, changeQuantity, toRequest } from "./cart";
import { CustomerDialog, type GuestContact } from "./CustomerDialog";
import { OptionSheet } from "./OptionSheet";
import { type Extras, ExtrasDialog, type Requests, RequestDialog } from "./TicketDialogs";
import { useQuote } from "./useQuote";

type Menu = { groups: MenuGroup[]; items: MenuItem[] };
type PlacedOrder = OrderCreated & { fulfillment_type: FulfillmentType };

type Submit =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; order: PlacedOrder }
  | { status: "error"; error: unknown };

const TEXT_SCALE = { normal: 1, large: 1.15, xlarge: 1.3 } as const;
const TABLES = ["홀 1", "홀 2", "홀 3", "홀 4", "홀 5", "홀 6", "홀 7", "홀 8"];
const POS_PAYMENTS: PaymentMethod[] = ["card", "cash", "transfer"];
const NO_REQUESTS: Requests = { store: "", rider: "", utensils: false };
const NO_EXTRAS: Extras = { deliveryFee: 0, discount: 0 };

/** 다른 화면(전화 수신 창, 손님 관리)에서 "이 손님 주문 받기"를 누르면 들어오는 값. */
export interface Intake {
  nonce: number;
  customer: Customer | GuestContact;
  reorder?: Order;
}

export function OrderScreen({
  onOrderPlaced,
  intake = null,
  menuVersion = 0,
  active = true,
  onLabel,
  onClose,
}: {
  onOrderPlaced: (order: PlacedOrder) => void;
  intake?: Intake | null;
  /** 메뉴 관리에서 고치면 올라간다. 메뉴판을 다시 불러온다. */
  menuVersion?: number;
  /** 보이는 주문서만 F키를 받는다. */
  active?: boolean;
  /** 창 탭 이름(손님 이름). */
  onLabel?: (label: string | null) => void;
  onClose?: () => void;
}) {
  const api = useApi();
  const [settings] = useSettings();
  const scale = TEXT_SCALE[settings.textSize];
  const tilesRef = useRef<HTMLDivElement>(null);
  const [menu, setMenu] = useState<Menu | null>(null);
  const tileHeight = Math.round(102 * scale);
  const fit = useGridFit(tilesRef, {
    maxCols: settings.tileCols,
    minTileWidth: Math.round(184 * scale),
    tileHeight,
    gap: 8,
    ready: menu !== null,
  });
  const pageSize = fit.cols * fit.rows;
  const [menuError, setMenuError] = useState<unknown>(null);
  const [reload, setReload] = useState(0);
  const [groupId, setGroupId] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [optionFor, setOptionFor] = useState<MenuItem | null>(null);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [kind, setKind] = useState<FulfillmentType>("takeout");
  const [table, setTable] = useState("");
  const [customer, setCustomer] = useState<Intake["customer"] | null>(null);
  const [address, setAddress] = useState({ address: "", detail: "", originalDetail: "" });
  const [requests, setRequests] = useState<Requests>(NO_REQUESTS);
  const [extras, setExtras] = useState<Extras>(NO_EXTRAS);
  const [payment, setPayment] = useState<{ method: PaymentMethod | null; paid: boolean }>({
    method: null,
    paid: false,
  });
  const [custInfo, setCustInfo] = useState<CustomerDetail | null>(null);
  const [dialog, setDialog] = useState<"customer" | "requests" | "extras" | null>(null);
  const [submit, setSubmit] = useState<Submit>({ status: "idle" });
  // 같은 주문서를 다시 보내면(연결 끊김 뒤 재시도) 같은 멱등 키를 쓴다.
  const idempotency = useRef<{ body: string; key: string } | null>(null);

  useEffect(() => {
    let current = true;
    setMenuError(null);
    Promise.all([api.listMenuGroups(), api.listMenuItems()]).then(
      ([groups, items]) => {
        if (!current) return;
        setMenu({ groups, items });
        setGroupId((prev) => prev ?? groups[0]?.id ?? null);
      },
      (error: unknown) => current && setMenuError(error),
    );
    return () => {
      current = false;
    };
  }, [api, reload, menuVersion]);

  const adjustments = useMemo(
    () => [
      ...(kind === "delivery" && extras.deliveryFee > 0
        ? [{ kind: "delivery_fee" as const, name: "배달비", amount: extras.deliveryFee }]
        : []),
      ...(extras.discount > 0
        ? [{ kind: "discount" as const, name: "할인", amount: extras.discount }]
        : []),
    ],
    [kind, extras],
  );
  const request = useMemo((): OrderCreateRequest | null => {
    if (!cart.length) return null;
    const delivery = kind === "delivery";
    return {
      ...toRequest(cart, customer?.id === null ? (customer.memo ?? "") : ""),
      fulfillment_type: kind,
      ...(kind === "dine_in" && table ? { table_label: table } : {}),
      ...(customer?.id ? { customer_id: customer.id } : {}),
      ...(customer && (delivery || !customer.id)
        ? {
            contact: {
              phone: customer.phone,
              ...(customer.id === null ? { customer_name: customer.name } : {}),
              ...(delivery
                ? { address: address.address.trim(), address_detail: address.detail.trim() }
                : { address: customer.address, address_detail: customer.address_detail }),
            },
          }
        : {}),
      ...(requests.store.trim() ? { store_request: requests.store.trim() } : {}),
      ...(delivery && requests.rider.trim() ? { rider_request: requests.rider.trim() } : {}),
      ...(requests.utensils ? { utensils_needed: true } : {}),
      ...(adjustments.length ? { adjustments } : {}),
      ...(payment.method ? { payment_method: payment.method } : {}),
      payment_status: payment.paid ? "paid" : "unpaid",
    };
  }, [cart, kind, table, customer, address, requests, adjustments, payment]);
  const quoteBody = useMemo(
    () =>
      request ? { items: request.items, ...(adjustments.length ? { adjustments } : {}) } : null,
    [request, adjustments],
  );
  const quote = useQuote(quoteBody);
  const board = useMemo(
    () =>
      menu
        ? buildBoard(
            menu.groups,
            menu.items.filter((m) => !(settings.hideSoldOut && m.sale_status === "sold_out")),
          )
        : [],
    [menu, settings.hideSoldOut],
  );
  const category = board.find((c) => c.id === groupId) ?? board[0];
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const categoryTiles = query
    ? board
        .flatMap((group) => group.tiles)
        .filter((tile) => tile.variants.some(({ item }) => item.name.toLowerCase().includes(query)))
    : (category?.tiles ?? []);
  const pageCount = Math.max(1, Math.ceil(categoryTiles.length / pageSize));
  const page = Math.min(pageIndex, pageCount - 1);
  const tiles = categoryTiles.slice(page * pageSize, (page + 1) * pageSize);

  // 접수 중에는 주문서를 잠근다. 보낸 내용과 화면이 어긋나지 않게(성공하면 주문서를 비우므로).
  const locked = submit.status === "sending";

  function selectGroup(id: string) {
    setSearch("");
    setGroupId(id);
    setPageIndex(0);
  }

  function pick(item: MenuItem) {
    if (locked || item.sale_status === "sold_out") return;
    if (item.option_group_ids.length > 0) setOptionFor(item);
    else add(item, [], 1);
  }

  function add(item: MenuItem, options: SelectedOptionInput[], quantity: number) {
    setCart((prev) => addLine(prev, item.id, options, quantity));
    setSubmit({ status: "idle" });
  }

  function chooseCustomer(c: Intake["customer"] | null) {
    setCustomer(c);
    onLabel?.(c ? (c.name ?? formatPhone(c.phone)) : null);
    const detail = c?.address_detail ?? "";
    setAddress({ address: c?.address ?? "", detail, originalDetail: detail });
    setSubmit({ status: "idle" });
  }

  // 콜신저 "구매정보": 고른 손님의 주문 횟수·누적·미수·자주 시킨 메뉴·최근 주문.
  const customerId = customer?.id;
  useEffect(() => {
    setCustInfo(null);
    if (!customerId) return;
    let current = true;
    api.getCustomer(customerId).then(
      (d) => current && setCustInfo(d),
      () => {},
    );
    return () => {
      current = false;
    };
  }, [api, customerId]);

  async function reorderById(id: string) {
    try {
      reorderFrom(await api.getOrder(id));
    } catch (e) {
      setSubmit({ status: "error", error: e });
    }
  }

  // 다른 화면에서 손님을 골라 넘겨주면 그 손님으로 주문서를 연다. 주소가 있으면 배달로.
  const intakeNonce = intake?.nonce;
  useEffect(() => {
    if (!intake) return;
    chooseCustomer(intake.customer);
    if (intake.reorder) {
      reorderFrom(intake.reorder);
    } else if (intake.customer.address) {
      setKind("delivery");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intakeNonce]);

  /** 지난 주문을 같은 메뉴·옵션으로 다시 담는다. 지금 메뉴에 없거나 품절이면 뺀다. */
  function reorderFrom(order: Order) {
    setKind(order.fulfillment_type);
    setCart((prev) =>
      order.items.reduce((acc, item) => {
        const current = menu?.items.find((m) => m.id === item.menu_item_id);
        if (!item.menu_item_id || (menu && (!current || current.sale_status === "sold_out"))) {
          return acc;
        }
        const options = item.selected_options
          .filter((o) => o.option_id)
          .map((o) => ({
            option_id: o.option_id!,
            ...(o.quantity > 1 ? { quantity: o.quantity } : {}),
          }));
        return addLine(acc, item.menu_item_id, options, item.quantity);
      }, prev),
    );
    setSubmit({ status: "idle" });
  }

  function resetInfo() {
    chooseCustomer(null);
    setTable("");
    setRequests(NO_REQUESTS);
    setExtras(NO_EXTRAS);
    setPayment({ method: null, paid: false });
  }

  async function placeOrder() {
    if (!request) return;
    const body = JSON.stringify(request);
    if (idempotency.current?.body !== body) {
      idempotency.current = { body, key: crypto.randomUUID() };
    }
    setSubmit({ status: "sending" });
    try {
      const created = await api.createOrder(request, idempotency.current.key);
      // 접수 방식은 제출한 주문서의 표시값이다. 완료 알림에 상세 조회가 필요 없다.
      const order: PlacedOrder = {
        ...created,
        fulfillment_type: request.fulfillment_type ?? "takeout",
      };
      idempotency.current = null;
      setCart([]);
      resetInfo();
      setSubmit({ status: "done", order });
      onOrderPlaced(order);
    } catch (error) {
      setSubmit({ status: "error", error });
    }
  }

  const quoted = quote.status === "ok" ? quote.quote : null;
  const shownQuote = quoted ?? (quote.status === "loading" ? quote.previous : null);
  const blocker =
    kind === "delivery" && !customer
      ? "배달: 손님 번호 필요"
      : kind === "delivery" && !address.address.trim()
        ? "배달: 주소 필요"
        : null;
  const canSubmit = Boolean(request && quoted && !blocker && submit.status !== "sending");
  const requestText = [
    requests.store.trim(),
    kind === "delivery" ? requests.rider.trim() : "",
    requests.utensils ? "수저 넣기" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const extrasText = adjustments
    .map((a) => `${a.name} ${a.kind === "discount" ? "−" : "+"}${a.amount.toLocaleString("ko-KR")}`)
    .join(" · ");
  const lineCount = cart.reduce((sum, l) => sum + l.quantity, 0);

  const shortPrice = (amount: number) => amount.toLocaleString("ko-KR");
  const submitLabel =
    submit.status === "sending"
      ? "접수 중…"
      : `${FULFILLMENT_LABEL[kind]}${kind === "dine_in" && table ? ` ${table.replace("홀 ", "")}` : ""} 주문 접수`;
  const fkeys: {
    key: string;
    label: string;
    sub: string;
    on?: boolean;
    warn?: boolean;
    run: () => void;
  }[] = [
    {
      key: "F1",
      label: "손님",
      sub: customer ? (customer.name ?? formatPhone(customer.phone).slice(-4)) : "",
      on: Boolean(customer),
      run: () => setDialog("customer"),
    },
    {
      key: "F2",
      label: "요청",
      sub: requestText,
      on: Boolean(requestText),
      run: () => setDialog("requests"),
    },
    {
      key: "F3",
      label: "할인",
      sub: extrasText,
      on: Boolean(extrasText),
      run: () => setDialog("extras"),
    },
    ...POS_PAYMENTS.map((m, i) => ({
      key: `F${4 + i}`,
      label: PAYMENT_LABEL[m],
      sub: "",
      on: payment.method === m,
      run: () => setPayment((p) => ({ ...p, method: p.method === m ? null : m })),
    })),
    {
      key: "F7",
      label: "수금 상태",
      sub: payment.paid ? "받음" : "미수",
      on: !payment.paid,
      warn: !payment.paid,
      run: () => setPayment((p) => ({ ...p, paid: !p.paid })),
    },
    {
      key: "F8",
      label: "주문 초기화",
      sub: "",
      run: () => {
        setCart([]);
        resetInfo();
        setSubmit({ status: "idle" });
      },
    },
  ];

  // 전용 단말기처럼 F1~F8로도 누른다. 창이 떠 있거나 입력 중이면 쓰지 않는다.
  const fkeysRef = useRef(fkeys);
  fkeysRef.current = fkeys;
  const keyBlocked = Boolean(dialog || optionFor || locked || !active);
  const submitRef = useRef<() => void>(() => {});
  submitRef.current = () => {
    if (canSubmit) void placeOrder();
  };
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    if (keyBlocked) return;
    function onKey(event: KeyboardEvent) {
      // 상단 팝업 뒤에서 주문 단축키가 실행되지 않게 한다.
      if (document.querySelector('.topmenu[aria-expanded="true"]')) return;
      const target = event.target as HTMLElement | null;
      if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) return;
      if (event.key === "F11" || event.key === "F12") {
        event.preventDefault();
        if (event.key === "F11") submitRef.current();
        else closeRef.current?.();
        return;
      }
      const hit = fkeysRef.current.find((k) => k.key === event.key);
      if (!hit) return;
      event.preventDefault();
      hit.run();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [keyBlocked]);

  return (
    <div className="pos">
      <nav className="rail" aria-label="메뉴 분류">
        {board.map((c) => (
          <button
            key={c.id}
            type="button"
            className="rail__btn"
            aria-pressed={!query && c.id === category?.id}
            onClick={() => selectGroup(c.id)}
          >
            {c.label}
          </button>
        ))}
      </nav>

      <section className="board" aria-label="메뉴">
        {menuError ? (
          <div className="pad">
            <Notice
              tone="error"
              action={
                <ActionButton
                  variant="neutralWeak"
                  size="small"
                  onClick={() => setReload((n) => n + 1)}
                >
                  다시 불러오기
                </ActionButton>
              }
            >
              메뉴를 불러오지 못했어요. {errorMessage(menuError)}
            </Notice>
          </div>
        ) : !menu ? (
          <p className="muted pad">불러오는 중…</p>
        ) : (
          <>
            <header className="pager">
              <span className="pager__info" aria-live="polite">
                {query ? "검색 결과" : category?.label}{" "}
                <span className="num">{categoryTiles.length}</span>
              </span>
              {pageCount > 1 && (
                <span className="pager__ctl">
                  <button
                    type="button"
                    className="pager__btn"
                    aria-label="이전 메뉴 페이지"
                    disabled={page === 0}
                    onClick={() => setPageIndex(page - 1)}
                  >
                    <Icon name="left" />
                  </button>
                  <span className="pager__num" aria-live="polite">
                    {page + 1} / {pageCount}
                  </span>
                  <button
                    type="button"
                    className="pager__btn"
                    aria-label="다음 메뉴 페이지"
                    disabled={page >= pageCount - 1}
                    onClick={() => setPageIndex(page + 1)}
                  >
                    <Icon name="right" />
                  </button>
                </span>
              )}
              <SearchInput.Root
                className="menu-search"
                value={search}
                onValueChange={(value) => {
                  setSearch(value);
                  setPageIndex(0);
                }}
              >
                <Icon name="search" size={18} />
                <SearchInput.Input aria-label="전체 메뉴 검색" placeholder="전체 메뉴 검색" />
                <SearchInput.ClearButton aria-label="검색어 지우기">
                  <Icon name="close" size={18} />
                </SearchInput.ClearButton>
              </SearchInput.Root>
            </header>
            <div
              className="tiles"
              ref={tilesRef}
              style={{
                gridTemplateColumns: `repeat(${fit.cols}, minmax(0, 1fr))`,
                gridAutoRows: `${tileHeight}px`,
              }}
            >
              {tiles.length === 0 && (
                <p className="board__empty muted">{query ? "검색 결과 없음" : "메뉴 없음"}</p>
              )}
              {tiles.map((tile) => {
                const single = tile.variants.length === 1 && tile.variants[0]!.size === null;
                const allOut = tile.variants.every((v) => v.item.sale_status === "sold_out");
                if (single) {
                  const item = tile.variants[0]!.item;
                  return (
                    <button
                      key={tile.key}
                      type="button"
                      className="tile"
                      data-sold-out={allOut || undefined}
                      disabled={allOut || locked}
                      onClick={() => pick(item)}
                    >
                      <span className="tile__name">{item.name}</span>
                      <span className="tile__foot">
                        {allOut ? (
                          <span className="tile__mark">품절</span>
                        ) : (
                          item.option_group_ids.length > 0 && (
                            <span className="tile__mark">옵션</span>
                          )
                        )}
                        <span className="tile__price num">{shortPrice(item.price.amount)}</span>
                      </span>
                    </button>
                  );
                }
                return (
                  <div
                    key={tile.key}
                    className="tile tile--sizes"
                    data-sold-out={allOut || undefined}
                  >
                    <span className="tile__heading">
                      <span className="tile__name">{tile.name}</span>
                      {!allOut &&
                        tile.variants.some(({ item }) => item.option_group_ids.length > 0) && (
                          <span className="tile__mark">옵션</span>
                        )}
                    </span>
                    <span className="sizes">
                      {tile.variants.map(({ size, item }) => {
                        const out = item.sale_status === "sold_out";
                        return (
                          <button
                            key={item.id}
                            type="button"
                            className="size"
                            aria-label={`${item.name} ${formatWon(item.price)}${out ? " 품절" : ""}`}
                            disabled={out || locked}
                            onClick={() => pick(item)}
                          >
                            <span className="size__k">{size}</span>
                            <span className="size__p num">
                              {out ? "품절" : shortPrice(item.price.amount)}
                            </span>
                          </button>
                        );
                      })}
                    </span>
                  </div>
                );
              })}
            </div>
          </>
        )}
      </section>

      <aside className="ticket" aria-label="현재 주문">
        <div className="kind" role="radiogroup" aria-label="주문 방식">
          {(["delivery", "takeout", "dine_in"] as const).map((k) => (
            <button
              key={k}
              type="button"
              role="radio"
              className="kind__btn"
              aria-checked={kind === k}
              disabled={locked}
              onClick={() => {
                setKind(k);
                setSubmit({ status: "idle" });
              }}
            >
              {FULFILLMENT_LABEL[k]}
            </button>
          ))}
        </div>

        <section className="who" aria-label="손님">
          {kind === "dine_in" && (
            <div className="tables" role="radiogroup" aria-label="테이블">
              {TABLES.map((t) => (
                <button
                  key={t}
                  type="button"
                  role="radio"
                  className="tables__btn"
                  aria-checked={table === t}
                  onClick={() => setTable(table === t ? "" : t)}
                >
                  {t.replace("홀 ", "")}
                </button>
              ))}
            </div>
          )}
          {customer ? (
            <div className="who__card">
              <div className="who__line">
                <Icon name="user" size={18} />
                <strong className="who__name">{customer.name ?? "이름 없음"}</strong>
                <span className="who__phone num">{formatPhone(customer.phone)}</span>
                <span className="who__tag">
                  {customer.id === null
                    ? "이번 주문만"
                    : customer.order_count > 0
                      ? `${customer.order_count}회`
                      : "신규"}
                </span>
                <button
                  type="button"
                  className="who__change"
                  disabled={locked}
                  onClick={() => setDialog("customer")}
                >
                  바꾸기
                </button>
                <button
                  type="button"
                  className="icon-btn icon-btn--sm"
                  aria-label="손님 빼기"
                  disabled={locked}
                  onClick={() => chooseCustomer(null)}
                >
                  <Icon name="close" size={16} />
                </button>
              </div>
              {kind === "delivery" && (
                <div className="who__addr">
                  <Icon name="pin" size={16} />
                  <input
                    className="who__input"
                    aria-label="배달 주소"
                    placeholder="이번 주문 배달 주소"
                    value={address.address}
                    onChange={(e) => {
                      const next = e.target.value;
                      setAddress((prev) => ({
                        ...prev,
                        address: next,
                        detail:
                          next.trim() === prev.address.trim()
                            ? prev.detail
                            : next.trim() === customer.address?.trim()
                              ? prev.originalDetail
                              : "",
                      }));
                    }}
                  />
                  <input
                    className="who__input who__input--detail"
                    aria-label="상세 주소"
                    placeholder="동·호수"
                    value={address.detail}
                    onChange={(e) => {
                      const detail = e.target.value;
                      setAddress((prev) => ({
                        ...prev,
                        detail,
                        originalDetail:
                          prev.address.trim() === customer.address?.trim()
                            ? detail
                            : prev.originalDetail,
                      }));
                    }}
                  />
                </div>
              )}
              {customer.memo && <p className="who__memo">{customer.memo}</p>}
              {custInfo && custInfo.id === customer.id && (
                <div className="buy" aria-label="구매정보">
                  <p className="buy__line">
                    주문 {custInfo.order_count}회 · 누적 {formatWon(custInfo.total_spent)}
                    {custInfo.unpaid_total.amount > 0 && (
                      <span className="buy__unpaid">
                        {" "}
                        · 미수 {formatWon(custInfo.unpaid_total)}
                      </span>
                    )}
                  </p>
                  {custInfo.top_items.length > 0 && (
                    <p className="buy__line buy__top">
                      자주{" "}
                      {custInfo.top_items
                        .slice(0, 3)
                        .map((t) => `${t.name} ×${t.quantity}`)
                        .join(", ")}
                    </p>
                  )}
                  {custInfo.recent_orders.slice(0, 2).map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      className="buy__recent"
                      disabled={locked}
                      onClick={() => void reorderById(o.id)}
                    >
                      <span className="num">{formatDay(o.ordered_at)}</span>
                      <span className="buy__menu">
                        {o.item_lines.map((l) => l.name).join(", ")}
                      </span>
                      <span className="num">{formatWon(o.total)}</span>
                      <span className="buy__again">다시</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          ) : (
            <button
              type="button"
              className="who__find"
              disabled={locked}
              data-need={kind === "delivery" || undefined}
              onClick={() => setDialog("customer")}
            >
              <Icon name="phone" size={18} />
              {kind === "delivery" ? "손님 번호 (배달 필수)" : "손님 번호"}
            </button>
          )}
        </section>

        <header className="ticket__head">
          <h2 className="ticket__title">
            주문서{lineCount > 0 && <span className="ticket__count">{lineCount}개</span>}
          </h2>
          {cart.length > 0 && (
            <ActionButton
              variant="ghost"
              size="medium"
              disabled={locked}
              onClick={() => {
                setCart([]);
                setSubmit({ status: "idle" });
              }}
            >
              메뉴만 비우기
            </ActionButton>
          )}
        </header>

        <div className="ticket__lines">
          {submit.status === "done" && cart.length === 0 && (
            <div className="pad-sm">
              <Notice tone="done">
                {`접수 완료 · ${submit.order.order_no}번 ${FULFILLMENT_LABEL[submit.order.fulfillment_type]} · ${formatWon(submit.order.total)}`}
              </Notice>
            </div>
          )}
          {cart.length === 0 && submit.status !== "done" && (
            <div className="ticket__empty">
              <Icon name="receipt" size={32} />
              담은 메뉴 없음
            </div>
          )}
          {cart.length === 0 ? null : (
            <ul className="lines">
              {cart.map((line, index) => {
                const priced = shownQuote?.items[index];
                const name =
                  priced?.name ?? menu?.items.find((m) => m.id === line.menu_item_id)?.name ?? "";
                return (
                  <li key={line.key} className="line">
                    <span className="line__name">{name}</span>
                    <Stepper
                      size="sm"
                      label={name}
                      value={line.quantity}
                      disabled={locked}
                      onChange={(q) => {
                        setCart((prev) => changeQuantity(prev, line.key, q));
                        setSubmit({ status: "idle" });
                      }}
                    />
                    <span className="line__total num">
                      {priced ? formatWon(priced.line_total) : "—"}
                    </span>
                    {priced && priced.selected_options.length > 0 && (
                      <ul className="line__opts">
                        {priced.selected_options.map((o) => (
                          <li key={`${o.option_group_id}-${o.option_id}`}>
                            <span>
                              ㄴ {o.name}
                              {o.quantity > 1 && ` ×${o.quantity}`}
                            </span>
                            <span className="num">{formatDelta(o.price_delta)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <footer className="ticket__foot">
          {quote.status === "error" && <Notice tone="error">{errorMessage(quote.error)}</Notice>}
          {submit.status === "error" &&
            (submit.error instanceof NetworkError ? (
              <Notice tone="warn">
                연결이 끊겨 저장 여부를 확인하지 못했어요. 다시 누르면 같은 주문으로 확인해요(두 번
                저장되지 않아요).
              </Notice>
            ) : (
              <Notice tone="error">{errorMessage(submit.error)}</Notice>
            ))}
          {shownQuote && shownQuote.adjustments.length > 0 && (
            <dl className="breakdown">
              <div>
                <dt>메뉴</dt>
                <dd className="num">{formatWon(shownQuote.items_total)}</dd>
              </div>
              {shownQuote.adjustments.map((a) => (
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
          <div className="ticket__sum">
            <span>
              합계
              <span className="ticket__pay" data-unpaid={!payment.paid || undefined}>
                {payment.method ? PAYMENT_LABEL[payment.method] : "결제 미선택"} ·{" "}
                {payment.paid ? "받음" : "미수"}
              </span>
            </span>
            <span className="ticket__sum-value num" aria-live="polite">
              {shownQuote ? formatWon(shownQuote.total) : "0원"}
            </span>
          </div>
          {blocker && cart.length > 0 && <p className="ticket__hint">{blocker}</p>}
        </footer>
      </aside>

      <div className="fkeys" role="toolbar" aria-label="주문 기능">
        {fkeys.map((k) => (
          <button
            key={k.key}
            type="button"
            className="fkey"
            aria-pressed={k.on ?? undefined}
            data-warn={k.warn || undefined}
            disabled={locked}
            onClick={k.run}
          >
            <span className="fkey__label">{k.label}</span>
            <span className="fkey__sub">
              {k.key === "F7" ? `${k.key} · ${k.sub}` : k.sub || k.key}
            </span>
          </button>
        ))}
      </div>
      <button type="button" className="go" disabled={!canSubmit} onClick={placeOrder}>
        {submitLabel}
        <span className="go__key">F11</span>
      </button>

      {dialog === "customer" && (
        <CustomerDialog
          onGuest={(guest) => {
            chooseCustomer(guest);
            if (guest.address && kind === "takeout" && !cart.length) setKind("delivery");
            setDialog(null);
          }}
          onClose={() => setDialog(null)}
          onPick={(c, reorder) => {
            chooseCustomer(c);
            if (reorder) reorderFrom(reorder);
            else if (c.address && kind === "takeout" && cart.length === 0) setKind("delivery");
            setDialog(null);
          }}
        />
      )}
      {dialog === "requests" && (
        <RequestDialog
          value={requests}
          delivery={kind === "delivery"}
          onClose={() => setDialog(null)}
          onApply={(v) => {
            setRequests(v);
            setDialog(null);
          }}
        />
      )}
      {dialog === "extras" && (
        <ExtrasDialog
          value={extras}
          delivery={kind === "delivery"}
          onClose={() => setDialog(null)}
          onApply={(v) => {
            setExtras(v);
            setDialog(null);
          }}
        />
      )}
      {optionFor && (
        <OptionSheet
          menuItemId={optionFor.id}
          onClose={() => setOptionFor(null)}
          onAdd={(options, quantity) => {
            add(optionFor, options, quantity);
            setOptionFor(null);
          }}
        />
      )}
    </div>
  );
}
