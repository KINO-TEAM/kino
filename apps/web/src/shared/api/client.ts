import { createConnection, type Connection } from "./connection";
import { registeredDesk, type Desk, type Registration } from "./desk";
import type {
  CatalogPlan,
  PizzaPriceQuoteRequest,
  Customer,
  CustomerCreated,
  CustomerUpdated,
  PaymentRecorded,
  CustomerDetail,
  CustomerInput,
  MenuGroup,
  MenuItem,
  MenuItemDetail,
  MenuItemPatch,
  MenuItemCreate,
  MenuGroupPatch,
  OrderUpdated,
  OptionGroup,
  SaleStatus,
  Order,
  OrderCreateRequest,
  OrderCreated,
  OrderEditQuoteRequest,
  OrderEditQuote,
  OrderListQuery,
  OrderPage,
  OrderPatch,
  OrderQuote,
  Page,
  PaymentMethod,
  PaymentStatus,
  Problem,
  Uuid,
} from "./types";

/** 서버가 problem+json으로 돌려준 오류. 화면은 code로 분기하고 detail을 보여 준다. */
export class ApiError extends Error {
  constructor(readonly problem: Problem) {
    super(problem.detail);
    this.name = "ApiError";
  }
}

/** 서버에 닿지 못한 오류(연결 끊김 등). 주문이 저장됐는지 알 수 없다. */
export class NetworkError extends Error {
  constructor(cause: unknown) {
    super("서버에 연결하지 못했어요.", { cause });
    this.name = "NetworkError";
  }
}

