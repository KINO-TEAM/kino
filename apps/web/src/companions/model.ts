import shift from "../../../../fixtures/mvp/shift.json";

type Status = "queued" | "started" | "ready" | "cancelled";
export const reasons = ["품절", "중복 접수"] as const;
type Reason = (typeof reasons)[number];
export type Order = { reason?: Reason; id: string; status: Status; at: number };
export type Booking = { id: string; at: number; cancelled: boolean; read: boolean };
export type State = { epoch: string; rev: number; orders: Order[]; bookings: Booking[] };
export type Action = {
  type: "start" | "finish" | "cancel" | "reopen" | "read" | "cancelBooking" | "reschedule";
  id: string;
  at?: number;
  reason?: Reason;
};

const tickets = Object.entries({ ...shift.pos, ...shift.external });
const bookingIds = ["phone", "courier"];

export function seed(now: number, epoch: string): State {
  if (!shift.synthetic) throw new Error("합성 주문만 사용할 수 있습니다.");
  return {
    epoch,
    rev: 0,
    orders: tickets.map(([id, ticket]) => ({
      id,
      status: ticket.kitchen.at(-1) as Status,
      at: now - (Date.parse(shift.as_of) - Date.parse(ticket.accepted_at)),
    })),
    // 예약은 장부와 독립된 연습 일정이다. 첫 알림과 다음 알림을 한 분 안에 확인한다.
    bookings: bookingIds.map((id, index) => ({
      id,
      at: now + index * 60000,
      cancelled: false,
      read: false,
    })),
  };
}

const transitions: Record<Status, Partial<Record<Action["type"], Status>>> = {
  queued: { start: "started", cancel: "cancelled" },
  started: { finish: "ready" },
  ready: {},
  cancelled: {},
};

function timestamp(value: unknown): value is number {
  return (
    typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0 &&
    value <= 8640000000000000
  );
}

export function apply(state: State, action: Action, now: number): State {
  const { id, type, at } = action;
  const rev = state.rev + 1;
  if (!Number.isSafeInteger(rev)) throw new Error("연습 데이터를 초기화하세요.");
  if (type === "read" || type === "cancelBooking" || type === "reschedule") {
    const row = state.bookings.find((item) => item.id === id);
    if (!row || row.cancelled) throw new Error("처리 가능한 예약이 없습니다.");
    const next = { ...row };
    if (type === "read") {
      if (row.at > now || row.read) throw new Error("새 알림이 없습니다.");
      next.read = true;
    } else if (type === "cancelBooking") {
      next.cancelled = true;
    } else {
      if (!timestamp(at) || at <= now || at === row.at)
        throw new Error("다른 미래 시각을 선택하세요.");
      next.at = at;
      next.read = false;
    }
    return { ...state, rev, bookings: state.bookings.map((item) => (item === row ? next : item)) };
  }
  if (type === "cancel" && (!action.reason || !reasons.includes(action.reason)))
    throw new Error("취소 사유를 선택하세요.");
  const order = state.orders.find((item) => item.id === id);
  const status = order && transitions[order.status][type];
  if (!status || typeof status !== "string")
    throw new Error("현재 조리 상태에서는 처리할 수 없습니다.");
  return {
    ...state,
    rev,
    orders: state.orders.map((item) =>
      item === order
        ? { ...item, status, ...(type === "cancel" ? { reason: action.reason } : {}) }
        : item,
    ),
  };
}

function exact(value: unknown, keys: string[]): boolean {
  return (
    typeof value === "object" &&
    value !== null &&
    Object.keys(value).length === keys.length &&
    keys.every((key) => Object.hasOwn(value, key))
  );
}

// 이미 완료·취소된 합성 이력을 대기로 되돌린 저장본도 거부한다.
const reachable: Record<Status, Status[]> = {
  queued: ["queued", "started", "ready", "cancelled"],
  started: ["started", "ready"],
  ready: ["ready"],
  cancelled: ["cancelled"],
};

// A reconnect may skip revisions but cannot undo a transition or rewrite history.
export function follows(previous: State, next: State) {
  if (next.epoch !== previous.epoch || next.rev < previous.rev) return false;
  const same = next.rev === previous.rev;
  return (
    previous.orders.every((old, i) => {
      const row = next.orders[i];
      return (
        row?.id === old.id &&
        old.at === row.at &&
        (same ? old.status === row.status : reachable[old.status].includes(row.status)) &&
        (old.status !== "cancelled" || old.reason === row.reason)
      );
    }) &&
    previous.bookings.every((old, i) => {
      const row = next.bookings[i];
      return (
        row?.id === old.id &&
        (!old.cancelled || row.cancelled) &&
        (!same || (row.at === old.at && row.cancelled === old.cancelled && row.read === old.read))
      );
    })
  );
}

export function decode(raw: string): State {
  const invalid = new Error("연습 데이터를 읽을 수 없습니다. 다시 동기화하거나 초기화하세요.");
  let data: State;
  try {
    data = JSON.parse(raw);
  } catch {
    throw invalid;
  }
  if (
    !exact(data, ["epoch", "rev", "orders", "bookings"]) ||
    typeof data.epoch !== "string" ||
    !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(data.epoch) ||
    !Number.isSafeInteger(data.rev) ||
    data.rev < 0 ||
    !Array.isArray(data.orders) ||
    data.orders.length !== tickets.length ||
    !Array.isArray(data.bookings) ||
    data.bookings.length !== bookingIds.length
  )
    throw invalid;
  const initial = seed(0, data.epoch);
  for (const [i, row] of data.orders.entries()) {
    const original = initial.orders[i]!;
    const needsReason = row?.status === "cancelled" && original.status !== "cancelled";
    if (
      !exact(row, needsReason ? ["id", "at", "status", "reason"] : ["id", "at", "status"]) ||
      (needsReason && (!row.reason || !reasons.includes(row.reason))) ||
      row.id !== original.id ||
      !timestamp(row.at) ||
      !reachable[original.status].includes(row.status)
    )
      throw invalid;
  }
  for (const [i, row] of data.bookings.entries()) {
    if (
      !exact(row, ["id", "at", "cancelled", "read"]) ||
      row.id !== bookingIds[i] ||
      !timestamp(row.at) ||
      typeof row.cancelled !== "boolean" ||
      typeof row.read !== "boolean"
    )
      throw invalid;
  }
  return data;
}
