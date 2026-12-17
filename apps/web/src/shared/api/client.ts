import type {
  MenuGroup,
  MenuItem,
  MenuItemDetail,
  Order,
  OrderCreateRequest,
  OrderPage,
  OrderQuote,
  Page,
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

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export interface ApiClientOptions {
  baseUrl: string;
  storeId: Uuid;
  token: string;
  fetch: FetchLike;
}

export interface ApiClient {
  listMenuGroups(): Promise<MenuGroup[]>;
  listMenuItems(): Promise<MenuItem[]>;
  getMenuItem(id: Uuid): Promise<MenuItemDetail>;
  quoteOrder(body: OrderCreateRequest): Promise<OrderQuote>;
  createOrder(body: OrderCreateRequest, idempotencyKey: string): Promise<Order>;
  listOrders(query?: { business_date?: string; cursor?: string }): Promise<OrderPage>;
  getOrder(id: Uuid): Promise<Order>;
}

/**
 * 계약 경로 그대로 HTTP를 부르는 클라이언트. fetch만 갈아 끼우면 Mock과 실제 서버를 오간다.
 * 가격·옵션 규칙은 여기서도 화면에서도 계산하지 않는다(서버만 계산, ADR-005).
 */
export function createApiClient(options: ApiClientOptions): ApiClient {
  const root = `${options.baseUrl}/v1/stores/${options.storeId}`;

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
    const body: unknown = await response.json();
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
    listMenuGroups: () => listAll<MenuGroup>("/menu-groups"),
    listMenuItems: () => listAll<MenuItem>("/menu-items"),
    getMenuItem: (id) => request<MenuItemDetail>(`/menu-items/${id}`),
    quoteOrder: (body) =>
      request<OrderQuote>("/orders/quote", { method: "POST", body: JSON.stringify(body) }),
    createOrder: (body, idempotencyKey) =>
      request<Order>("/orders", {
        method: "POST",
        body: JSON.stringify(body),
        headers: { "Idempotency-Key": idempotencyKey },
      }),
    listOrders: (query = {}) => {
      const params = new URLSearchParams({ limit: "100" });
      if (query.business_date) params.set("business_date", query.business_date);
      if (query.cursor) params.set("cursor", query.cursor);
      return request<OrderPage>(`/orders?${params}`);
    },
    getOrder: (id) => request<Order>(`/orders/${id}`),
  };
}
