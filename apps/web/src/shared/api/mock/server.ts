import hours from "../../../../../../fixtures/mvp/store-hours.json";
import { isCanonicalUuid } from "../../uuid";
import { mockClosing } from "./closing";
// 가짜 백엔드. 계약 경로를 그대로 받는 fetch 대용 함수라서, 실제 서버가 생기면
// createApiClient의 fetch만 window.fetch로 바꾸면 된다. 데이터는 메모리에만 있고 새로고침하면 사라진다.
// 메뉴는 fixtures/seed/pizzanews-menu.json(개발용 시드)을 쓴다.

import pizzaSets from "../../../../../../fixtures/seed/pizzanews-sets.json";
import seed from "../../../../../../fixtures/seed/pizzanews-menu.json";
import type {
  Adjustment,
  CatalogPlan,
  PizzaPriceQuoteRequest,
  Customer,
  CustomerDetail,
  FulfillmentType,
  MenuGroup,
  MenuItem,
  MenuItemDetail,
  Option,
  OptionGroup,
  Order,
  OrderChannel,
  OrderCreateRequest,
  OrderCreated,
  OrderDaySummary,
  OrderItem,
  OrderEditItem,
  OrderItemInput,
  OrderPatch,
  OrderSummary,
  PaymentMethod,
  Problem,
} from "../types";
import { type Catalog, MockProblem, priceLine, won } from "./pricing";

/** Mock 매장 ID. 실제 매장 문맥은 access 모듈(기반 PR)이 정한다. */
export const MOCK_STORE_ID = hours.mock.storeId;
export const MOCK_STORE_NAME: string = seed.store.name;

const SEEDED_AT = "2026-12-16T00:00:00Z";
// ADR-005의 한국 시간만 지원한다. 다른 시간대 설정은 거절한다.
const KST_OFFSET_MS = 9 * 60 * 60 * 1000;

/** 계약 3-2절 제안: 영업일 전체 건수·합계, 채널별·시간대(한국 시각)별 묶음. 서버가 계산한다. */
function summarize(ofDay: Order[], firstHour: number): OrderDaySummary {
  const byChannel = new Map<OrderChannel, { count: number; amount: number }>();
  const byHour = new Map<number, { count: number; amount: number }>();
  for (const o of ofDay) {
    const hour = new Date(new Date(o.ordered_at).getTime() + KST_OFFSET_MS).getUTCHours();
    for (const [map, key] of [
      [byChannel, o.channel],
      [byHour, hour],
    ] as const) {
      const cur = (map as Map<unknown, { count: number; amount: number }>).get(key) ?? {
        count: 0,
        amount: 0,
      };
      cur.count += 1;
      cur.amount += o.total.amount;
      (map as Map<unknown, { count: number; amount: number }>).set(key, cur);
    }
  }
  const fulfillment = new Map<FulfillmentType, { count: number; amount: number }>();
  for (const o of ofDay) {
    const cur = fulfillment.get(o.fulfillment_type) ?? { count: 0, amount: 0 };
    cur.count += 1;
    cur.amount += o.total.amount;
    fulfillment.set(o.fulfillment_type, cur);
  }
  const unpaid = ofDay.filter((o) => o.payment_status === "unpaid");
  return {
    order_count: ofDay.length,
    total: won(ofDay.reduce((sum, o) => sum + o.total.amount, 0)),
    by_channel: CHANNELS.filter((c) => byChannel.has(c)).map((channel) => ({
      channel,
      order_count: byChannel.get(channel)!.count,
      total: won(byChannel.get(channel)!.amount),
    })),
    by_hour: [...byHour.entries()]
      .sort(([a], [b]) => ((a - firstHour + 24) % 24) - ((b - firstHour + 24) % 24))
      .map(([hour, v]) => ({ hour, order_count: v.count, total: won(v.amount) })),
    by_fulfillment: FULFILLMENT_TYPES.filter((f) => fulfillment.has(f)).map((f) => ({
      fulfillment_type: f,
      order_count: fulfillment.get(f)!.count,
      total: won(fulfillment.get(f)!.amount),
    })),
    unpaid: {
      order_count: unpaid.length,
      total: won(unpaid.reduce((sum, o) => sum + o.total.amount, 0)),
    },
  };
}

const FULFILLMENT_TYPES: FulfillmentType[] = ["delivery", "takeout", "dine_in"];
const PAYMENT_METHODS: PaymentMethod[] = ["card", "cash", "transfer", "platform_prepaid", "other"];
const ADJUSTMENT_KINDS = ["discount", "delivery_fee", "packaging_fee", "other_fee"];

/** 번호는 숫자만 남긴다(계약 3-3절). */
function phoneDigits(phone: string): string {
  return phone.replace(/\D/g, "");
}

/** 목록용으로 가린 연락처(D09 전 임시 규칙): 이름 첫 글자, 번호 끝 4자리, 주소의 동 이름. */
function maskContact(contact: Order["contact"]): OrderSummary["contact_masked"] {
  if (!contact) return null;
  const name = contact.customer_name;
  const digits = contact.phone ? phoneDigits(contact.phone) : "";
  const dong = contact.address?.split(" ").find((w) => /[동읍면리가]$/.test(w)) ?? null;
  return {
    customer_name: name ? `${name.slice(0, 1)}${"*".repeat(Math.max(1, name.length - 1))}` : null,
    phone_last4: digits ? digits.slice(-4) : null,
    address_short: dong,
  };
}

const CHANNELS: OrderChannel[] = ["pos", "baemin", "coupang_eats", "yogiyo", "ddangyo"];

interface MockServerOptions {
  store?: Readonly<typeof hours.mock>;
  /** 응답 지연(ms). 화면의 로딩 상태를 보려고 둔다. 테스트는 0. */
  latencyMs?: number;
  now?: () => Date;
}

interface StoredReply {
  bodyHash: string;
  status?: number;
  body?: unknown;
}

const ORDER_FIELDS = new Set([
  "items",
  "memo",
  "fulfillment_type",
  "table_label",
  "customer_id",
  "contact",
  "store_request",
  "rider_request",
  "utensils_needed",
  "adjustments",
  "payment_method",
  "payment_status",
]);
const CONTACT_FIELDS = new Set(["customer_name", "phone", "address", "address_detail"]);
const CUSTOMER_FIELDS = new Set(["phone", "name", "address", "address_detail", "memo"]);
const ITEM_FIELDS = new Set(["menu_item_id", "quantity", "options"]);
const EDIT_FIELDS = new Set([...ITEM_FIELDS, "order_item_id"]);
const ADJUSTMENT_FIELDS = new Set(["kind", "name", "amount"]);
const OPTION_FIELDS = new Set(["option_id", "quantity"]);

function validation(detail: string): MockProblem {
  return new MockProblem(422, "VALIDATION_FAILED", "요청 형식이 맞지 않아요", detail);
}

function page<T>(all: T[], url: URL) {
  const limit = Number(url.searchParams.get("limit") ?? "50");
  if (!Number.isInteger(limit) || limit < 1 || limit > 100) {
    throw validation("limit은 1~100이어야 해요.");
  }
  const cursor = url.searchParams.get("cursor");
  const start = cursor ? Number(atob(cursor)) : 0;
  const items = all.slice(start, start + limit);
  const next = start + limit < all.length ? btoa(String(start + limit)) : null;
  return { items, next_cursor: next };
}

// HTTP IDs are parsed before lookup. Device records and event frames stay strict.
function orderUuid(value: unknown): string {
  if (typeof value !== "string") throw validation("식별자를 확인해 주세요.");
  let id: string;
  if (value.startsWith("urn:uuid:")) id = value.slice(9);
  else if (value.startsWith("{") && value.endsWith("}")) id = value.slice(1, -1);
  else
    id = value.replace(
      /^([a-f0-9]{8})([a-f0-9]{4})([a-f0-9]{4})([a-f0-9]{4})([a-f0-9]{12})$/i,
      "$1-$2-$3-$4-$5",
    );
  id = id.toLowerCase();
  if (!isCanonicalUuid(id)) throw validation("식별자를 확인해 주세요.");
  return id;
}

