// 가짜 백엔드. 계약 경로를 그대로 받는 fetch 대용 함수라서, 실제 서버가 생기면
// createApiClient의 fetch만 window.fetch로 바꾸면 된다. 데이터는 메모리에만 있고 새로고침하면 사라진다.
// 메뉴는 fixtures/seed/pizzanews-menu.json(개발용 시드)을 쓴다.

import seed from "../../../../../../fixtures/seed/pizzanews-menu.json";
import type {
  MenuGroup,
  MenuItem,
  MenuItemDetail,
  Option,
  OptionGroup,
  Order,
  OrderChannel,
  OrderCreateRequest,
  OrderDaySummary,
  OrderItemInput,
  OrderSummary,
  Problem,
} from "../types";
import { type Catalog, MockProblem, priceLine } from "./pricing";

/** Mock 매장 ID. 실제 매장 문맥은 access 모듈(기반 PR)이 정한다. */
export const MOCK_STORE_ID = "00000000-0000-4000-8000-00000000d001";
export const MOCK_STORE_NAME: string = seed.store.name;

const SEEDED_AT = "2026-12-16T00:00:00Z";
/** 계약 3절의 임시 영업일 마감 시각(한국 시간 05:00). */
const CUTOFF_HOURS = 5;
const KST_OFFSET_MS = 9 * 60 * 60 * 1000;

const won = (amount: number) => ({ amount, currency: "KRW" as const });

/** 계약 3-2절 제안: 영업일 전체 건수·합계, 채널별·시간대(한국 시각)별 묶음. 서버가 계산한다. */
function summarize(ofDay: Order[]): OrderDaySummary {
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
  return {
    order_count: ofDay.length,
    total: won(ofDay.reduce((sum, o) => sum + o.total.amount, 0)),
    by_channel: CHANNELS.filter((c) => byChannel.has(c)).map((channel) => ({
      channel,
      order_count: byChannel.get(channel)!.count,
      total: won(byChannel.get(channel)!.amount),
    })),
    by_hour: [...byHour.entries()]
      .sort(([a], [b]) => ((a - CUTOFF_HOURS + 24) % 24) - ((b - CUTOFF_HOURS + 24) % 24))
      .map(([hour, v]) => ({ hour, order_count: v.count, total: won(v.amount) })),
  };
}

const CHANNELS: OrderChannel[] = ["pos", "baemin", "coupang_eats", "yogiyo", "ddangyo"];

interface MockServerOptions {
  /** 응답 지연(ms). 화면의 로딩 상태를 보려고 둔다. 테스트는 0. */
  latencyMs?: number;
  now?: () => Date;
}

interface StoredReply {
  bodyHash: string;
  status: number;
  body: unknown;
}

const ORDER_FIELDS = new Set(["items", "memo"]);
const ITEM_FIELDS = new Set(["menu_item_id", "quantity", "options"]);
const OPTION_FIELDS = new Set(["option_id", "quantity"]);

function validation(detail: string): MockProblem {
  return new MockProblem(422, "VALIDATION_FAILED", "요청 형식이 맞지 않아요", detail);
}

