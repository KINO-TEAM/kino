import { isCanonicalUuid } from "../shared/uuid";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { ApiError } from "../shared/api/client";
import { useApi } from "../shared/api/context";
import type { Order, OrderCreateRequest, OrderCreated, Money } from "../shared/api/types";
import type { DraftDevice, SavedDraft } from "./deviceDraft";

const money = (m: Money) =>
  m?.currency === "KRW" && Number.isSafeInteger(m.amount) && m.amount >= 0;
function accepted(order: OrderCreated | Order) {
  return (
    isCanonicalUuid(order?.id) &&
    order.order_no > 0 &&
    Number.isSafeInteger(order.order_no) &&
    order.status === "accepted" &&
    order.channel === "pos" &&
    order.version === 1 &&
    /^\d{4}-\d{2}-\d{2}$/.test(order.business_date) &&
    Number.isFinite(Date.parse(order.ordered_at)) &&
    money(order.total)
  );
}

function original(order: Order, actor: string, body: OrderCreateRequest) {
  return (
    accepted(order) &&
    !("store_id" in order) &&
    order.created_by?.actor_type === "user" &&
    order.created_by.actor_id === actor &&
    order.fulfillment_type === "takeout" &&
    order.payment_status === "unpaid" &&
    order.payment_method === null &&
    order.paid_at === null &&
    order.customer_id === null &&
    order.contact === null &&
    order.memo === null &&
    order.table_label === null &&
    order.store_request === null &&
    order.rider_request === null &&
    order.utensils_needed === false &&
    Array.isArray(order.adjustments) &&
    !order.adjustments.length &&
    money(order.items_total) &&
    order.items_total.amount === order.total.amount &&
    Array.isArray(order.items) &&
    order.items.length === body.items.length &&
    order.items.every((line, index) => {
      const item = body.items[index]!;
      const options = item.options ?? [];
      return (
        isCanonicalUuid(line.id) &&
        typeof line.name === "string" &&
        money(line.line_total) &&
        money(line.unit_price) &&
        line.menu_item_id === item.menu_item_id &&
        line.quantity === item.quantity &&
        Array.isArray(line.selected_options) &&
        line.selected_options.length === options.length &&
        line.selected_options.every(
          (o, i) =>
            o.option_id === options[i]!.option_id &&
            o.quantity === (options[i]!.quantity ?? 1) &&
            typeof o.name === "string" &&
            o.price_delta?.currency === "KRW" &&
            Number.isSafeInteger(o.price_delta.amount),
        )
      );
    })
  );
}

// All other failures, including malformed successes and key conflicts, stay pending.
const rejected = new Set([
  "WRITE_NOT_COMMITTED",
  "WRITE_UNAVAILABLE",
  "MENU_ITEM_NOT_FOUND",
  "MENU_ITEM_SOLD_OUT",
  "OPTION_SELECTION_INVALID",
  "OPTION_SOLD_OUT",
  "CATALOG_CHANGED",
  "ORDER_FIELDS_UNSUPPORTED",
  "VALIDATION_FAILED",
]);

