import type { ApiClient } from "../shared/api/client";
import type { Order, PaymentMethod, Uuid } from "../shared/api/types";

/**
 * 결과를 아직 모르는 수금. 주문마다 마지막 요청 하나를 기억한다.
 * 화면이 닫혀도 남도록 컴포넌트가 아니라 API 클라이언트에 묶는다. 새로고침하면 사라진다.
 */
const unconfirmed = new WeakMap<ApiClient, Map<Uuid, { input: string; key: string }>>();

function pendingOf(api: ApiClient) {
  let pending = unconfirmed.get(api);
  if (!pending) unconfirmed.set(api, (pending = new Map()));
  return pending;
}

/**
 * 수금을 기록한다. 응답을 잃은 뒤 같은 요청을 다시 보내면 처음 키를 쓴다.
 * 표시한 주문 개정·총액·수단이 바뀌면 다시 확인한 새 의도다.
 */
export async function receivePayment(api: ApiClient, order: Order, method: PaymentMethod) {
  const { id: orderId, version, total } = order;
  const expected = { version, total };
  const body = { payment_method: method, payment_status: "paid" } as const;
  const input = JSON.stringify([version, total.amount, body]);
  const pending = pendingOf(api);
  let request = pending.get(orderId);
  if (request?.input !== input) {
    request = { input, key: crypto.randomUUID() };
    pending.set(orderId, request);
  }
  const paid = await api.recordPayment(orderId, body, request.key, expected);
  if (pending.get(orderId) === request) pending.delete(orderId);
  return paid;
}

/** 조회한 주문이 이미 받음이면 더 확인할 수금이 없다. 나중의 수금은 새 키를 쓴다. */
export function confirmPayment(api: ApiClient, order: Order) {
  if (order.payment_status === "paid") pendingOf(api).delete(order.id);
}
