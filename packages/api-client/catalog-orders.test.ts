import type { components } from "./schema";

type Api = components["schemas"];
const line: Api["OrderItemInput"] = {
  menu_item_id: "01940c68-6c00-7000-8000-000000000001",
  quantity: 2,
  options: [{ option_id: "01940c68-6c00-7000-8000-000000000002" }],
};
const order: Api["OrderCreateRequest"] = { items: [line] };
declare const quote: Api["OrderQuote"];
const total: Api["Money"] = quote.total;
declare const created: Api["OrderCreated"];
const channel: "pos" = created.channel;
// @ts-expect-error Menu creation requires a price.
const missing: Api["MenuItemCreate"] = { name: "콤비" };
// @ts-expect-error A line must specify a quantity.
delete line.quantity;
// @ts-expect-error Only Core can supply a price.
line.price = total;
// @ts-expect-error Successful creation returns no contact data.
created.contact;
// @ts-expect-error Order lines are required.
delete order.items;