function businessDate(at: Date): string {
  return new Date(at.getTime() + KST_OFFSET_MS - CUTOFF_HOURS * 3_600_000)
    .toISOString()
    .slice(0, 10);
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

function checkOrderBody(raw: unknown): OrderCreateRequest {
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
    const itemExtra = unknownKeys(item, ITEM_FIELDS);
    if (itemExtra.length) throw validation(`받지 않는 필드가 있어요: ${itemExtra.join(", ")}`);
    const q = item.quantity;
    if (typeof q !== "number" || !Number.isInteger(q) || q < 1 || q > 99) {
      throw validation("수량은 1~99개예요.");
    }
    for (const option of (item.options as Record<string, unknown>[] | undefined) ?? []) {
      const optExtra = unknownKeys(option, OPTION_FIELDS);
      if (optExtra.length) throw validation(`받지 않는 필드가 있어요: ${optExtra.join(", ")}`);
    }
  }
  if (body.memo !== undefined && (typeof body.memo !== "string" || body.memo.length > 200)) {
    throw validation("메모는 200자까지 쓸 수 있어요.");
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

export function createMockServer(options: MockServerOptions = {}) {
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
  const replies = new Map<string, StoredReply>();

  function quote(body: OrderCreateRequest) {
    const items = body.items.map((item) => priceLine(catalog, item));
    const total = items.reduce((sum, i) => sum + i.line_total.amount, 0);
    return { items, total: { amount: total, currency: "KRW" as const } };
  }

  function createOrder(body: OrderCreateRequest): Order {
    const priced = quote(body);
    const at = now();
    const order: Order = {
      id: crypto.randomUUID(),
      status: "accepted",
      channel: "pos",
      items: priced.items.map((i) => ({ id: crypto.randomUUID(), ...i })),
      total: priced.total,
      memo: body.memo?.trim() ? body.memo.trim() : null,
      ordered_at: at.toISOString(),
      business_date: businessDate(at),
      created_by: { actor_type: "user", actor_id: "00000000-0000-4000-8000-0000000000a1" },
      version: 1,
    };
    orders.unshift(order);
    return order;
  }

  function route(method: string, url: URL, headers: Headers, rawBody: unknown) {
    const match = url.pathname.match(/^\/v1\/stores\/([^/]+)(\/.*)$/);
    if (!match) throw new MockProblem(404, "NOT_FOUND", "없는 주소예요", url.pathname);
    const [, storeId, path] = match;
    if (storeId !== MOCK_STORE_ID) {
      throw new MockProblem(
        404,
        "STORE_NOT_FOUND",
        "매장을 찾을 수 없어요",
        "매장을 확인해 주세요.",
      );
    }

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
      const bodyHash = canonical(rawBody);
      const previous = replies.get(key);
      if (previous) {
        if (previous.bodyHash !== bodyHash) {
          throw new MockProblem(
            422,
            "IDEMPOTENCY_KEY_REUSED",
            "같은 키로 다른 주문을 보냈어요",
            "새 주문은 새 키로 보내 주세요.",
          );
        }
        return [previous.status, previous.body, true];
      }
      try {
        const order = createOrder(checkOrderBody(rawBody));
        replies.set(key, { bodyHash, status: 201, body: order });
        return [201, order];
      } catch (error) {
        if (error instanceof MockProblem) {
          replies.set(key, { bodyHash, status: error.status, body: toProblem(error) });
        }
        throw error;
      }
    }

    if (method === "GET" && path === "/orders") {
      const date = url.searchParams.get("business_date") ?? businessDate(now());
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw validation("business_date는 YYYY-MM-DD예요.");
      const ofDay = orders.filter((o) => o.business_date === date);
      const list: OrderSummary[] = ofDay.map((o) => ({
        id: o.id,
        status: o.status,
        channel: o.channel,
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
      }));
      const summary = summarize(ofDay);
      return [200, { ...page(list, url), business_date: date, summary }];
    }
    const orderMatch = path!.match(/^\/orders\/([^/]+)$/);
    if (method === "GET" && orderMatch) {
      const order = orders.find((o) => o.id === orderMatch[1]);
      if (!order) {
        throw new MockProblem(404, "ORDER_NOT_FOUND", "주문이 없어요", "주문을 찾을 수 없어요.");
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
      [status, body, replayed = false] = route(method, url, headers, rawBody) as [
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
    return new Response(JSON.stringify(body), { status, headers: responseHeaders });
  }

  /**
   * 연습 모드용 예시 주문. 시드 메뉴로 실제처럼 옵션을 채우고 금액은 같은 계산(priceLine)을 쓴다.
   * 배달 채널 주문은 원래 외부 주문 경로(계약 3-1절)로 들어오지만, 그 경로가 생기기 전이라
   * 화면 확인용으로만 직접 넣는다. 손님 정보는 없다.
   */
  function loadDemoOrders(count = 32, seedNumber = 7) {
    let x = seedNumber;
    const rand = () => {
      x = (x * 1103515245 + 12345) % 2147483648;
      return x / 2147483648;
    };
    const pickOne = <T>(list: T[]) => list[Math.floor(rand() * list.length)]!;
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
    ];
    const memos = [
      "",
      "",
      "",
      "덜 맵게",
      "문 앞에 두고 벨 눌러 주세요",
      "수저 포크 빼 주세요",
      "피클 많이",
    ];
    const end = now().getTime();
    // 영업일 안에서 끝 시각부터 거꾸로 3~20분 간격으로 쌓는다.
    let at = end - 2 * 60_000;
    const dayStart =
      new Date(`${businessDate(now())}T00:00:00Z`).getTime() -
      KST_OFFSET_MS +
      CUTOFF_HOURS * 3_600_000;
    const created: Order[] = [];
    for (let n = 0; n < count && at > dayStart; n++) {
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
      const priced = quote({ items });
      const ordered = new Date(at);
      const memo = pickOne(memos);
      created.push({
        id: crypto.randomUUID(),
        status: "accepted",
        channel: pickOne(weighted),
        items: priced.items.map((i) => ({ id: crypto.randomUUID(), ...i })),
        total: priced.total,
        memo: memo || null,
        ordered_at: ordered.toISOString(),
        business_date: businessDate(ordered),
        created_by: { actor_type: "system", actor_id: "00000000-0000-4000-8000-0000000000d0" },
        version: 1,
      });
      at -= (3 + Math.floor(rand() * 18)) * 60_000;
    }
    orders.push(...created);
    orders.sort((a, b) => b.ordered_at.localeCompare(a.ordered_at));
    return created.length;
  }

  function clearOrders() {
    orders.length = 0;
    replies.clear();
  }

  return { fetch, loadDemoOrders, clearOrders };
}
