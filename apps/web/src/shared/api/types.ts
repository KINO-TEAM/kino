// 메뉴·주문 계약 초안 v1(docs/contracts/menu-orders-v1-draft.md)의 화면용 타입.
// 계약 정본 형식과 생성 방식은 D08 미결정이라 임시로 손으로 옮겼다. D08이 정해지면
// packages/api-client 생성물로 바꾸고 이 파일은 지운다.

export type Uuid = string;
/** 시간대가 붙은 ISO-8601 문자열. 서버가 찍는다. */
export type Timestamp = string;
/** YYYY-MM-DD, 한국 시간 영업일. */
export type BusinessDate = string;

export interface Money {
  amount: number;
  currency: "KRW";
}

export type SaleStatus = "on_sale" | "sold_out";
export type PriceRule = "sum" | "max";

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface MenuGroup {
  id: Uuid;
  name: string;
  description: string | null;
  sort_order: number;
  version: number;
  created_at: Timestamp;
  updated_at: Timestamp;
}

export interface Option {
  id: Uuid;
  name: string;
  price_delta: Money;
  sale_status: SaleStatus;
  max_quantity: number;
  sort_order: number;
}

export interface OptionGroup {
  id: Uuid;
  name: string;
  min_select: number;
  max_select: number;
  price_rule: PriceRule;
  options: Option[];
  sort_order: number;
  version: number;
  created_at: Timestamp;
  updated_at: Timestamp;
}

export interface MenuItem {
  id: Uuid;
  name: string;
  price: Money;
  sale_status: SaleStatus;
  sort_order: number;
  menu_group_id: Uuid | null;
  option_group_ids: Uuid[];
  version: number;
  created_at: Timestamp;
  updated_at: Timestamp;
}

/** 단건 조회는 option_groups를 펼쳐서 준다. */
export interface MenuItemDetail extends MenuItem {
  option_groups: OptionGroup[];
}

export interface SelectedOptionInput {
  option_id: Uuid;
  quantity?: number;
}

export interface OrderItemInput {
  menu_item_id: Uuid;
  quantity: number;
  options?: SelectedOptionInput[];
}

export interface OrderCreateRequest {
  items: OrderItemInput[];
  memo?: string;
}

export interface SelectedOption {
  option_group_id: Uuid | null;
  option_group_name: string;
  price_rule: PriceRule;
  option_id: Uuid | null;
  name: string;
  price_delta: Money;
  quantity: number;
}

export interface OrderItem {
  id: Uuid;
  menu_item_id: Uuid | null;
  name: string;
  selected_options: SelectedOption[];
  unit_price: Money;
  quantity: number;
  line_total: Money;
}

export type OrderStatus = "accepted";
export type OrderChannel = "pos" | "baemin" | "coupang_eats" | "yogiyo" | "ddangyo";

export interface Order {
  id: Uuid;
  status: OrderStatus;
  channel: OrderChannel;
  items: OrderItem[];
  total: Money;
  memo: string | null;
  ordered_at: Timestamp;
  business_date: BusinessDate;
  created_by: { actor_type: "user" | "ai" | "system"; actor_id: Uuid };
  version: number;
}

export interface OrderSummary {
  id: Uuid;
  status: OrderStatus;
  channel: OrderChannel;
  total: Money;
  item_count: number;
  /** 표시용 메뉴·옵션 이름과 수량. 금액 없음(제안, 계약 3-2절). */
  item_lines: OrderItemLine[];
  ordered_at: Timestamp;
  business_date: BusinessDate;
}

export interface OrderItemLine {
  name: string;
  quantity: number;
  option_names: string[];
}

/** 영업일 전체 건수·합계. 서버가 계산한다(제안, 계약 3-2절). */
export interface OrderDaySummary {
  order_count: number;
  total: Money;
  by_channel: { channel: OrderChannel; order_count: number; total: Money }[];
  /** hour는 한국 시각 0~23. 영업일 순서(마감 시각부터)로 온다. */
  by_hour: { hour: number; order_count: number; total: Money }[];
}

/** 주문 목록 응답. business_date는 실제로 조회한 영업일(제안, 계약 3-2절). */
export interface OrderPage extends Page<OrderSummary> {
  business_date: BusinessDate;
  summary: OrderDaySummary;
}

/** 주문 미리 계산 결과(제안, 계약 3-2절). 저장하지 않는다. */
export interface OrderQuoteItem {
  menu_item_id: Uuid;
  name: string;
  selected_options: SelectedOption[];
  unit_price: Money;
  quantity: number;
  line_total: Money;
}

export interface OrderQuote {
  items: OrderQuoteItem[];
  total: Money;
}

export interface Problem {
  type: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  errors?: Record<string, string | null>[];
  correlation_id: string;
}
