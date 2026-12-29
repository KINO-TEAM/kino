import { isCanonicalUuid } from "../uuid";
import type { components } from "../../../../../packages/api-client/schema";
import type { ApiClientOptions } from "./client";
type Model = components["schemas"];
export type Queue = Model["DeskQueue"];
export type Booking = Model["DeskReservation"];
export type RequestBooking = Model["ReservationRequest"];
export type Evidence = Model["OrderEvidence"];
export type History = Model["DeskHistory"];
export type Trail = Model["OrderTrail"];
export type Registration = Readonly<{
  session: string;
  expiresAt: number;
  logout: AbortSignal;
  showSlips?: boolean;
  showEvidence?: boolean;
  showTrail?: boolean;
  showReminders?: boolean;
  preparationMinutes?: number;
}>;
const positive = (n: number) => Number.isSafeInteger(n) && n > 0;
function validPreparation(item: Model["ReminderBooking"]) {
  const estimate = item.preparation;
  if (!estimate || !positive(item.order_version ?? 0)) return false;
  const { base_minutes, unfinished_pies, extra_minutes } = estimate;
  return (
    positive(base_minutes) &&
    base_minutes <= 10080 &&
    Number.isSafeInteger(unfinished_pies) &&
    unfinished_pies >= 0 &&
    extra_minutes ===
      (unfinished_pies < 6 ? 0 : unfinished_pies < 9 ? 5 : unfinished_pies < 12 ? 10 : 15)
  );
}
function instant(value: string) {
  return (
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value) &&
    Number.isFinite(Date.parse(value))
  );
}
function valid(row: Model["DeskSchedule"], store: string, order: string) {
  return (
    row?.store === store &&
    row.ref === order &&
    positive(row.version) &&
    instant(row.at) &&
    typeof row.day === "string" &&
    /^\d{4}-\d\d-\d\d$/.test(row.day) &&
    typeof row.released === "boolean" &&
    (row.due === null
      ? !row.released
      : instant(row.due) && Date.parse(row.due) <= Date.parse(row.at))
  );
}
export function registeredDesk(options: ApiClientOptions, registration: Registration) {
  const { storeId: store } = options;
  const { session, expiresAt, logout } = registration;
  const reservationChanges = new EventTarget();
  const showTrail = registration.showTrail === true;
  if (
    location.protocol !== "https:" ||
    options.baseUrl !== "" ||
    !options.local ||
    !isCanonicalUuid(store) ||
    !isCanonicalUuid(session) ||
    !options.token.trim() ||
    !Number.isSafeInteger(expiresAt)
  )
    throw new Error("invalid registered POS");
  const active = () => !logout.aborted && Date.now() < expiresAt;
  async function request<T>(
    order: string | null,
    path: "reminders" | "trail" | "evidence" | "reservation" | "slips" | "reservations",
    signal: AbortSignal,
    command?: RequestBooking,
  ): Promise<T> {
    if (
      (path === "reminders" || path === "reservations"
        ? order !== null
        : !order || !isCanonicalUuid(order)) ||
      !active()
    )
      throw new Error("invalid access");
    const headers = new Headers({
      Authorization: "Bearer " + options.token,
      "X-Kino-Session": session,
    });
    if (command) {
      headers.set("Content-Type", "application/json");
      headers.set("Idempotency-Key", crypto.randomUUID());
    }
    const life = AbortSignal.any([signal, logout, AbortSignal.timeout(8000)]);
    life.throwIfAborted();
    const response = await options.fetch(
      "/v1/stores/" + store + "/desk/" + (order === null ? "" : "orders/" + order + "/") + path,
      {
        headers,
        mode: "same-origin",
        credentials: "same-origin",
        redirect: "error",
        cache: "no-store",
        signal: life,
        method: command ? "POST" : "GET",
        body: command ? JSON.stringify(command) : undefined,
      },
    );
    if (response.status !== 200) throw new Error("unavailable");
    const data = await response.json();
    life.throwIfAborted();
    if (!active() || data?.store !== store) throw new Error("invalid scope");
    return data;
  }
  async function reservation(order: string, signal: AbortSignal) {
    const item = await request<Booking>(order, "reservation", signal);
    if (
      item.order !== order ||
      typeof item.cancelled !== "boolean" ||
      (item.reservation !== null && !valid(item.reservation, store, order))
    )
      throw new Error("invalid booking");
    return item;
  }
  return {
    session,
    logout,
    expiresAt,
    active,
    showSlips: registration.showSlips === true,
    showTrail,
    async trail(order: string, signal: AbortSignal) {
      if (!showTrail) throw new Error("trail disabled");
      const data = await request<Trail>(order, "trail", signal);
      if (data.order !== order || !validTrail(data)) throw new Error("invalid order trail");
      return data;
    },
    showEvidence: registration.showEvidence === true,
    async evidence(order: string, signal: AbortSignal) {
      const data = await request<Evidence>(order, "evidence", signal);
      if (data.order !== order || !validEvidence(data)) throw new Error("invalid evidence");
      return data;
    },
    reservation,
    reservationChanges,
    showReminders: registration.showReminders === true,
    preparationMinutes: registration.preparationMinutes,
    async reminders(signal: AbortSignal) {
      if (registration.showReminders !== true) throw new Error("reminders disabled");
      const data = await request<Model["DeskReminders"]>(null, "reminders", signal);
      if (
        !instant(data.observed_at) ||
        typeof data.more !== "boolean" ||
        !Array.isArray(data.items) ||
        data.items.length > 50
      )
        throw new Error("invalid reminders");
      const seen = new Set<string>();
      for (const item of data.items) {
        const row = item.reservation;
        if (
          !positive(item.number) ||
          item.cancelled !== false ||
          !isCanonicalUuid(row.ref) ||
          !valid(row, store, row.ref) ||
          !row.due ||
          seen.has(row.ref)
        )
          throw new Error("invalid reminder");
        // An incomplete estimate must never activate the legacy fixed lead time.
        if (("preparation" in item || "order_version" in item) && !validPreparation(item)) {
          item.preparation = null;
          if (!positive(item.order_version ?? 0)) item.order_version = null;
        }
        seen.add(row.ref);
      }
      return data;
    },
    async queue(signal: AbortSignal) {
      const data = await request<Queue>(null, "reservations", signal);
      if (typeof data.more !== "boolean" || !Array.isArray(data.items) || data.items.length > 50)
        throw new Error("invalid queue");
      const seen = new Set<string>();
      for (const item of data.items) {
        const row = item.reservation;
        if (
          !positive(item.number) ||
          typeof item.cancelled !== "boolean" ||
          !isCanonicalUuid(row.ref) ||
          !valid(row, store, row.ref) ||
          !row.due ||
          row.released ||
          seen.has(row.ref)
        )
          throw new Error("invalid pending booking");
        seen.add(row.ref);
      }
      return data;
    },
    async save(order: string, signal: AbortSignal, command: RequestBooking) {
      const row = await request<Model["DeskSchedule"]>(
        order,
        "reservation",
        signal,
        command,
      ).finally(() => reservationChanges.dispatchEvent(new Event("change")));
      if (
        !valid(row, store, order) ||
        row.version !== command.version + 1 ||
        Date.parse(row.at) !== Date.parse(command.at) ||
        (command.cancel
          ? row.due !== null
          : row.due === null ||
            Date.parse(row.at) - Date.parse(row.due) !== (command.minutes ?? 30) * 60000)
      )
        throw new Error("unknown write");
      const latest = await reservation(order, signal);
      if (!latest.reservation || latest.reservation.version < row.version)
        throw new Error("unknown state");
      return latest;
    },
    async history(order: string, signal: AbortSignal) {
      const data = await request<History>(order, "slips", signal);
      if (data.order !== order || !Array.isArray(data.entries)) throw new Error("invalid history");
      const ids = new Set<string>();
      for (const row of data.entries) {
        if (
          !isCanonicalUuid(row.id) ||
          ids.has(row.id) ||
          !(row.original_id === null || isCanonicalUuid(row.original_id)) ||
          !positive(row.attempt) ||
          !positive(row.version) ||
          !["customer", "kitchen", "delivery"].includes(row.kind) ||
          !["original", "correction", "reprint"].includes(row.action) ||
          !["unknown", "failed", "printed"].includes(row.status) ||
          (row.device_status != null &&
            !["queued", "held", "unknown", "waiting", "printed", "failed"].includes(
              row.device_status,
            ))
        )
          throw new Error("invalid slip");
        ids.add(row.id);
      }
      return data;
    },
  };
}
export type Desk = ReturnType<typeof registeredDesk>;

