import type { components } from "../../../../../packages/api-client/schema";
import type { ApiClient } from "./client";
import type { OrderCreated, OrderItemInput } from "./types";

type Same<A, B> =
  (<T>() => T extends A ? 1 : 2) extends <T>() => T extends B ? 1 : 2 ? true : false;
type Wire = components["schemas"];
type Check<T extends true> = T;
export type MenuAndOrderWireChecks = [
  Check<Same<NonNullable<OrderItemInput["options"]>[number]["quantity"], number | undefined>>,
  Check<Same<Extract<keyof OrderCreated, "memo" | "contact" | "items">, never>>,

  Check<Same<Wire["MenuItemDetail"], Awaited<ReturnType<ApiClient["getMenuItem"]>>>>,
  Check<Same<Wire["OrderPage"], Awaited<ReturnType<ApiClient["listOrders"]>>>>,
  Check<Same<Wire["OrderQuote"], Awaited<ReturnType<ApiClient["quoteOrder"]>>>>,
  Check<Same<Wire["OrderCreated"], Awaited<ReturnType<ApiClient["createOrder"]>>>>,
  Check<Same<Wire["OrderEditQuoteRequest"]["items"], Parameters<ApiClient["quoteOrderEdit"]>[2]>>,
  Check<Same<Wire["OrderEditQuote"], Awaited<ReturnType<ApiClient["quoteOrderEdit"]>>>>,
  Check<Same<Wire["OrderCreateRequest"], Parameters<ApiClient["createOrder"]>[0]>>,
  Check<Same<Wire["OrderPatch"], Parameters<ApiClient["updateOrder"]>[2]>>,
];
