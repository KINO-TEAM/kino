import type { components } from "../../../../../packages/api-client/schema";
import type { ApiClientOptions } from "./client";
type Model = components["schemas"];
export type Queue = Model["DeskQueue"];
export type Booking = Model["DeskReservation"];
export type RequestBooking = Model["ReservationRequest"];
export type Evidence = Model["OrderEvidence"];
export type History = Model["DeskHistory"];
export type Registration = Readonly<{
  session: string;
  expiresAt: number;
  logout: AbortSignal;
  showSlips?: boolean;
  showEvidence?: boolean;
}>;
const uuid = (s: string) =>
  typeof s === "string" && /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(s);
const positive = (n: number) => Number.isSafeInteger(n) && n > 0;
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
  if (
    location.protocol !== "https:" ||
    options.baseUrl !== "" ||
    !options.local ||
    !uuid(store) ||
    !uuid(session) ||
    !options.token.trim() ||
    !Number.isSafeInteger(expiresAt)
  )
    throw new Error("invalid registered POS");
  const active = () => !logout.aborted && Date.now() < expiresAt;
  async function request<T>(
    order: string | null,
    path: "evidence" | "reservation" | "slips" | "reservations",
    signal: AbortSignal,
    command?: RequestBooking,
  ): Promise<T> {
    if ((path === "reservations" ? order !== null : !order || !uuid(order)) || !active())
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
    showEvidence: registration.showEvidence === true,
    async evidence(order: string, signal: AbortSignal) {
      const data = await request<Evidence>(order, "evidence", signal);
      if (data.order !== order || !validEvidence(data)) throw new Error("invalid evidence");
      return data;
    },
    reservation,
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
          !uuid(row.ref) ||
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
      const row = await request<Model["DeskSchedule"]>(order, "reservation", signal, command);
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
          !uuid(row.id) ||
          ids.has(row.id) ||
          !(row.original_id === null || uuid(row.original_id)) ||
          !positive(row.attempt) ||
          !positive(row.version) ||
          !["customer", "kitchen", "delivery"].includes(row.kind) ||
          !["original", "correction", "reprint"].includes(row.action) ||
          !["unknown", "failed", "printed"].includes(row.status)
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