function validEvidence(data: Evidence) {
  const states = ["queued", "sending", "confirmed", "retry", "unknown", "manual"];
  const day = (value: string) =>
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\d$/.test(value) &&
    Number.isFinite(Date.parse(value)) &&
    new Date(value).toISOString().startsWith(value);
  const { ready, reminder, history, collection, outstanding, total } = data;
  if (
    !positive(data.version) ||
    !positive(data.collection_version) ||
    !day(data.order_day) ||
    !Number.isSafeInteger(total) ||
    total < 0 ||
    !Number.isSafeInteger(outstanding) ||
    outstanding < 0 ||
    !Array.isArray(history) ||
    !positive(ready.version) ||
    !["none", ...states].includes(ready.state) ||
    !Number.isSafeInteger(ready.attempts) ||
    ready.attempts < 0 ||
    ready.attempts > 4 ||
    ["none", "queued"].includes(ready.state) !== (ready.attempts === 0)
  )
    return false;
  if (
    reminder !== null &&
    (!positive(reminder.version) ||
      !["waiting", "cancelled", "unavailable", ...states].includes(reminder.state) ||
      (reminder.received_at !== null &&
        (!instant(reminder.received_at) ||
          !states.includes(reminder.state) ||
          reminder.state === "queued")))
  )
    return false;
  let sum = 0;
  for (const row of history) {
    if (
      !positive(row.amount) ||
      row.amount > total ||
      !day(row.collected) ||
      row.collected < data.order_day ||
      !["cash", "external_card"].includes(row.method) ||
      typeof row.corrected !== "boolean" ||
      typeof row.effective !== "boolean"
    )
      return false;
    if (row.effective) sum += row.amount;
  }
  if (collection === "app_prepaid") return !history.length && outstanding === 0;
  return (
    total - sum === outstanding &&
    collection === (!sum ? "unpaid" : outstanding ? "partial" : "confirmed")
  );
}