// Pydantic strips Unicode White_Space, unlike JS trim (U+0085 and U+FEFF).
function tableLabel(value: unknown): string {
  return typeof value === "string"
    ? value.replace(/^\p{White_Space}+|\p{White_Space}+$/gu, "")
    : "";
}

function checkOrderBody(raw: unknown, editing = false): OrderCreateRequest {
  if (typeof raw !== "object" || raw === null) throw validation("본문이 비어 있어요.");
  const body = raw as Record<string, unknown>;
  const unknownKeys = (obj: object, allowed: Set<string>) =>
    Object.keys(obj).filter((k) => !allowed.has(k));
  const extra = unknownKeys(body, ORDER_FIELDS);
  if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
  if (!Array.isArray(body.items) || body.items.length === 0) {
    throw validation("메뉴를 하나 이상 담아 주세요.");
  }
  for (const item of body.items as Record<string, unknown>[]) {
    if (
      !item ||
      typeof item !== "object" ||
      (item.options !== undefined && !Array.isArray(item.options))
    )
      throw validation("메뉴와 옵션을 확인해 주세요.");
    const itemExtra = unknownKeys(item, editing ? EDIT_FIELDS : ITEM_FIELDS);
    if (itemExtra.length) throw validation(`받지 않는 필드가 있어요: ${itemExtra.join(", ")}`);
    item.menu_item_id = orderUuid(item.menu_item_id);
    if (editing && item.order_item_id !== undefined)
      item.order_item_id = orderUuid(item.order_item_id);
    const q = item.quantity;
    if (typeof q !== "number" || !Number.isInteger(q) || q < 1 || q > 99) {
      throw validation("수량은 1~99개예요.");
    }
    const selected = new Set<string>();
    for (const option of (item.options as Record<string, unknown>[] | undefined) ?? []) {
      if (
        !option ||
        typeof option !== "object" ||
        (option.quantity !== undefined &&
          (typeof option.quantity !== "number" ||
            !Number.isInteger(option.quantity) ||
            option.quantity < 1 ||
            option.quantity > 10))
      )
        throw validation("옵션을 확인해 주세요.");
      const id = orderUuid(option.option_id);
      if (selected.has(id)) throw validation("같은 옵션은 수량으로 입력해 주세요.");
      selected.add(id);
      option.option_id = id;
      const optExtra = unknownKeys(option, OPTION_FIELDS);
      if (optExtra.length) throw validation(`받지 않는 필드가 있어요: ${optExtra.join(", ")}`);
    }
  }
  if (
    body.memo !== undefined &&
    (typeof body.memo !== "string" || Array.from(body.memo).length > 200)
  ) {
    throw validation("메모는 200자까지 쓸 수 있어요.");
  }
  const { fulfillment_type: fulfillment = "takeout" } = body;
  if (!FULFILLMENT_TYPES.includes(fulfillment as FulfillmentType)) {
    throw validation("주문 방식은 배달·포장·홀 중 하나예요.");
  }
  for (const key of ["store_request", "rider_request"] as const) {
    const v = body[key];
    if (v !== undefined && (typeof v !== "string" || Array.from(v).length > 500)) {
      throw validation("요청사항은 500자까지 쓸 수 있어요.");
    }
  }
  if (
    body.rider_request !== undefined &&
    fulfillment !== "delivery" &&
    !(editing && body.rider_request === "")
  ) {
    throw validation("배달 요청은 배달 주문에만 쓸 수 있어요.");
  }
  if (body.table_label !== undefined) {
    if (fulfillment !== "dine_in") throw validation("테이블은 홀 주문에만 쓸 수 있어요.");
    const label = tableLabel(body.table_label);
    if (!label || Array.from(label).length > 10) {
      throw validation("테이블 이름은 1~10자예요.");
    }
  }
  if (body.customer_id !== undefined) body.customer_id = orderUuid(body.customer_id);
  if (body.contact !== undefined) {
    if (typeof body.contact !== "object" || body.contact === null || Array.isArray(body.contact))
      throw validation("연락처 형식이 맞지 않아요.");
    const extra = unknownKeys(body.contact, CONTACT_FIELDS);
    if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
  }
  const contact = (body.contact ?? {}) as Record<string, unknown>;
  if (
    fulfillment === "delivery" &&
    ["phone", "address"].some(
      (key) =>
        !(body.customer_id && contact[key] === undefined) && !String(contact[key] ?? "").trim(),
    )
  ) {
    throw validation("배달 주문은 손님 번호와 주소가 필요해요.");
  }
  if (Object.values(contact).some((v) => v != null && typeof v !== "string"))
    throw validation("연락처 형식을 확인해 주세요.");
  if (contact.phone != null) {
    const digits = phoneDigits(String(contact.phone));
    if (!/^[0-9 -]+$/.test(String(contact.phone)) || digits.length < 8 || digits.length > 12)
      throw validation("전화번호를 확인해 주세요.");
  }
  if (body.utensils_needed !== undefined && typeof body.utensils_needed !== "boolean") {
    throw validation("수저 여부는 예/아니오예요.");
  }
  const { adjustments = [] } = body;
  if (!Array.isArray(adjustments)) throw validation("할인·추가 금액 목록을 확인해 주세요.");
  for (const adj of adjustments as Record<string, unknown>[]) {
    if (
      !adj ||
      typeof adj !== "object" ||
      Array.isArray(adj) ||
      unknownKeys(adj, ADJUSTMENT_FIELDS).length ||
      typeof adj.kind !== "string" ||
      !ADJUSTMENT_KINDS.includes(adj.kind) ||
      typeof adj.name !== "string" ||
      adj.name.length < 1 ||
      Array.from(adj.name).length > 40 ||
      typeof adj.amount !== "number" ||
      !Number.isInteger(adj.amount) ||
      adj.amount < 0
    ) {
      throw validation("할인·추가 금액 형식이 맞지 않아요.");
    }
  }
  if (
    body.payment_method !== undefined &&
    !PAYMENT_METHODS.includes(body.payment_method as PaymentMethod)
  ) {
    throw validation("결제 방식을 확인해 주세요.");
  }
  if (
    body.payment_status !== undefined &&
    body.payment_status !== "paid" &&
    body.payment_status !== "unpaid"
  ) {
    throw validation("수금 상태는 받음·미수 중 하나예요.");
  }
  return body as unknown as OrderCreateRequest;
}

function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (value && typeof value === "object") {
    const entries = Object.entries(value).sort(([a], [b]) => a.localeCompare(b));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonical(v)}`).join(",")}}`;
  }
  return JSON.stringify(value);
}

// 연습용 요청 원문을 재시도 기록에 복사하지 않는다.
async function requestDigest(path: string, body: unknown): Promise<string> {
  const data = new TextEncoder().encode(canonical([path, body]));
  const hash = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(hash)).join(",");
}

