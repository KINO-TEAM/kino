import { expect, it } from "vitest";
import { createApiClient } from "./client";

it("장부 요청은 숫자 limit와 커서를 보존하고 null 필터는 제외한다", async () => {
  let sent = "";
  const api = createApiClient({
    baseUrl: "",
    storeId: "example",
    token: "synthetic",
    fetch: async (url) => {
      sent = url;
      return Response.json({ items: [] });
    },
  });
  await api.listOrders({
    limit: 2,
    cursor: "part+1",
    status: "accepted",
    payment_status: null,
    customer_id: "",
    business_date: undefined,
  });
  const params = new URL(sent, "http://localhost").searchParams;
  expect(Object.fromEntries(params)).toEqual({ limit: "2", cursor: "part+1", status: "accepted" });
});