export function useDeviceOrder(
  device: DraftDevice | undefined,
  restored: SavedDraft | undefined,
  request: OrderCreateRequest | null,
) {
  const api = useApi();
  const [sheet] = useState(() => device?.book.sheet(restored));
  const [pending, setPending] = useState(Boolean(restored?.key));
  const [recovered, setRecovered] = useState<Order | null>(null);
  const [busy, setBusy] = useState(false);
  const generation = device?.epoch();
  const [failedAt, setFailedAt] = useState(device?.failed ? generation : undefined);
  const failed = !!device && (device.failed || generation == null || generation === failedAt);
  const [clockSkew, setClockSkew] = useState(!!restored?.clockSkew);
  const [expired, setExpired] = useState(false);
  const [expiry, setExpiry] = useState(sheet?.expires() ?? null);
  const [message, setMessage] = useState("");
  const inFlight = useRef(false);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    if (!sheet || pending || recovered || failed || expired) return;
    sheet.edit(request).then(
      () => setExpiry(sheet.expires()),
      () => setFailedAt(generation),
    );
  }, [sheet, request, pending, recovered, failed, expired, generation]);

  useEffect(() => {
    if (!device || !expiry || recovered) return;
    const expire = () => {
      if (Date.now() < expiry) return;
      setExpired(true);
      void device.book.clean().catch(() => setFailedAt(generation));
    };
    const timer = window.setTimeout(expire, Math.max(0, expiry - Date.now()));
    window.addEventListener("focus", expire);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("focus", expire);
    };
  }, [device, expiry, recovered, generation]);

  async function closeDraft(discard: boolean, done: () => void) {
    if (
      !device ||
      !sheet ||
      !request ||
      inFlight.current ||
      failed ||
      expired ||
      recovered ||
      generation == null ||
      device.epoch() !== generation ||
      device.book.store !== api.storeId
    )
      return;
    if (
      pending &&
      (!discard ||
        !window.confirm(
          "주문 장부에서 접수 여부를 대조했나요? 확인하면 이 기기의 초안과 최초 키만 폐기합니다. 주문은 취소되지 않습니다.",
        ))
    )
      return;
    inFlight.current = true;
    setBusy(true);
    try {
      if (pending) {
        await sheet.pending();
        if (!mounted.current || device.epoch() !== generation) return;
        await sheet.confirm();
      } else {
        await sheet.edit(discard ? null : request);
      }
      if (mounted.current && device.epoch() === generation) done();
    } catch {
      setFailedAt(generation);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  async function run(done: (order: OrderCreated) => void) {
    if (!device || !sheet || !request || inFlight.current || failed || expired || recovered) return;
    const epoch = device.epoch();
    const live = () =>
      mounted.current &&
      epoch !== null &&
      device.epoch() === epoch &&
      device.book.store === api.storeId;
    if (!live()) return;
    inFlight.current = true;
    setBusy(true);
    setMessage("");
    try {
      if (pending) {
        const first = await sheet.pending();
        setClockSkew(sheet.clockSkew());
        if (!live()) return;
        let order: Order;
        try {
          order = await api.recoverOrder(first.body, first.key);
          if (!live()) return;
          if (!original(order, device.book.actor, first.body)) {
            setMessage("접수 결과 미확인 · 주문 내역이 일치하지 않아요. 장부와 대조하세요.");
            return;
          }
        } catch {
          if (live())
            setMessage("접수 결과 미확인 · 조회 실패. 다시 조회하거나 장부와 대조하세요.");
          return;
        }
        await sheet.confirm();
        if (live()) {
          setRecovered(order);
          setPending(false);
        }
        return;
      }
      const key = crypto.randomUUID();
      await sheet.begin(request, key);
      setPending(true);
      if (!live()) return;
      let created: OrderCreated;
      try {
        created = await api.createOrder(request, key);
        if (!live() || !accepted(created)) return;
      } catch (error) {
        if (live() && error instanceof ApiError && rejected.has(error.problem?.code)) {
          await sheet.reject();
          setPending(false);
          setMessage("접수되지 않았어요. 메뉴와 주문 내용을 확인해 주세요.");
        }
        return;
      }
      await sheet.confirm();
      if (live()) done(created);
    } catch {
      setFailedAt(generation);
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  const warning = expired
    ? "초안 보관 기한이 지났어요. 장부에서 접수 여부를 확인하세요."
    : failed
      ? device?.book.corrupt()
        ? "초안을 읽지 못해 파일을 격리했어요. 장부에서 접수 여부를 대조하세요."
        : "기기에 초안을 저장하거나 확인할 수 없어요. 다른 창과 주문 장부를 확인한 뒤 다시 로그인하세요."
      : pending && !busy
        ? clockSkew
          ? "기기 시간 이상 · 접수 결과를 조회하고 장부와 대조하세요."
          : message || "접수 결과 미확인 · 결과를 조회하거나 주문 장부에서 대조하세요."
        : message;
  return {
    pending,
    busy,
    recovered,
    warning,
    expired,
    blocked: failed || expired,
    run,
    closeDraft,
  };
}
