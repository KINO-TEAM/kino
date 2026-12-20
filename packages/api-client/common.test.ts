import type { components } from "./schema";

type Schemas = components["schemas"];
const price: Schemas["Money"] = { amount: 500, currency: "KRW" };
const query: Schemas["PageQuery"] = {};
const error: Schemas["Problem"] = {
  type: "about:blank",
  title: "Bad Request",
  code: "INVALID",
  status: 400,
  detail: "입력값을 확인해 주세요.",
  correlation_id: "01940c68-6c00-7000-8000-000000000001",
};
// @ts-expect-error Fixed KRW at the wire boundary.
price.currency = "USD";
// @ts-expect-error HTTP problem responses always carry the trace ID.
delete error.correlation_id;
// @ts-expect-error The query model consumes a number.
query.limit = "10";
