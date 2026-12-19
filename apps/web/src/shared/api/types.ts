// 메뉴·주문 계약 초안 v1(docs/contracts/menu-orders-v1-draft.md)의 화면용 타입.
// ADR-013에 따른 임시 수기 타입. 기반 PR 4 병합 후 메뉴·주문 타입을 생성할 수 있게 되면
// 별도 POS PR에서 packages/api-client의 생성 타입으로 전환한다.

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

export type FulfillmentType = "delivery" | "takeout" | "dine_in";
/** ⚠️ 값 목록 임시(테이블 설계 6절). */
export type PaymentMethod = "card" | "cash" | "transfer" | "platform_prepaid" | "other";
export type PaymentStatus = "paid" | "unpaid";
export type AdjustmentKind = "discount" | "delivery_fee" | "packaging_fee" | "other_fee";

export interface AdjustmentInput {
  kind: AdjustmentKind;
  name: string;
  amount: number;
}

export interface Adjustment {
  kind: AdjustmentKind;
  name: string;
  amount: Money;
}

/** 주문 당시 연락처 사본(order_contacts, D09). */
export interface OrderContact {
  customer_name: string | null;
  phone: string | null;
  address: string | null;
  address_detail: string | null;
}

/** 계약 3-3절 제안 필드는 모두 선택이다. */
export interface OrderCreateRequest {
  items: OrderItemInput[];
  memo?: string;
  fulfillment_type?: FulfillmentType;
  table_label?: string;
  customer_id?: Uuid;
  contact?: Partial<OrderContact>;
  store_request?: string;
  rider_request?: string;
  utensils_needed?: boolean;
  adjustments?: AdjustmentInput[];
  payment_method?: PaymentMethod;
  payment_status?: PaymentStatus;
}

/** 수정 시 원 주문의 항목만 참조할 수 있다. 새 항목에는 ID를 보내지 않는다. */
export type OrderEditItem = OrderItemInput & { order_item_id?: Uuid };
export interface OrderEditQuote {
  items: Pick<OrderQuoteItem, "name" | "selected_options" | "line_total">[];
  total: Money;
}

/** 견적 확인값으로 가격을 지정할 수 없다. */
export type OrderPatch = Pick<
  OrderCreateRequest,
  "memo" | "store_request" | "rider_request" | "utensils_needed"
> & {
  items?: OrderEditItem[];
  expected_total?: number;
};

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
  order_no: number;
  status: OrderStatus;
  channel: OrderChannel;
  fulfillment_type: FulfillmentType;
  table_label: string | null;
  customer_id: Uuid | null;
  contact: OrderContact | null;
  store_request: string | null;
  rider_request: string | null;
  utensils_needed: boolean;
  items: OrderItem[];
  items_total: Money;
  adjustments: Adjustment[];
  total: Money;
  payment_method: PaymentMethod | null;
  payment_status: PaymentStatus;
  paid_at: Timestamp | null;
  memo: string | null;
  ordered_at: Timestamp;
  business_date: BusinessDate;
  created_by: { actor_type: "user" | "ai" | "system"; actor_id: Uuid };
  version: number;
}

/** 주문 생성·재시도 응답. 상세는 별도로 조회한다. */
export type OrderCreated = Pick<
  Order,
  "id" | "order_no" | "status" | "total" | "ordered_at" | "business_date" | "version"
> & { channel: "pos" };

export interface OrderSummary {
  id: Uuid;
  order_no: number;
  status: OrderStatus;
  channel: OrderChannel;
  fulfillment_type: FulfillmentType;
  table_label: string | null;
  payment_method: PaymentMethod | null;
  payment_status: PaymentStatus;
  customer_id: Uuid | null;
  /** 목록용으로 가린 연락처(제안, 계약 3-3절, D09). */
  contact_masked: {
    customer_name: string | null;
    phone_last4: string | null;
    address_short: string | null;
  } | null;
  /** 목록에는 메모와 요청 원문을 싣지 않는다. */
  has_note: boolean;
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
  by_fulfillment: { fulfillment_type: FulfillmentType; order_count: number; total: Money }[];
  unpaid: { order_count: number; total: Money };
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
  items_total: Money;
  adjustments: Adjustment[];
  total: Money;
}

/** 단골 손님(제안, 계약 3-3절, D09). 번호는 숫자만. */
export interface Customer {
  id: Uuid;
  phone: string;
  name: string | null;
  address: string | null;
  address_detail: string | null;
  memo: string | null;
  order_count: number;
  total_spent: Money;
  /** 미수 주문 합계(제안, 계약 3-4절). */
  unpaid_total: Money;
  last_ordered_at: Timestamp | null;
  version: number;
  created_at: Timestamp;
  updated_at: Timestamp;
}

/** 계약 3-3절. 상세 개인정보는 조회 응답으로만 받는다. */
export type CustomerCreated = Pick<Customer, "id" | "version" | "created_at">;
export type CustomerUpdated = Pick<Customer, "id" | "version" | "updated_at">;
export type PaymentRecorded = Pick<
  Order,
  "id" | "payment_method" | "payment_status" | "paid_at" | "version"
>;

export interface CustomerDetail extends Customer {
  recent_orders: OrderSummary[];
  /** 많이 시킨 메뉴 5개(제안, 계약 3-4절). */
  top_items: { name: string; quantity: number }[];
}

export interface MenuItemPatch {
  name?: string;
  price?: Money;
  sale_status?: SaleStatus;
  menu_group_id?: Uuid | null;
}

export interface CustomerInput {
  phone: string;
  name?: string | null;
  address?: string | null;
  address_detail?: string | null;
  memo?: string | null;
}

export interface OrderListQuery {
  business_date?: string;
  cursor?: string;
  fulfillment_type?: FulfillmentType;
  payment_status?: PaymentStatus;
  customer_id?: Uuid;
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
