import hours from "../../../../../fixtures/mvp/store-hours.json";
import type { AppOrder } from "./platform";
import { validBooking } from "./kitchen";
import type { Order, OrderSummary, MenuItem } from "../../shared/api/types";

export type Product = {
  sku: string;
  name: string;
  price: number;
  soldOut: boolean;
  simple: boolean;
};
export type Line = {
  sku: string | null;
  name: string;
  price: number;
  quantity: number;
  cancelled: number;
  options: string[];
};
export type Ticket = {
  id: string;
  label: string;
  version: number;
  lines: Line[];
  stage: "대기" | "조리 중" | "완료";
  booking?: { at: number; lead: number } | null;
  app?: AppOrder;
  payment: null | "현금" | "카드" | "선결제";
};
export type Shift = { storeId: string; manager: boolean; menu: Product[]; orders: Ticket[] };
export type Action =
  | { type: "notify"; id: string; version: number; fail: boolean }
  | { type: "advance"; id: string; version: number; from: "대기" | "조리 중" }
  | { type: "reserve"; id: string; version: number; at: number | null; lead: number; now: number }
  | { type: "role"; manager: boolean }
  | { type: "menu"; sku: string; price: number; soldOut: boolean }
  | { type: "sell"; id: string; sku: string; quantity: number }
  | { type: "copy"; order: Ticket }
  | { type: "adjust"; id: string; version: number; line: number; delta: 1 | -1 }
  | { type: "collect"; id: string; version: number; method: "현금" | "카드" };

const samples: Product[] = [
  { sku: "combo", name: "콤비네이션 L", price: 23900, soldOut: false, simple: true },
  { sku: "beef", name: "불고기 R", price: 19900, soldOut: false, simple: true },
  { sku: "pasta", name: "토마토 스파게티", price: 6500, soldOut: false, simple: true },
];
export function initial(catalog: MenuItem[] = [], storeId = hours.shift.storeId): Shift {
  return {
    storeId,
    manager: false,
    orders: [],
    menu: [
      ...samples,
      ...catalog.map((m) => ({
        sku: m.id,
        name: m.name,
        price: m.price.amount,
        soldOut: m.sale_status !== "on_sale",
        simple: m.option_group_ids.length === 0,
      })),
    ],
  };
}
export const subtotal = (line: { price: number; quantity: number }) => line.price * line.quantity;
export const canAdd = (order: Ticket, product: Product) =>
  !product.soldOut &&
  valid(amount(order) + product.price) &&
  order.lines.reduce((n, l) => n + l.quantity, 0) < 99;
export const canRemove = (order: Ticket, line: Line) =>
  line.quantity > 0 && amount(order) > line.price;
// ADR-027 시연 가정. 운영 취소 승인·폐기·환불 및 일별 집계에는 사용하지 않는다.
export function amount(order: Ticket) {
  return order.lines.reduce((total, line) => total + subtotal(line), 0);
}
export const valid = (n: number) => Number.isSafeInteger(n) && n > 0 && n <= 2147483647;
export function copyOrder(
  order: Order,
  row: Pick<OrderSummary, "id" | "business_date" | "order_no">,
): Ticket | null {
  if (
    order.id !== row.id ||
    order.business_date !== row.business_date ||
    order.order_no !== row.order_no ||
    order.channel !== "pos" ||
    order.fulfillment_type !== "takeout" ||
    order.status !== "accepted" ||
    order.payment_status !== "unpaid" ||
    order.adjustments.length > 0
  )
    return null;
  const ticket: Ticket = {
    id: order.id,
    label: "포장 " + order.order_no + "번",
    version: order.version,
    payment: null,
    stage: "대기",
    lines: order.items.map((i) => ({
      sku: i.menu_item_id,
      name: i.name,
      quantity: i.quantity,
      cancelled: 0,
      price: i.unit_price.amount,
      options: i.selected_options.map((o) => o.name + " × " + o.quantity),
    })),
  };
  return valid(order.total.amount) && amount(ticket) === order.total.amount ? ticket : null;
}

