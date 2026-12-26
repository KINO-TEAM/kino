import { expect, it } from "vitest";
import ops from "../../../../fixtures/mvp/operations.json";
import shift from "../../../../fixtures/mvp/shift.json";
import six from "../../../../fixtures/mvp/six.json";
import { loadAt, notice, type LoadTicket } from "../pos/rehearsal/peak";
import { createApiClient } from "../shared/api/client";
import { createMockServer, MOCK_STORE_ID } from "../shared/api/mock/server";

it("SIM-34 Host 없이 수동 혼잡 확인과 홀 주문 접수를 같은 영업일에 재생한다", async () => {
  expect([ops, shift, six].every((row) => row.synthetic)).toBe(true);
  const ref = six.cases.find((row) => row.reference.target.kind === "load")!.reference;
  expect(ref.target.business_date).toBe(shift.business_date);
  expect(ref.store_id).toBe(shift.store_id);
  const minute = (time: string) => Date.parse(time) / 60000;
  const observed = minute(shift.as_of);
  const ticket = (
    order: string,
    at: string,
    pies: number,
    stage: LoadTicket["stage"],
  ): LoadTicket => ({ store: shift.store_id, order, version: 1, stage, pies, since: minute(at) });
  const { phone, courier } = shift.pos;
  const { ddangyo } = shift.external;
  const load = loadAt(shift.store_id, observed, [
    ticket(phone.id, phone.accepted_at, phone.recipe_counts.beef_r, "오븐"),
    { ...ticket(phone.id, phone.accepted_at, 7, "제조"), store: shift.other_store_id },
    ticket(courier.id, courier.accepted_at, courier.recipe_counts.pepperoni_f, "제조"),
    ticket(ddangyo.id, ddangyo.accepted_at, ddangyo.recipe_counts.combo_l, "제조"),
  ]);
  expect(load.제조.pies + load.오븐.pies).toBe(ops.load.unfinished_pizzas);
  expect(load.오븐.wait).toBe(ops.load.oldest_minutes);
  const threshold = 4;
  const current = {
    load,
    threshold,
    peak: load.제조.pies + load.오븐.pies + load.포장.pies >= threshold,
    ordinary: ["일반"],
    required: ["미접수"],
    observed,
    now: observed,
    validFor: 3,
    declined: false,
  };
  expect(notice(current)).toEqual({ suggest: true, alerts: ["미접수"] });
  expect(notice({ ...current, declined: true })).toEqual({ suggest: false, alerts: ["미접수"] });

  expect(notice({ ...current, threshold: threshold + 1 }).suggest).toBe(false);
  expect(notice({ ...current, now: observed + current.validFor }).suggest).toBe(false);

  // The practice API has its own isolated synthetic store. Reuse only the clock and items.
  const server = createMockServer({ now: () => new Date(shift.as_of) });
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: server.fetch,
  });
  const { items, table_label } = shift.pos.hall.request;
  const body = { items, fulfillment_type: "dine_in" as const, table_label };
  const saved = await api.createOrder(body, "manual");
  expect((await api.createOrder(body, "manual")).id).toBe(saved.id);
  const result = await api.getOrder(saved.id);
  expect(result.business_date).toBe(shift.business_date);
  expect(result.total.amount).toBe(shift.pos.hall.total_krw);
  const other = createApiClient({
    baseUrl: "",
    storeId: shift.other_store_id,
    token: "dev",
    fetch: server.fetch,
  });
  await expect(other.getOrder(saved.id)).rejects.toMatchObject({
    problem: { code: "STORE_NOT_FOUND" },
  });
});