function validTrail(data: Trail) {
  if (
    Object.keys(data).length !== 4 ||
    !positive(data.version) ||
    !Array.isArray(data.items) ||
    data.items.length !== data.version - 1
  )
    return false;
  const validAmount = (n: number) => Number.isSafeInteger(n) && n >= 0;
  return data.items.every((row, index) => {
    const prior = data.items[index - 1];
    if (
      !row ||
      Object.keys(row).length !== 9 ||
      row.version !== index + 2 ||
      !instant(row.at) ||
      !new Date(row.at.slice(0, 10)).toISOString().startsWith(row.at.slice(0, 10)) ||
      !positive(row.before_quantity) ||
      !validAmount(row.before_total) ||
      !validAmount(row.after_total) ||
      typeof row.staff_done !== "boolean" ||
      (row.waste !== null && typeof row.waste !== "boolean") ||
      (prior &&
        (Date.parse(prior.at) > Date.parse(row.at) ||
          prior.after_quantity !== row.before_quantity ||
          prior.after_total !== row.before_total ||
          (prior.staff_done && !row.staff_done)))
    )
      return false;
    switch (row.action) {
      case "cancel":
        return (
          row.version === data.version &&
          row.after_quantity === 0 &&
          row.after_total === 0 &&
          (!row.staff_done || row.waste !== null)
        );
      case "partial_cancel":
        return (
          !row.staff_done &&
          row.waste === null &&
          positive(row.after_quantity) &&
          row.after_quantity < row.before_quantity &&
          row.after_total <= row.before_total
        );
      case "edit":
        return row.waste === null && positive(row.after_quantity);
      default:
        return false;
    }
  });
}