export function reduce(state: Shift, action: Action): Shift {
  switch (action.type) {
    case "role":
      return { ...state, manager: action.manager };
    case "menu": {
      if (!state.manager || !valid(action.price) || !state.menu.some((m) => m.sku === action.sku))
        return state;
      return {
        ...state,
        menu: state.menu.map((m) =>
          m.sku === action.sku ? { ...m, price: action.price, soldOut: action.soldOut } : m,
        ),
      };
    }
    case "sell": {
      const product = state.menu.find((item) => item.sku === action.sku);
      if (
        !product?.simple ||
        product.soldOut ||
        !valid(product.price) ||
        !valid(action.quantity) ||
        action.quantity > 99 ||
        !valid(action.quantity * product.price)
      )
        return state;
      const { name, sku, price } = product;
      return reduce(state, {
        type: "copy",
        order: {
          id: action.id,
          label: "시연 " + (state.orders.length + 1) + "번",
          version: 1,
          payment: null,
          stage: "대기",
          lines: [{ sku, name, price, quantity: action.quantity, cancelled: 0, options: [] }],
        },
      });
    }
    case "copy": {
      const { app } = action.order;
      if (
        app &&
        (app.storeId !== state.storeId ||
          action.order.payment !== "선결제" ||
          !app.external.trim() ||
          state.orders.some(
            (o) =>
              o.app?.storeId === app.storeId &&
              o.app.channel === app.channel &&
              o.app.external === app.external,
          ))
      )
        return state;
      return state.orders.some((o) => o.id === action.order.id)
        ? state
        : { ...state, orders: [action.order, ...state.orders] };
    }
  }
  const order = state.orders.find((o) => o.id === action.id);
  if (!order || order.version !== action.version) return state;
  const next = { ...order, version: order.version + 1 };
  if (action.type === "notify") {
    if (
      !order.app ||
      order.stage !== "완료" ||
      order.app.delivery === "전송됨" ||
      (action.fail && order.app.delivery === "실패")
    )
      return state;
    next.app = { ...order.app, delivery: action.fail ? "실패" : "전송됨" };
  } else if (action.type === "advance") {
    if (order.stage === "완료" || order.stage !== action.from) return state;
    next.stage = action.from === "대기" ? "조리 중" : "완료";
    next.booking = null;
  } else if (action.type === "reserve") {
    const { at, lead, now } = action;
    if (order.stage !== "대기" || (at !== null && !validBooking(at, lead, now))) return state;
    next.booking = at === null ? null : { at, lead };
  } else if (order.payment) return state;
  else if (action.type === "collect") {
    if (!valid(amount(order))) return state;
    next.payment = action.method;
  } else {
    if (order.stage !== "대기") return state;
    const target = order.lines[action.line];
    if (!target || ![-1, 1].includes(action.delta)) return state;
    const lines = [...order.lines];
    if (action.delta === -1) {
      if (!canRemove(order, target)) return state;
      lines[action.line] = {
        ...target,
        quantity: target.quantity - 1,
        cancelled: target.cancelled + 1,
      };
    } else {
      const product = state.menu.find((item) => item.sku === target.sku);
      if (!product?.simple || product.soldOut || target.options.length || !canAdd(order, product))
        return state;
      if (product.price === target.price)
        lines[action.line] = { ...target, quantity: target.quantity + 1 };
      else {
        const current = lines.findIndex(
          (l) => l.sku === target.sku && l.price === product.price && !l.options.length,
        );
        const line = lines[current];
        if (line) lines[current] = { ...line, quantity: line.quantity + 1 };
        else lines.push({ ...target, quantity: 1, price: product.price, cancelled: 0 });
      }
    }
    next.lines = lines;
    if (!valid(amount(next))) return state;
  }
  return { ...state, orders: state.orders.map((o) => (o === order ? next : o)) };
}