// Core uses HTTP_404 for an unmounted recovery route. Unknown denials fail closed.
export async function lostOrderAccess(url: string, response: Response) {
  if (response.status === 401) return true;
  if (![403, 404].includes(response.status)) return false;
  if (url.includes("/orders?")) return true;
  if (!url.endsWith("/orders/recover")) return false;
  if (response.status === 403) return true;
  try {
    return (await response.clone().json())?.code !== "HTTP_404";
  } catch {
    return true;
  }
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface ApiClientOptions {
  registered?: Registration;
  local?: boolean;
  baseUrl: string;
  storeId: Uuid;
  token: string;
  fetch: FetchLike;
}

export interface ApiClient {
  readonly connection?: Connection;
  readonly desk?: Desk;
  readonly storeId: string;
  previewClosing(data: import("./types").ClosingRequest): Promise<import("./types").ClosingResult>;
  readonly local?: boolean;
  quotePizzaPrices(data: PizzaPriceQuoteRequest): Promise<CatalogPlan>;
  listMenuGroups(): Promise<MenuGroup[]>;
  createMenuGroup(name: string, idempotencyKey: string): Promise<MenuGroup>;
  updateMenuGroup(
    id: Uuid,
    version: number,
    body: Pick<MenuGroupPatch, "name" | "sort_order">,
  ): Promise<MenuGroup>;
  deleteMenuGroup(id: Uuid, version: number): Promise<void>;
  listMenuItems(): Promise<MenuItem[]>;
  getMenuItem(id: Uuid): Promise<MenuItemDetail>;
  createMenuItem(
    body: Pick<MenuItemCreate, "name" | "price" | "menu_group_id" | "option_group_ids">,
    idempotencyKey: string,
  ): Promise<MenuItem>;
  updateMenuItem(id: Uuid, version: number, body: MenuItemPatch): Promise<MenuItem>;
  setOptionSaleStatus(groupId: Uuid, optionId: Uuid, status: SaleStatus): Promise<OptionGroup>;
  quoteOrder(body: OrderCreateRequest): Promise<OrderQuote>;
  createOrder(body: OrderCreateRequest, idempotencyKey: string): Promise<OrderCreated>;
  recoverOrder(body: OrderCreateRequest, idempotencyKey: string): Promise<Order>;
  listOrders(query?: OrderListQuery): Promise<OrderPage>;
  quoteOrderEdit(
    id: Uuid,
    version: number,
    items: OrderEditQuoteRequest["items"],
  ): Promise<OrderEditQuote>;
  updateOrder(id: Uuid, version: number, body: OrderPatch): Promise<OrderUpdated>;
  getOrder(id: Uuid): Promise<Order>;
  recordPayment(
    id: Uuid,
    body: { payment_method: PaymentMethod | null; payment_status: PaymentStatus },
    idempotencyKey: string,
    expected: Pick<Order, "version" | "total">,
  ): Promise<PaymentRecorded>;
  searchCustomers(q: string): Promise<Customer[]>;
  getCustomer(id: Uuid): Promise<CustomerDetail>;
  createCustomer(body: CustomerInput, idempotencyKey: string): Promise<CustomerCreated>;
  updateCustomer(
    id: Uuid,
    version: number,
    body: Omit<CustomerInput, "phone">,
  ): Promise<CustomerUpdated>;
}

/**
 * 계약 경로 그대로 HTTP를 부르는 클라이언트. fetch만 갈아 끼우면 Mock과 실제 서버를 오간다.
 * 가격·옵션 규칙은 여기서도 화면에서도 계산하지 않는다(서버만 계산, ADR-005).
 */
export function createApiClient(options: ApiClientOptions): ApiClient {
  const root = `${options.baseUrl}/v1/stores/${options.storeId}`;

  const connection = options.registered
    ? createConnection(options.registered, options.fetch, async () => {
        const [groups, items] = await Promise.all([
          listAll<MenuGroup>("/menu-groups"),
          listAll<MenuItem>("/menu-items"),
        ]);
        return { groups, items };
      })
    : undefined;
  if (connection) options = { ...options, fetch: connection.fetch };

  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    headers.set("Authorization", `Bearer ${options.token}`);
    if (init.body !== undefined) headers.set("Content-Type", "application/json");
    let response: Response;
    try {
      response = await options.fetch(`${root}${path}`, { ...init, headers });
    } catch (error) {
      throw new NetworkError(error);
    }
    if (path === "/orders/recover" && response.ok && response.status !== 200)
      throw new NetworkError("unexpected recovery status");
    if (response.status === 204) return undefined as T;
    let body: unknown;
    try {
      body = await response.json();
    } catch (error) {
      if (error instanceof TypeError) connection?.disconnect();
      throw new NetworkError(error);
    }
    if (!response.ok) throw new ApiError(body as Problem);
    return body as T;
  }

  async function listAll<T>(path: string): Promise<T[]> {
    const items: T[] = [];
    let cursor: string | null = null;
    do {
      const query = new URLSearchParams({ limit: "100" });
      if (cursor) query.set("cursor", cursor);
      const page: Page<T> = await request<Page<T>>(`${path}?${query}`);
      items.push(...page.items);
      cursor = page.next_cursor;
    } while (cursor);
    return items;
  }

  return {
    connection,
    desk: options.registered ? registeredDesk(options, options.registered) : undefined,
    local: options.local,
    storeId: options.storeId,
    previewClosing: (data) =>
      request("/closing/preview", { method: "POST", body: JSON.stringify(data) }),
    quotePizzaPrices: (data) =>
      request<CatalogPlan>("/catalog/pizza-prices/quote", {
        method: "POST",
        body: JSON.stringify(data),
        cache: "no-store",
      }),
    listMenuGroups: () => listAll<MenuGroup>("/menu-groups"),
    createMenuGroup: (name, idempotencyKey) =>
      request<MenuGroup>("/menu-groups", {
        method: "POST",
        body: JSON.stringify({ name }),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    updateMenuGroup: (id, version, body) =>
      request<MenuGroup>(`/menu-groups/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
        headers: { "If-Match": String(version) },
      }),
    deleteMenuGroup: (id, version) =>
      request<void>(`/menu-groups/${id}`, {
        method: "DELETE",
        headers: { "If-Match": String(version) },
      }),
    listMenuItems: () => listAll<MenuItem>("/menu-items"),
    getMenuItem: (id) => {
      const load = () => request<MenuItemDetail>(`/menu-items/${id}`);
      return connection ? connection.detail(id, load) : load();
    },
    createMenuItem: (body, idempotencyKey) =>
      request<MenuItem>("/menu-items", {
        method: "POST",
        body: JSON.stringify(body),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    updateMenuItem: (id, version, body) =>
      request<MenuItem>(`/menu-items/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
        headers: { "If-Match": String(version) },
      }),
    setOptionSaleStatus: (groupId, optionId, status) =>
      request<OptionGroup>(`/option-groups/${groupId}/options/${optionId}`, {
        method: "PATCH",
        body: JSON.stringify({ sale_status: status }),
      }),
    quoteOrder: (body) =>
      request<OrderQuote>("/orders/quote", { method: "POST", body: JSON.stringify(body) }),
    createOrder: (body, idempotencyKey) =>
      request<OrderCreated>("/orders", {
        method: "POST",
        body: JSON.stringify(body),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    recoverOrder: (body, idempotencyKey) =>
      request<Order>("/orders/recover", {
        method: "POST",
        cache: "no-store",
        redirect: "error",
        body: JSON.stringify(body),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    listOrders: (query = {}) => {
      const params = new URLSearchParams({ limit: "100" });
      for (const [key, value] of Object.entries(query))
        if (value != null && value !== "") params.set(key, String(value));
      return request<OrderPage>(`/orders?${params}`);
    },
    quoteOrderEdit: (id, version, items) =>
      request<OrderEditQuote>(`/orders/${id}/quote`, {
        method: "POST",
        headers: { "If-Match": String(version) },
        body: JSON.stringify({ items }),
      }),
    updateOrder: (id, version, body) =>
      request<OrderUpdated>(`/orders/${id}`, {
        method: "PATCH",
        headers: { "If-Match": String(version) },
        body: JSON.stringify(body),
      }),
    getOrder: (id) => request<Order>(`/orders/${id}`),
    recordPayment: async (id, body, idempotencyKey, expected) => {
      if (options.local) throw new Error("수금 기록은 가상 매장에서만 지원해요.");
      return request<PaymentRecorded>(`/orders/${id}/payment`, {
        method: "POST",
        headers: {
          "Idempotency-Key": idempotencyKey,
          "If-Match": String(expected.version),
          "X-Kino-Expected-Total": String(expected.total.amount),
        },
        body: JSON.stringify(body),
      });
    },
    searchCustomers: async (q) => {
      const params = new URLSearchParams({ q, limit: "20" });
      return (await request<Page<Customer>>(`/customers?${params}`)).items;
    },
    getCustomer: (id) => request<CustomerDetail>(`/customers/${id}`),
    createCustomer: (body, idempotencyKey) =>
      request<CustomerCreated>("/customers", {
        method: "POST",
        body: JSON.stringify(body),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    updateCustomer: (id, version, body) =>
      request<CustomerUpdated>(`/customers/${id}`, {
        method: "PATCH",
        body: JSON.stringify(body),
        headers: { "If-Match": String(version) },
      }),
  };
}