export function createMockServer(options: MockServerOptions = {}) {
  const { storeId: activeStore, timeZone, cutoff } = options.store ?? hours.mock;
  if (
    !/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(activeStore) ||
    timeZone !== "Asia/Seoul" ||
    !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(cutoff)
  ) {
    throw Error("잘못된 합성 매장 설정");
  }
  const firstHour = Number(cutoff.slice(0, 2));
  const startOffset = (firstHour * 60 + Number(cutoff.slice(3))) * 60_000 - KST_OFFSET_MS;
  const businessDate = (at: Date) =>
    new Date(at.getTime() - startOffset).toISOString().slice(0, 10);
  const latency = options.latencyMs ?? 0;
  const now = options.now ?? (() => new Date());

  const stamp = { version: 1, created_at: SEEDED_AT, updated_at: SEEDED_AT };
  const menuGroups: MenuGroup[] = seed.menu_groups
    .map((g) => ({ ...g, ...stamp }))
    .sort((a, b) => a.sort_order - b.sort_order);
  const optionGroups = new Map<string, OptionGroup>(
    seed.option_groups.map((g) => [
      g.id,
      {
        ...g,
        price_rule: g.price_rule as OptionGroup["price_rule"],
        options: g.options.map((o) => ({ ...o, price_delta: { ...o.price_delta } }) as Option),
        ...stamp,
      },
    ]),
  );
  const menuItems: MenuItem[] = seed.menu_items
    .map(({ description: _description, ...m }) => ({ ...m, ...stamp }) as MenuItem)
    .sort((a, b) => a.sort_order - b.sort_order);
  const catalog: Catalog = {
    menuItems: new Map(menuItems.map((m) => [m.id, m])),
    optionGroups,
  };

  const orders: Order[] = [];
  const revisions = new Map<string, Order[]>();
  const cancelled = new Map<string, { reason: string; at: string; history: Order[] }>();
  function ensureActive(id: string) {
    if (cancelled.has(id))
      throw new MockProblem(
        412,
        "VERSION_CONFLICT",
        "취소된 주문",
        "취소된 주문은 변경할 수 없습니다.",
      );
  }
  function hasCollection(order: Order) {
    return (
      order.payment_status === "paid" ||
      revisions.get(order.id)?.some((prior) => prior.payment_status === "paid")
    );
  }
  const cancellation: import("../../practice").Cancellation = {
    has(id) {
      return cancelled.has(id);
    },
    get(id) {
      const record = cancelled.get(id);
      return record && structuredClone(record);
    },
    cancel(id, version, reason, approved) {
      const index = orders.findIndex((o) => o.id === id);
      const order = orders[index];
      ensureActive(id);
      if (
        !order ||
        order.version !== version ||
        order.payment_status !== "unpaid" ||
        hasCollection(order) ||
        order.status !== "accepted" ||
        approved !== true ||
        !reason.trim() ||
        reason.length > 100
      )
        throw new Error("취소 불가");
      const next = { ...order, version: version + 1 };
      cancelled.set(id, {
        reason: reason.trim(),
        at: now().toISOString(),
        history: [...(revisions.get(id) ?? []), order, next],
      });
      orders[index] = next;
    },
  };
  function remember(order: Order) {
    revisions.set(order.id, [...(revisions.get(order.id) ?? []), order]);
  }
  const customers: Customer[] = [];
  // Practice sessions stand in for actors. Keep only the scope digest.
  const catalogReplies = new Map<string, { bodyHash: string; result?: MenuGroup | MenuItem }>();
  function catalogReceipt(scope: string, raw: unknown) {
    const bodyHash = canonical(raw);
    const previous = catalogReplies.get(scope);
    if (previous && previous.bodyHash !== bodyHash)
      throw new MockProblem(
        422,
        "IDEMPOTENCY_KEY_REUSED",
        "같은 키로 다른 요청을 보냈어요",
        "새 요청에는 새 키를 사용하세요.",
      );
    if (previous) return previous;
    const receipt: { bodyHash: string; result?: MenuGroup | MenuItem } = { bodyHash };
    catalogReplies.set(scope, receipt);
    return receipt;
  }
  // 단일 연습 매장·사용자. 주문은 다른 업무와 키를 공유하지 않는다.
  const orderReceipts = new Map<string, { bodyHash: string; result?: OrderCreated }>();
  const receipts = new Map<string, StoredReply>();

  /** 합계 = 메뉴 합 + 더하는 조정 − 할인(계약 3-3절). 0 미만이면 거부. */
  function quote(body: OrderCreateRequest) {
    const items = body.items.map((item) => priceLine(catalog, item));

    const adjustments: Adjustment[] = (body.adjustments ?? []).map((a) => ({
      kind: a.kind,
      name: a.name,
      amount: won(a.amount),
    }));
    return { items, adjustments, ...totals(items, adjustments) };
  }

  function totals(items: { line_total: OrderItem["line_total"] }[], adjustments: Adjustment[]) {
    const itemsTotal = items.reduce((sum, i) => sum + i.line_total.amount, 0);
    const total = adjustments.reduce(
      (sum, a) => sum + (a.kind === "discount" ? -a.amount.amount : a.amount.amount),
      itemsTotal,
    );
    if (total < 0) {
      throw new MockProblem(
        422,
        "ADJUSTMENT_INVALID",
        "할인이 너무 커요",
        "할인이 주문 금액보다 클 수 없어요.",
      );
    }
    return { items_total: won(itemsTotal), total: won(total) };
  }

  const clean = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : null);

  function customerStats(c: Customer): Customer {
    const mine = orders.filter((o) => o.customer_id === c.id && !cancelled.has(o.id));
    return {
      ...c,
      order_count: mine.length,
      total_spent: won(mine.reduce((sum, o) => sum + o.total.amount, 0)),
      unpaid_total: won(
        mine
          .filter((o) => o.payment_status === "unpaid")
          .reduce((sum, o) => sum + o.total.amount, 0),
      ),
      last_ordered_at: mine.reduce<string | null>(
        (last, o) => (!last || o.ordered_at > last ? o.ordered_at : last),
        null,
      ),
    };
  }

  function addCustomer(
    input: {
      phone: string;
      name?: unknown;
      address?: unknown;
      address_detail?: unknown;
      memo?: unknown;
    },
    at: Date,
  ): Customer {
    const stampAt = at.toISOString();
    const customer: Customer = {
      id: crypto.randomUUID(),
      phone: phoneDigits(input.phone),
      name: clean(input.name),
      address: clean(input.address),
      address_detail: clean(input.address_detail),
      memo: clean(input.memo),
      order_count: 0,
      total_spent: won(0),
      unpaid_total: won(0),
      last_ordered_at: null,
      version: 1,
      created_at: stampAt,
      updated_at: stampAt,
    };
    customers.push(customer);
    return customer;
  }

  // 고객 등록은 POST /customers에서만 한다. 주문은 명부를 변경하지 않는다.
  function resolveCustomer(body: OrderCreateRequest): Customer | null {
    if (!body.customer_id) return null;
    const found = customers.find((c) => c.id === body.customer_id);
    if (!found)
      throw new MockProblem(
        422,
        "CUSTOMER_NOT_FOUND",
        "손님을 찾을 수 없어요",
        "손님을 다시 골라 주세요.",
      );
    return found;
  }

  function contactSnapshot(body: OrderCreateRequest, customer: Customer | null) {
    const given = body.contact ?? {};
    const address =
      given.address === undefined ? (customer?.address ?? null) : clean(given.address);
    // 주소가 달라졌을 때 이전 건물의 동·호수가 따라오지 않게 한다.
    const detail =
      given.address_detail !== undefined
        ? clean(given.address_detail)
        : address === customer?.address
          ? customer.address_detail
          : null;
    const phone =
      given.phone === undefined
        ? (customer?.phone ?? null)
        : given.phone
          ? phoneDigits(given.phone)
          : null;
    if (body.fulfillment_type === "delivery" && (!address || !phone))
      throw validation("배달 주문은 손님 번호와 주소가 필요해요.");
    const customer_name =
      given.customer_name === undefined ? (customer?.name ?? null) : clean(given.customer_name);
    return customer_name || phone || address || detail
      ? { customer_name, phone, address, address_detail: detail }
      : null;
  }

  function nextOrderNo(date: string) {
    return (
      orders.reduce((max, o) => (o.business_date === date ? Math.max(max, o.order_no) : max), 0) + 1
    );
  }

  function buildOrder(
    body: OrderCreateRequest,
    at: Date,
    extra: {
      channel?: Order["channel"];
      actor?: Order["created_by"];
      customer?: Customer | null;
    } = {},
  ): Order {
    const customer = extra.customer !== undefined ? extra.customer : resolveCustomer(body);
    const contact = contactSnapshot(body, customer);
    const priced = quote(body);
    const date = businessDate(at);
    const fulfillment = body.fulfillment_type ?? "takeout";
    const paid = body.payment_status === "paid";
    return {
      id: crypto.randomUUID(),
      order_no: nextOrderNo(date),
      status: "accepted",
      channel: extra.channel ?? "pos",
      fulfillment_type: fulfillment,
      table_label: fulfillment === "dine_in" ? tableLabel(body.table_label) || null : null,
      customer_id: customer?.id ?? null,
      contact,
      store_request: clean(body.store_request),
      rider_request: fulfillment === "delivery" ? clean(body.rider_request) : null,
      utensils_needed: body.utensils_needed ?? false,
      items: priced.items.map((i) => ({ id: crypto.randomUUID(), ...i })),
      items_total: priced.items_total,
      adjustments: priced.adjustments,
      total: priced.total,
      payment_method: body.payment_method ?? null,
      payment_status: paid ? "paid" : "unpaid",
      paid_at: paid ? at.toISOString() : null,
      memo: body.memo?.trim() ? body.memo.trim() : null,
      ordered_at: at.toISOString(),
      business_date: date,
      created_by: extra.actor ?? {
        actor_type: "user",
        actor_id: "00000000-0000-4000-8000-0000000000a1",
      },
      version: 1,
    };
  }

  function createOrder(body: OrderCreateRequest): OrderCreated {
    const order = buildOrder(body, now());
    orders.unshift(order);
    const { id, order_no, status, total, ordered_at, business_date, version } = order;
    return {
      id,
      order_no,
      status,
      channel: "pos",
      total: { ...total },
      ordered_at,
      business_date,
      version,
    };
  }

  // 원 주문의 줄 ID와 메뉴·옵션 구성을 모두 확인한다. 가격과 품절 여부는 추가분만 조회한다.
  function priceEdit(order: Order, inputs: OrderEditItem[], expectedTotal?: number) {
    const remaining = new Map(order.items.map((i) => [i.id, i]));
    const stored: OrderItem[] = [];
    const preview = inputs.map((input) => {
      const previous =
        input.order_item_id === undefined ? undefined : remaining.get(input.order_item_id);
      if (input.order_item_id !== undefined && !previous)
        throw validation("기존 주문 항목을 확인해 주세요.");
      if (previous) remaining.delete(previous.id);
      const optionKey = (opts: { option_id: string | null; quantity?: number }[]) =>
        canonical(opts.map((o) => [o.option_id, o.quantity ?? 1]).sort());
      const same =
        previous &&
        previous.menu_item_id === input.menu_item_id &&
        optionKey(previous.selected_options) === optionKey(input.options ?? []);
      const kept = same ? Math.min(previous.quantity, input.quantity) : 0;
      const parts: OrderItem[] = [];
      if (previous && kept)
        parts.push({
          ...previous,
          quantity: kept,
          line_total: won(previous.unit_price.amount * kept),
        });
      if (input.quantity > kept) {
        const current = priceLine(catalog, { ...input, quantity: input.quantity - kept });
        const first = parts[0];
        if (
          first &&
          first.name === current.name &&
          first.unit_price.amount === current.unit_price.amount &&
          canonical(first.selected_options) === canonical(current.selected_options)
        ) {
          first.quantity = input.quantity;
          first.line_total = won(first.unit_price.amount * first.quantity);
        } else {
          parts.push({ id: crypto.randomUUID(), ...current });
        }
      }
      stored.push(...parts);
      const { name, selected_options } = parts[0]!;
      return {
        name,
        selected_options,
        line_total: won(parts.reduce((n, i) => n + i.line_total.amount, 0)),
      };
    });
    const priced = { stored, preview, ...totals(stored, order.adjustments) };
    if (expectedTotal !== undefined && priced.total.amount !== expectedTotal)
      throw new MockProblem(
        409,
        "QUOTE_CHANGED",
        "견적 변경",
        "금액이 달라졌어요. 다시 확인해 주세요.",
      );
    if (hasCollection(order)) {
      if (priced.total.amount !== order.total.amount)
        throw new MockProblem(
          409,
          "PAID_TOTAL_CHANGED",
          "수금 이력",
          "수금 이력이 있어 합계 금액을 바꿀 수 없어요.",
        );
      throw new MockProblem(
        409,
        "PAID_ITEMS_LOCKED",
        "수금 이력",
        "수금 이력이 있어 금액이 같아도 메뉴를 바꿀 수 없어요.",
      );
    }
    return priced;
  }

  function editOrder(order: Order, raw: unknown): Order {
    const allowed = [
      "items",
      "expected_total",
      "memo",
      "store_request",
      "rider_request",
      "utensils_needed",
    ];
    if (
      !raw ||
      typeof raw !== "object" ||
      !Object.keys(raw).length ||
      Object.keys(raw).some((key) => !allowed.includes(key))
    )
      throw validation("수정할 항목을 확인해 주세요.");
    const { items, expected_total, ...notes } = raw as OrderPatch;
    if ((items === undefined) !== (expected_total === undefined))
      throw validation("메뉴와 견적을 함께 확인해 주세요.");
    checkOrderBody(
      {
        ...notes,
        fulfillment_type: order.fulfillment_type,
        customer_id: order.customer_id ?? undefined,
        contact: order.contact ?? undefined,
        items:
          items === undefined
            ? order.items.map((i) => ({ menu_item_id: i.menu_item_id, quantity: i.quantity }))
            : items,
      },
      true,
    );
    const next = { ...order, version: order.version + 1 };
    if (items !== undefined) {
      if (
        typeof expected_total !== "number" ||
        !Number.isInteger(expected_total) ||
        expected_total < 0
      )
        throw validation("견적 금액을 확인해 주세요.");
      const priced = priceEdit(order, items, expected_total);
      next.items = priced.stored;
      next.items_total = priced.items_total;
      next.total = priced.total;
    }
    for (const key of ["memo", "store_request", "rider_request"] as const)
      if (key in notes) next[key] = clean(notes[key]);
    if (notes.utensils_needed !== undefined) next.utensils_needed = notes.utensils_needed;
    return next;
  }

  function toSummary(o: Order): OrderSummary {
    return {
      id: o.id,
      order_no: o.order_no,
      status: o.status,
      channel: o.channel,
      fulfillment_type: o.fulfillment_type,
      table_label: o.table_label,
      payment_method: o.payment_method,
      payment_status: o.payment_status,
      customer_id: o.customer_id,
      contact_masked: maskContact(o.contact),
      has_note: [o.memo, o.store_request, o.rider_request].some((note) => !!note?.trim()),
      total: o.total,
      item_count: o.items.reduce((sum, i) => sum + i.quantity, 0),
      item_lines: o.items.map((i) => ({
        name: i.name,
        quantity: i.quantity,
        option_names: i.selected_options.map((s) =>
          s.quantity > 1 ? `${s.name} ×${s.quantity}` : s.name,
        ),
      })),
      ordered_at: o.ordered_at,
      business_date: o.business_date,
    };
  }

  function findCustomer(id: string) {
    const found = customers.find((c) => c.id === id);
    if (!found)
      throw new MockProblem(404, "CUSTOMER_NOT_FOUND", "손님이 없어요", "손님을 찾을 수 없어요.");
    return found;
  }

  function checkCustomerBody(raw: unknown, partial: boolean) {
    if (typeof raw !== "object" || raw === null) throw validation("본문이 비어 있어요.");
    const body = raw as Record<string, unknown>;
    const extra = Object.keys(body).filter(
      (k) => !CUSTOMER_FIELDS.has(k) || (partial && k === "phone"),
    );
    if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
    if (!partial) {
      const digits = phoneDigits(String(body.phone ?? ""));
      if (digits.length < 8 || digits.length > 12) throw validation("전화번호를 확인해 주세요.");
      if (customers.some((c) => c.phone === digits)) {
        throw new MockProblem(
          409,
          "CUSTOMER_PHONE_TAKEN",
          "이미 있는 번호예요",
          "같은 번호의 손님이 이미 있어요.",
        );
      }
    }
    for (const [k, v] of Object.entries(body)) {
      if (v !== null && (typeof v !== "string" || v.length > (k === "memo" ? 200 : 100))) {
        throw validation("손님 정보가 너무 길어요.");
      }
    }
    return body;
  }

  async function route(method: string, url: URL, headers: Headers, rawBody: unknown) {
    const match = url.pathname.match(/^\/v1\/stores\/([^/]+)(\/.*)$/);
    if (!match) throw new MockProblem(404, "NOT_FOUND", "없는 주소예요", url.pathname);
    const [, storeId, path] = match;
    if (storeId !== activeStore) {
      throw new MockProblem(
        404,
        "STORE_NOT_FOUND",
        "매장을 찾을 수 없어요",
        "매장을 확인해 주세요.",
      );
    }

    if (method === "POST" && path === "/catalog/pizza-prices/quote") {
      const body = rawBody as PizzaPriceQuoteRequest;
      const ids = body?.menu_item_ids;
      const inc = body?.increase;
      if (
        !Array.isArray(ids) ||
        !ids.length ||
        new Set(ids).size !== ids.length ||
        inc?.currency !== "KRW" ||
        !Number.isSafeInteger(inc.amount) ||
        inc.amount <= 0
      )
        throw validation("메뉴와 인상액을 확인하세요.");
      // Only the original single pizzas in the training fixture have a known size.
      const sizes = new Map([
        ["a2fb16c0-703e-576f-92eb-b778239388a2", "레귤러"],
        ["a1f9a574-2953-5f2d-a2ca-7cfccd5beacd", "라지"],
        ["f2aa7afd-f012-592a-be34-e3f93c48258c", "패밀리"],
      ]);
      const plan: CatalogPlan = {
        store_id: activeStore,
        increase: inc,
        items: ids.map((id) => {
          const original = seed.menu_items.find((m) => m.id === id);
          const item = catalog.menuItems.get(id);
          const size = sizes.get(original?.menu_group_id ?? "");
          if (
            !item ||
            !size ||
            item.menu_group_id !== original?.menu_group_id ||
            !Number.isSafeInteger(item.price.amount + inc.amount)
          )
            throw validation("연습 매장의 피자 본품만 선택하세요.");
          return {
            menu_item_id: id,
            version: item.version,
            price: item.price,
            new_price: won(item.price.amount + inc.amount),
            sale_status: item.sale_status,
            new_sale_status: item.sale_status,
            channel: "연습 매장",
            size,
          };
        }),
      };
      return [200, plan];
    }
    if (method === "POST" && path === "/closing/preview")
      return [200, mockClosing(rawBody, activeStore)];
    if (method === "GET" && path === "/menu-groups") return [200, page(menuGroups, url)];
    if (method === "GET" && path === "/menu-items") {
      const status = url.searchParams.get("sale_status");
      const list = status ? menuItems.filter((m) => m.sale_status === status) : menuItems;
      return [200, page(list, url)];
    }
    const menuMatch = path!.match(/^\/menu-items\/([^/]+)$/);
    if (method === "GET" && menuMatch) {
      const menu = catalog.menuItems.get(menuMatch[1]!);
      if (!menu) {
        throw new MockProblem(
          404,
          "MENU_ITEM_NOT_FOUND",
          "메뉴가 없어요",
          "메뉴를 찾을 수 없어요.",
        );
      }
      const detail: MenuItemDetail = {
        ...menu,
        option_groups: menu.option_group_ids.map((id) => optionGroups.get(id)!),
      };
      return [200, detail];
    }

    const groupMatch = path!.match(/^\/menu-groups\/([^/]+)$/);
    const groupName = (value: unknown) => {
      const name = typeof value === "string" ? value.trim() : "";
      if (name.length < 1 || name.length > 40) throw validation("분류 이름은 1~40자예요.");
      if (menuGroups.some((g) => g.name === name)) throw validation("같은 이름의 분류가 있어요.");
      return name;
    };
    if (method === "POST" && path === "/menu-groups") {
      const key = headers.get("Idempotency-Key");
      if (!key || key.length > 64) {
        throw new MockProblem(
          400,
          "IDEMPOTENCY_KEY_REQUIRED",
          "멱등 키가 필요해요",
          "Idempotency-Key 헤더는 1~64자로 보내 주세요.",
        );
      }
      const receipt = catalogReceipt(
        await requestDigest(path, [storeId, headers.get("Authorization"), key]),
        rawBody,
      );
      if (receipt.result) return [201, receipt.result, true];
      const body = (rawBody ?? {}) as Record<string, unknown>;
      const extra = Object.keys(body).filter((k) => !["name", "description"].includes(k));
      if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
      const at = now().toISOString();
      const created: MenuGroup = {
        id: crypto.randomUUID(),
        name: groupName(body.name),
        description: typeof body.description === "string" ? body.description : null,
        sort_order: menuGroups.reduce((max, g) => Math.max(max, g.sort_order), 0) + 1,
        version: 1,
        created_at: at,
        updated_at: at,
      };
      menuGroups.push(created);
      receipt.result = structuredClone(created);
      return [201, created];
    }
    if ((method === "PATCH" || method === "DELETE") && groupMatch) {
      const current = menuGroups.find((g) => g.id === groupMatch[1]);
      if (!current) {
        throw new MockProblem(
          404,
          "MENU_GROUP_NOT_FOUND",
          "분류가 없어요",
          "분류를 찾을 수 없어요.",
        );
      }
      if (headers.get("If-Match") !== String(current.version)) {
        throw new MockProblem(
          412,
          "VERSION_CONFLICT",
          "다른 곳에서 먼저 고쳤어요",
          "메뉴를 다시 불러와 주세요.",
        );
      }
      if (method === "DELETE") {
        const count = menuItems.filter((m) => m.menu_group_id === current.id).length;
        if (count > 0) {
          throw new MockProblem(
            409,
            "MENU_GROUP_NOT_EMPTY",
            "메뉴가 남아 있어요",
            `이 분류에 메뉴 ${count}개가 있어요. 메뉴를 옮기거나 지운 뒤 지워 주세요.`,
          );
        }
        menuGroups.splice(menuGroups.indexOf(current), 1);
        return [204, null];
      }
      const body = (rawBody ?? {}) as Record<string, unknown>;
      const extra = Object.keys(body).filter((k) => !["name", "sort_order"].includes(k));
      if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
      const next: MenuGroup = { ...current };
      if ("name" in body && body.name !== current.name) next.name = groupName(body.name);
      if ("sort_order" in body) {
        if (typeof body.sort_order !== "number" || !Number.isInteger(body.sort_order)) {
          throw validation("순서는 정수예요.");
        }
        next.sort_order = body.sort_order;
      }
      next.version = current.version + 1;
      next.updated_at = now().toISOString();
      menuGroups[menuGroups.indexOf(current)] = next;
      menuGroups.sort((a, b) => a.sort_order - b.sort_order);
      return [200, next];
    }
    if (method === "POST" && path === "/menu-items") {
      const key = headers.get("Idempotency-Key");
      if (!key || key.length > 64) {
        throw new MockProblem(
          400,
          "IDEMPOTENCY_KEY_REQUIRED",
          "멱등 키가 필요해요",
          "Idempotency-Key 헤더는 1~64자로 보내 주세요.",
        );
      }
      const receipt = catalogReceipt(
        await requestDigest(path, [storeId, headers.get("Authorization"), key]),
        rawBody,
      );
      if (receipt.result) return [201, receipt.result, true];
      const body = (rawBody ?? {}) as Record<string, unknown>;
      const extra = Object.keys(body).filter(
        (k) =>
          ![
            "name",
            "price",
            "sale_status",
            "sort_order",
            "menu_group_id",
            "option_group_ids",
          ].includes(k),
      );
      if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
      const name = typeof body.name === "string" ? body.name.trim() : "";
      const price = (body.price as { amount?: unknown } | undefined)?.amount;
      if (name.length < 1 || name.length > 40) throw validation("메뉴 이름은 1~40자예요.");
      if (typeof price !== "number" || !Number.isInteger(price) || price < 0) {
        throw validation("가격은 0원 이상 정수예요.");
      }
      const groupId = (body.menu_group_id as string | null | undefined) ?? null;
      if (groupId && !menuGroups.some((g) => g.id === groupId))
        throw validation("없는 메뉴 그룹이에요.");
      const optionIds = (body.option_group_ids as string[] | undefined) ?? [];
      if (optionIds.some((id) => !optionGroups.has(id))) throw validation("없는 옵션 그룹이에요.");
      const at = now().toISOString();
      const created: MenuItem = {
        id: crypto.randomUUID(),
        name,
        price: won(price),
        sale_status: body.sale_status === "sold_out" ? "sold_out" : "on_sale",
        sort_order: menuItems.reduce((max, m) => Math.max(max, m.sort_order), 0) + 1,
        menu_group_id: groupId,
        option_group_ids: optionIds,
        version: 1,
        created_at: at,
        updated_at: at,
      };
      menuItems.push(created);
      catalog.menuItems.set(created.id, created);
      receipt.result = structuredClone(created);
      return [201, created];
    }
    if (method === "PATCH" && menuMatch) {
      const current = catalog.menuItems.get(menuMatch[1]!);
      if (!current) {
        throw new MockProblem(
          404,
          "MENU_ITEM_NOT_FOUND",
          "메뉴가 없어요",
          "메뉴를 찾을 수 없어요.",
        );
      }
      if (headers.get("If-Match") !== String(current.version)) {
        throw new MockProblem(
          412,
          "VERSION_CONFLICT",
          "다른 곳에서 먼저 고쳤어요",
          "메뉴를 다시 불러와 주세요.",
        );
      }
      const body = (rawBody ?? {}) as Record<string, unknown>;
      const extra = Object.keys(body).filter(
        (k) => !["name", "price", "sale_status", "menu_group_id"].includes(k),
      );
      if (extra.length) throw validation(`받지 않는 필드가 있어요: ${extra.join(", ")}`);
      const next: MenuItem = { ...current };
      if ("name" in body) {
        const name = typeof body.name === "string" ? body.name.trim() : "";
        if (name.length < 1 || name.length > 40) throw validation("메뉴 이름은 1~40자예요.");
        next.name = name;
      }
      if ("price" in body) {
        const amount = (body.price as { amount?: unknown } | undefined)?.amount;
        if (typeof amount !== "number" || !Number.isInteger(amount) || amount < 0) {
          throw validation("가격은 0원 이상 정수예요.");
        }
        next.price = won(amount);
      }
      if ("sale_status" in body) {
        if (body.sale_status !== "on_sale" && body.sale_status !== "sold_out") {
          throw validation("판매 상태는 판매·품절 중 하나예요.");
        }
        next.sale_status = body.sale_status;
      }
      if ("menu_group_id" in body) {
        const gid = body.menu_group_id as string | null;
        if (gid && !menuGroups.some((g) => g.id === gid)) throw validation("없는 메뉴 그룹이에요.");
        next.menu_group_id = gid;
      }
      next.version = current.version + 1;
      next.updated_at = now().toISOString();
      menuItems[menuItems.indexOf(current)] = next;
      catalog.menuItems.set(next.id, next);
      return [200, next];
    }
    const optionMatch = path!.match(/^\/option-groups\/([^/]+)\/options\/([^/]+)$/);
    if (method === "PATCH" && optionMatch) {
      const group = optionGroups.get(optionMatch[1]!);
      const option = group?.options.find((o) => o.id === optionMatch[2]);
      if (!group || !option) {
        throw new MockProblem(404, "OPTION_NOT_FOUND", "옵션이 없어요", "옵션을 찾을 수 없어요.");
      }
      const body = (rawBody ?? {}) as Record<string, unknown>;
      if (
        Object.keys(body).some((k) => k !== "sale_status") ||
        (body.sale_status !== "on_sale" && body.sale_status !== "sold_out")
      ) {
        throw validation("옵션은 판매 상태만 바꿀 수 있어요.");
      }
      option.sale_status = body.sale_status;
      group.version += 1;
      group.updated_at = now().toISOString();
      return [200, group];
    }

    if (method === "POST" && path === "/orders/quote") {
      return [200, quote(checkOrderBody(rawBody))];
    }

    if (method === "POST" && path === "/orders") {
      const key = headers.get("Idempotency-Key");
      if (!key || key.length > 64) {
        throw new MockProblem(
          400,
          "IDEMPOTENCY_KEY_REQUIRED",
          "멱등 키가 필요해요",
          "Idempotency-Key 헤더를 보내 주세요.",
        );
      }
      const bodyHash = await requestDigest(path, rawBody);
      const previous = orderReceipts.get(key);
      if (previous && previous.bodyHash !== bodyHash) {
        throw new MockProblem(
          422,
          "IDEMPOTENCY_KEY_REUSED",
          "같은 키로 다른 주문을 보냈어요",
          "새 주문은 새 키로 보내 주세요.",
        );
      }
      if (previous?.result) return [201, previous.result, true];

      // 해시 조회 이후부터 저장까지는 동기 실행. 실패 시 같은 입력으로 다시 검증한다.
      orderReceipts.set(key, { bodyHash });
      const result = createOrder(checkOrderBody(rawBody));
      orderReceipts.set(key, { bodyHash, result });
      return [201, result];
    }

    if (method === "GET" && path === "/orders") {
      const date = url.searchParams.get("business_date") ?? businessDate(now());
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw validation("business_date는 YYYY-MM-DD예요.");
      const customerId = url.searchParams.get("customer_id");
      const fulfillment = url.searchParams.get("fulfillment_type");
      const payment = url.searchParams.get("payment_status");
      const ofDay = orders.filter((o) => o.business_date === date);
      // 손님별 조회는 영업일과 관계없이 최근 순서로 준다.
      const base = customerId ? orders.filter((o) => o.customer_id === customerId) : ofDay;
      const list: OrderSummary[] = base
        .filter((o) => (customerId && !payment) || !cancelled.has(o.id))
        .filter((o) => !fulfillment || o.fulfillment_type === fulfillment)
        .filter((o) => !payment || o.payment_status === payment)
        .map(toSummary);
      const summary = summarize(
        ofDay.filter((o) => !cancelled.has(o.id)),
        firstHour,
      );
      return [200, { ...page(list, url), business_date: date, summary }];
    }
    const paymentMatch = path?.match(/^\/orders\/([^/]+)\/payment$/);
    if (method === "POST" && (paymentMatch || path === "/customers")) {
      const key = headers.get("Idempotency-Key");
      if (!key || key.length > 64)
        throw new MockProblem(
          400,
          "IDEMPOTENCY_KEY_REQUIRED",
          "멱등 키가 필요해요",
          "Idempotency-Key 헤더를 확인해 주세요.",
        );
      const expectedVersion = headers.get("If-Match");
      const expectedTotal = headers.get("X-Kino-Expected-Total");
      const scoped = paymentMatch
        ? await requestDigest("payment", [storeId, headers.get("Authorization"), key])
        : "customer:" + key;
      const bodyHash = await requestDigest(
        path!,
        paymentMatch ? [rawBody, expectedVersion, expectedTotal] : rawBody,
      );
      // 이 지점부터 대조와 저장 사이에는 비동기 작업을 두지 않는다.
      const previous = receipts.get(scoped);
      if (previous) {
        if (previous.bodyHash !== bodyHash)
          throw new MockProblem(
            422,
            "IDEMPOTENCY_KEY_REUSED",
            "같은 키로 다른 요청을 보냈어요",
            "새 요청에는 새 키를 사용하세요.",
          );
        if (previous.status !== undefined) return [previous.status, previous.body, true];
      }
      if (!paymentMatch) {
        const body = checkCustomerBody(rawBody, false);
        const { id, version, created_at } = addCustomer(body as { phone: string }, now());
        const result = { id, version, created_at };
        receipts.set(scoped, { bodyHash, status: 201, body: result });
        return [201, result];
      }
      receipts.set(scoped, { bodyHash });
      const index = orders.findIndex((o) => o.id === paymentMatch[1]);
      if (index < 0) {
        throw new MockProblem(404, "ORDER_NOT_FOUND", "주문이 없어요", "주문을 찾을 수 없어요.");
      }
      const body = (rawBody ?? {}) as Record<string, unknown>;
      const status = body.payment_status;
      const methodValue = body.payment_method ?? null;
      if (status !== "paid" && status !== "unpaid")
        throw validation("수금 상태는 받음·미수 중 하나예요.");
      if (methodValue !== null && !PAYMENT_METHODS.includes(methodValue as PaymentMethod)) {
        throw validation("결제 방식을 확인해 주세요.");
      }
      const prev = orders[index]!;
      ensureActive(prev.id);
      if (
        prev.status !== "accepted" ||
        expectedVersion !== String(prev.version) ||
        expectedTotal !== String(prev.total.amount)
      )
        throw new MockProblem(
          412,
          "VERSION_CONFLICT",
          "주문 변경",
          "현재 주문과 수금 확인 내용이 달라요. 최신 금액을 다시 확인해 주세요.",
        );
      if (prev.payment_status === status)
        throw new MockProblem(
          409,
          "PAYMENT_STATE_CONFLICT",
          "수금 상태 확인",
          "이미 반영된 수금 상태예요. 다시 확인해 주세요.",
        );
      const updated: Order = {
        ...prev,
        payment_method: methodValue as PaymentMethod | null,
        payment_status: status,
        paid_at: status === "paid" ? (prev.paid_at ?? now().toISOString()) : null,
        version: prev.version + 1,
      };
      remember(prev);
      orders[index] = updated;
      const { id, payment_method, payment_status, paid_at, version } = updated;
      const result = { id, payment_method, payment_status, paid_at, version };
      receipts.set(scoped, { bodyHash, status: 200, body: result });
      return [200, result];
    }

    if (method === "GET" && path === "/customers") {
      const q = (url.searchParams.get("q") ?? "").trim();
      const digits = phoneDigits(q);
      const hits = customers.filter((c) => {
        if (!q) return true;
        if (digits.length >= 4 && digits.length === q.replace(/[\s-]/g, "").length) {
          return c.phone.includes(digits);
        }
        return (c.name ?? "").includes(q) || (c.address ?? "").includes(q);
      });
      const withStats = hits
        .map(customerStats)
        .sort((a, b) => (b.last_ordered_at ?? "").localeCompare(a.last_ordered_at ?? ""));
      return [200, page(withStats, url)];
    }
    const customerMatch = path!.match(/^\/customers\/([^/]+)$/);
    if (method === "GET" && customerMatch) {
      const c = customerStats(findCustomer(customerMatch[1]!));
      const counts = new Map<string, number>();
      for (const o of orders) {
        if (o.customer_id !== c.id || cancelled.has(o.id)) continue;
        for (const i of o.items) counts.set(i.name, (counts.get(i.name) ?? 0) + i.quantity);
      }
      const detail: CustomerDetail = {
        ...c,
        top_items: [...counts.entries()]
          .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
          .slice(0, 5)
          .map(([name, quantity]) => ({ name, quantity })),
        recent_orders: orders
          .filter((o) => o.customer_id === c.id)
          .sort((a, b) => b.ordered_at.localeCompare(a.ordered_at))
          .slice(0, 5)
          .map(toSummary),
      };
      return [200, detail];
    }
    if (method === "PATCH" && customerMatch) {
      const current = findCustomer(customerMatch[1]!);
      if (headers.get("If-Match") !== String(current.version)) {
        throw new MockProblem(
          412,
          "VERSION_CONFLICT",
          "다른 곳에서 먼저 고쳤어요",
          "손님 정보를 다시 불러와 주세요.",
        );
      }
      const body = checkCustomerBody(rawBody, true);
      for (const key of ["name", "address", "address_detail", "memo"] as const) {
        if (key in body) current[key] = clean(body[key]);
      }
      current.version += 1;
      current.updated_at = now().toISOString();
      const { id, version, updated_at } = current;
      return [200, { id, version, updated_at }];
    }

    const orderMatch = path!.match(/^\/orders\/([^/]+)(\/quote)?$/);
    if (
      orderMatch &&
      (orderMatch[2] ? method === "POST" : method === "GET" || method === "PATCH")
    ) {
      const order = orders.find((o) => o.id === orderMatch[1]);
      if (!order) {
        throw new MockProblem(404, "ORDER_NOT_FOUND", "주문이 없어요", "주문을 찾을 수 없어요.");
      }
      if (method !== "GET") {
        ensureActive(order.id);
        if (headers.get("If-Match") !== String(order.version))
          throw new MockProblem(
            412,
            "VERSION_CONFLICT",
            "주문 변경",
            "다른 곳에서 수정한 주문이에요. 최신 내용을 확인해 주세요.",
          );
        if (orderMatch[2]) {
          if (
            !rawBody ||
            typeof rawBody !== "object" ||
            Object.keys(rawBody).some((k) => k !== "items")
          )
            throw validation("수정할 메뉴만 보내 주세요.");
          const body = checkOrderBody(rawBody, true);
          const { preview, total } = priceEdit(order, body.items);
          return [200, { items: preview, total }];
        }
        const next = editOrder(order, rawBody);
        remember(order);
        orders[orders.indexOf(order)] = next;
        return [200, { id: next.id, version: next.version }];
      }
      return [200, order];
    }
    throw new MockProblem(404, "NOT_FOUND", "없는 주소예요", `${method} ${path}`);
  }

  function toProblem(error: MockProblem): Problem {
    return {
      type: `/problems/${error.code.toLowerCase().replaceAll("_", "-")}`,
      title: error.title,
      status: error.status,
      code: error.code,
      detail: error.detail,
      ...(error.errors ? { errors: error.errors } : {}),
      correlation_id: crypto.randomUUID(),
    };
  }

  async function fetch(input: string, init: RequestInit = {}): Promise<Response> {
    if (latency > 0) await new Promise((resolve) => setTimeout(resolve, latency));
    const url = new URL(input, "http://mock.kino.local");
    const method = (init.method ?? "GET").toUpperCase();
    const headers = new Headers(init.headers);
    const correlation = headers.get("X-Correlation-Id") ?? crypto.randomUUID();
    let status: number;
    let body: unknown;
    let replayed = false;
    try {
      const rawBody = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
      [status, body, replayed = false] = (await route(method, url, headers, rawBody)) as [
        number,
        unknown,
        boolean?,
      ];
    } catch (error) {
      if (!(error instanceof MockProblem)) throw error;
      status = error.status;
      body = toProblem(error);
    }
    const responseHeaders = new Headers({
      "X-Correlation-Id": correlation,
      "Content-Type": status >= 400 ? "application/problem+json" : "application/json",
    });
    if (replayed) responseHeaders.set("Idempotent-Replayed", "true");
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: responseHeaders,
    });
  }

  /**
   * 연습 모드용 예시 손님. 번호는 010-0000-으로 시작하는 가짜 번호, 주소는 "예시" 표시가 붙은
   * 가짜 주소다(D09 전에는 실제 손님 정보를 쓰지 않는다).
   */
  const DEMO_CUSTOMERS = [
    ["김하늘", "대전 유성구 봉명동 예시아파트", "101동 1203호", "벨 누르지 말고 노크"],
    ["이준호", "대전 유성구 궁동 예시빌라", "2층", null],
    ["박서연", "대전 유성구 장대동 예시오피스텔", "905호", "피클 많이 좋아함"],
    ["최민재", "대전 유성구 어은동 예시하우스", "302호", null],
    ["정유나", "대전 유성구 봉명동 예시타워", "1502호", "매운 것 못 먹음"],
    ["강도윤", "대전 유성구 구암동 예시맨션", "가동 201호", null],
    ["윤지아", "대전 유성구 신성동 예시아파트", "203동 704호", "아이 있음, 조용히"],
    ["임태현", "대전 유성구 지족동 예시아파트", "512동 1101호", null],
    [null, "대전 유성구 봉명동 예시상가", "3층 사무실", "회사 단체 주문 자주"],
    ["한소율", "대전 유성구 원신흥동 예시빌", "B01호", null],
  ] as const;

  function ensureDemoCustomers(rand: () => number) {
    if (customers.length) return;
    const joined = new Date(now().getTime() - 90 * 86_400_000);
    DEMO_CUSTOMERS.forEach(([name, address, detail, memo], i) => {
      const phone = `0100000${String(1000 + i * 811 + Math.floor(rand() * 100)).padStart(4, "0")}`;
      addCustomer({ phone, name, address, address_detail: detail, memo }, joined);
    });
  }

  /**
   * 연습 모드용 예시 주문. 시드 메뉴로 실제처럼 옵션을 채우고 금액은 같은 계산(quote)을 쓴다.
   * 배달 채널 주문은 원래 외부 주문 경로(계약 3-1절)로 들어오지만, 그 경로가 생기기 전이라
   * 화면 확인용으로만 직접 넣는다. 플랫폼 주문 연락처는 가짜 안심번호(0500-0000-…)다.
   * 단골 손님에게는 지난 영업일 주문도 몇 건씩 만들어 최근 주문·주문 횟수가 보이게 한다.
   */
  function loadDemoOrders(count = 32, seedNumber = 7) {
    let x = seedNumber;
    const rand = () => {
      x = (x * 1103515245 + 12345) % 2147483648;
      return x / 2147483648;
    };
    const pickOne = <T>(list: readonly T[]) => list[Math.floor(rand() * list.length)]!;
    ensureDemoCustomers(rand);
    const onSale = menuItems.filter((m) => m.sale_status === "on_sale");
    const weighted: OrderChannel[] = [
      "baemin",
      "baemin",
      "baemin",
      "baemin",
      "coupang_eats",
      "coupang_eats",
      "coupang_eats",
      "ddangyo",
      "yogiyo",
      "pos",
      "pos",
      "pos",
    ];
    const storeRequests = ["", "", "", "덜 맵게", "피클 많이", "소스 따로 주세요", "치즈 많이"];
    const riderRequests = [
      "",
      "문 앞에 두고 벨 눌러 주세요",
      "도착하면 전화 주세요",
      "경비실에 맡겨 주세요",
    ];

    function randomItems(): OrderItemInput[] {
      const lines = 1 + Math.floor(rand() * 3);
      const items: OrderItemInput[] = [];
      for (let l = 0; l < lines; l++) {
        const menu = pickOne(onSale);
        const options = menu.option_group_ids.flatMap((gid) => {
          const group = optionGroups.get(gid)!;
          const avail = group.options.filter((o) => o.sale_status === "on_sale");
          const want = Math.max(
            group.min_select,
            rand() < 0.25 ? Math.min(1, group.max_select) : 0,
          );
          const picked = new Set<string>();
          while (picked.size < Math.min(want, avail.length)) picked.add(pickOne(avail).id);
          return [...picked].map((option_id) => ({ option_id }));
        });
        items.push({ menu_item_id: menu.id, quantity: rand() < 0.2 ? 2 : 1, options });
      }
      return items;
    }

    function randomOrder(at: Date, channel: OrderChannel): Order {
      const items = randomItems();
      const store_request = pickOne(storeRequests) || undefined;
      const actor = {
        actor_type: "system" as const,
        actor_id: "00000000-0000-4000-8000-0000000000d0",
      };
      if (channel !== "pos") {
        const c = pickOne(customers);
        const body: OrderCreateRequest = {
          items,
          fulfillment_type: rand() < 0.9 ? "delivery" : "takeout",
          contact: {
            phone: `05000000${String(Math.floor(rand() * 10000)).padStart(4, "0")}`,
            address: c.address ?? undefined,
            address_detail: c.address_detail ?? undefined,
          },
          store_request,
          utensils_needed: rand() < 0.3,
          adjustments:
            rand() < 0.4 ? [{ kind: "discount", name: "플랫폼 쿠폰", amount: 2000 }] : [],
          payment_method: "platform_prepaid",
          payment_status: "paid",
        };
        if (body.fulfillment_type === "delivery") {
          body.rider_request = pickOne(riderRequests) || undefined;
          body.adjustments!.push({ kind: "delivery_fee", name: "배달팁", amount: 3000 });
        } else {
          delete body.contact;
        }
        return buildOrder(body, at, { channel, actor, customer: null });
      }
      const kind = pickOne<FulfillmentType>(["delivery", "delivery", "takeout", "dine_in"]);
      const method = pickOne<PaymentMethod>(["card", "card", "cash", "transfer"]);
      const c = kind === "dine_in" ? null : pickOne(customers);
      const body: OrderCreateRequest = {
        items,
        fulfillment_type: kind,
        customer_id: c?.id,
        store_request,
        payment_method: method,
        payment_status: kind === "delivery" && rand() < 0.5 ? "unpaid" : "paid",
      };
      if (kind === "dine_in") body.table_label = `홀 ${1 + Math.floor(rand() * 8)}`;
      if (kind === "delivery") {
        body.adjustments = [{ kind: "delivery_fee", name: "배달비", amount: 2000 }];
        body.rider_request = pickOne(riderRequests) || undefined;
      }
      if (kind === "takeout" && rand() < 0.5) {
        body.adjustments = [{ kind: "discount", name: "포장 할인", amount: 2000 }];
      }
      return buildOrder(body, at, { channel, actor, customer: c });
    }

    const created: Order[] = [];
    // 지난 영업일: 단골마다 1~6건.
    for (const c of customers) {
      const times = 1 + Math.floor(rand() * 6);
      for (let t = 0; t < times; t++) {
        const at = new Date(
          now().getTime() -
            (1 + Math.floor(rand() * 60)) * 86_400_000 -
            Math.floor(rand() * 6) * 3_600_000,
        );
        const order = randomOrder(at, "pos");
        orders.push({
          ...order,
          customer_id: c.id,
          contact: order.contact && { ...order.contact, customer_name: c.name, phone: c.phone },
        });
      }
    }
    // 오늘 영업일: 끝 시각부터 거꾸로 3~20분 간격으로 쌓는다.
    const end = now().getTime();
    let at = end - 2 * 60_000;
    const dayStart = new Date(`${businessDate(now())}T00:00:00Z`).getTime() + startOffset;
    const today: Order[] = [];
    for (let n = 0; n < count && at > dayStart; n++) {
      today.push(randomOrder(new Date(at), pickOne(weighted)));
      at -= (3 + Math.floor(rand() * 18)) * 60_000;
    }
    // 번호는 시간 순서로 다시 붙인다(오래된 주문이 1번).
    const todayDate = businessDate(now());
    let no = orders.reduce(
      (max, o) => (o.business_date === todayDate ? Math.max(max, o.order_no) : max),
      0,
    );
    for (const o of today.reverse()) {
      o.order_no = ++no;
      created.push(o);
    }
    orders.push(...created);
    orders.sort((a, b) => b.ordered_at.localeCompare(a.ordered_at));
    return created.length;
  }

  /** 연습 모드 "전화 울리기": 단골 번호 또는 처음 거는 가짜 번호. */
  function demoIncomingCall(): string {
    const known = customers.length > 0 && Math.random() < 0.7;
    if (known) return customers[Math.floor(Math.random() * customers.length)]!.phone;
    return `0100000${String(Math.floor(Math.random() * 10000)).padStart(4, "0")}`;
  }

  function clearOrders() {
    cancelled.clear();
    revisions.clear();
    orders.length = 0;
    customers.length = 0;
    // Menu items and groups survive this reset, so their creation receipts must survive too.
    receipts.clear();
    orderReceipts.clear();
  }

  function ledger(q: import("../../practice").LedgerQuery) {
    const term = q.text.trim().toLowerCase();
    const digits = /^[0-9 ()+-]+$/.test(term) ? term.replace(/\D/g, "") : "";
    const matched = orders.filter((o) => {
      if (
        o.business_date < q.start ||
        o.business_date > q.end ||
        (q.channel && o.channel !== q.channel) ||
        (q.method && o.payment_method !== q.method) ||
        (q.status && (cancelled.has(o.id) ? "cancelled" : o.status) !== q.status) ||
        (q.payment_status && cancelled.has(o.id))
      )
        return false;
      if (!term || String(o.order_no) === term.replace(/^#/, "")) return true;
      const c = o.contact;
      const masked = maskContact(c);
      return (
        (digits && phoneDigits(c?.phone ?? "").includes(digits)) ||
        [
          c?.customer_name,
          masked?.customer_name,
          [c?.address, c?.address_detail].join(" "),
          o.table_label,
          ...o.items.map((i) => i.name),
        ].some((v) => v?.toLowerCase().includes(term))
      );
    });
    const items = matched
      .filter(
        (o) =>
          (!q.fulfillment_type || q.fulfillment_type === o.fulfillment_type) &&
          (!q.payment_status || q.payment_status === o.payment_status),
      )
      .map(toSummary);
    return {
      business_date: q.start,
      summary: summarize(
        matched.filter((o) => !cancelled.has(o.id)),
        firstHour,
      ),
      items,
      next_cursor: null,
    };
  }
  return { cancellation, ledger, fetch, loadDemoOrders, clearOrders, demoIncomingCall, pizzaSets };
}
