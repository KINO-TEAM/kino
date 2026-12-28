// Python 계약에서 생성한 전송 타입이다. 화면 전용 고객·수금 제안은 아래에서 관리한다.
import type { components } from "../../../../../packages/api-client/schema";

type Api = components["schemas"];

export type Uuid = Api["Order"]["id"];
export type Timestamp = Api["Order"]["ordered_at"];
export type BusinessDate = Api["Order"]["business_date"];
export type Page<T> = Omit<Api["Page_MenuItem_"], "items"> & { items: T[] };
export type Money = Api["Money"];
export type CatalogPlan = Api["CatalogPlan"];
export type PizzaPriceQuoteRequest = Api["PizzaPriceQuoteRequest"];
export type MenuGroup = Api["MenuGroup"];
export type Option = Api["Option"];
export type OptionGroup = Api["OptionGroup"];
export type MenuItem = Api["MenuItem"];
export type MenuItemDetail = Api["MenuItemDetail"];
export type SelectedOptionInput = Api["SelectedOptionInput"];
export type OrderItemInput = Api["OrderItemInput"];
export type AdjustmentInput = Api["AdjustmentInput"];
export type Adjustment = Api["Adjustment"];
export type OrderContact = Api["OrderContact"];
export type OrderCreateRequest = Api["OrderCreateRequest"];
export type OrderEditItem = Api["OrderEditItem"];
export type OrderEditQuote = Api["OrderEditQuote"];
export type OrderPatch = Api["OrderPatch"];
export type SelectedOption = Api["SelectedOption"];
export type OrderItem = Api["OrderItem"];
export type Order = Api["Order"];
export type OrderCreated = Api["OrderCreated"];
export type OrderSummary = Api["OrderSummary"];
export type OrderItemLine = Api["OrderItemLine"];
export type OrderDaySummary = Api["OrderDaySummary"];
export type OrderPage = Api["OrderPage"];
export type OrderQuoteItem = Api["OrderQuoteItem"];
export type OrderQuote = Api["OrderQuote"];
export type MenuItemPatch = Api["MenuItemPatch"];
export type OrderListQuery = Api["OrderListQuery"];
export type Problem = Api["Problem"];
export type MenuGroupPatch = Api["MenuGroupPatch"];
export type MenuItemCreate = Api["MenuItemCreate"];
export type OrderUpdated = Api["OrderUpdated"];
export type OrderEditQuoteRequest = Api["OrderEditQuoteRequest"];
export type SaleStatus = MenuItem["sale_status"];
export type PriceRule = OptionGroup["price_rule"];
export type PaymentStatus = Order["payment_status"];
export type FulfillmentType = Order["fulfillment_type"];
export type OrderStatus = Order["status"];
export type OrderChannel = Order["channel"];
export type AdjustmentKind = Adjustment["kind"];
export type PaymentMethod = NonNullable<Order["payment_method"]>;

// 연습 서버 전용 제안. 고객 명부와 수금 계약 확정 전까지 유지한다.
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

export interface CustomerInput {
  phone: string;
  name?: string | null;
  address?: string | null;
  address_detail?: string | null;
  memo?: string | null;
}
export type ClosingRequest = Api["ClosingRequest"];
export type ClosingResult = Api["ClosingResult"];
