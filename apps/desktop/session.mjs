import choices from "./dist/catalog.json" with { type: "json" };
import { randomUUID } from "node:crypto";
export const origin = "kino://practice/";
export const roles = ["ledger", "queue", "order", "phone", "assistant"];
export const allowed = (url) =>
  ["buddies/pizza-body.png", "buddies/kino-pizza.png"].some((name) => url === origin + name) ||
  roles.some((role) => url === origin + role) ||
  /^kino:\/\/practice\/assets\/[\w.-]+\.(js|css|woff2|svg|png)$/.test(url);
export function check(ok) {
  if (!ok) throw Error("연습 세션 요청 거부");
}
export function exact(value, keys) {
  check(
    value &&
      typeof value === "object" &&
      !Array.isArray(value) &&
      Object.keys(value).length === keys.length &&
      keys.every((k) => Object.hasOwn(value, k)),
  );
}
export function authorize(win, event, op) {
  const frame = event.senderFrame;
  check(
    win &&
      frame &&
      event.sender === win.webContents &&
      frame === event.sender.mainFrame &&
      frame.url === origin + win.role,
  );
  check(
    ["read", "open"].includes(op) ||
      (["ledger", "queue"].includes(win.role) && op === "edit") ||
      (win.role === "order" && ["save", "cancel", "dirty"].includes(op)),
  );
}
export function practice(shift, publish) {
  check(shift.synthetic === true);
  const seeds = Object.values({ ...shift.pos, ...shift.external }).map((o) => {
    const packet = o.packet;
    if (packet) check(packet.store_id === shift.store_id);
    const status = o.kitchen.at(-1);
    const active = status === "queued" || status === "started";
    const source = packet
      ? packet.items
      : [choices.find((c) => c.source === o.id && c.quantity === o.request.items[0].quantity)];
    const items = source.map((item) =>
      packet
        ? { menu: item.name, quantity: item.quantity, options: item.options.map((v) => v.name) }
        : { menu: item.menu, quantity: item.quantity, options: item.options },
    );
    return {
      id: o.id,
      no: o.order_no,
      version: 0,
      status,
      active,
      channel: packet?.channel ?? o.source,
      memo: o.request?.store_request ?? "",
      note: o.request?.memo ?? "",
      rider: o.request?.rider_request ?? "",
      paid: o.request?.payment_status === "paid",
      total: o.total_krw ?? packet?.total ?? null,
      kind: o.request?.fulfillment_type ?? o.fulfillment_type,
      items,
      discount: o.request?.adjustments?.[0]?.name ?? "",
    };
  });
  const rows = structuredClone(seeds);
  const owners = new Map();
  function find(store, id) {
    check(store === shift.store_id);
    const row = rows.find((r) => r.id === id);
    check(row);
    return row;
  }
  return {
    view(role, target = null) {
      check(roles.includes(role));
      const view = { target, rows: [], catalog: [] };
      if (role === "ledger") view.rows = rows;
      if (role === "queue") view.rows = rows.filter((r) => r.active);
      if (role === "order") {
        view.store = shift.store_id;
        if (target === null) view.catalog = choices;
        else view.rows = [find(shift.store_id, target)];
      }
      if (role === "assistant") {
        const local = rows.filter(
          (r) => r.status !== "cancelled" && ["phone", "counter"].includes(r.channel),
        );
        const sum = (list) => ({
          order_count: list.length,
          total: { currency: "KRW", amount: list.reduce((sum, r) => sum + r.total, 0) },
        });
        view.summary = local.some((r) => r.total === null)
          ? null
          : { ...sum(local), unpaid: sum(local.filter((r) => !r.paid)) };
      }
      return structuredClone(view);
    },
    catalog() {
      return structuredClone(choices);
    },
    read(store) {
      check(store === shift.store_id);
      return structuredClone(rows);
    },
    acquire(store, id, owner) {
      check(store === shift.store_id);
      if (id !== null) check(find(store, id).active);
      if (!owners.has(id)) owners.set(id, owner);
      return owners.get(id);
    },
    release(owner) {
      for (const [id, current] of owners) if (owner === current) owners.delete(id);
    },
    save(owner, body) {
      const { store, id, version, memo, template, note, rider } = body;
      const fields = ["store", "id", "version", "memo", "note", "rider"];
      exact(body, id === null ? [...fields, "template"] : fields);
      check(store === shift.store_id && owners.has(id) && owners.get(id) === owner);
      check(
        typeof memo === "string" &&
          memo.length <= 500 &&
          typeof note === "string" &&
          note.length <= 200 &&
          typeof rider === "string" &&
          rider.length <= 500,
      );
      let row;
      if (id === null) {
        const choice = choices.find((c) => c.key === template);
        check(choice && version === 0 && rider === "");
        const { menu, quantity, options, total } = choice;
        row = {
          id: randomUUID(),
          no: Math.max(...rows.map((r) => r.no)) + 1,
          status: "queued",
          active: true,
          version: 0,
          channel: "counter",
          kind: "takeout",
          paid: false,
          total,
          items: [{ menu, quantity, options }],
          discount: "",
        };
        rows.push(row);
      } else {
        row = find(store, id);
        check(row.active && row.version === version && (row.kind === "delivery" || rider === ""));
      }
      Object.assign(row, { memo, note, rider });
      row.version++;
      owners.delete(id);
      publish({ id: row.id, version: row.version });
      return row.id;
    },
  };
}
export function fit(box, areas) {
  const clamp = (v, min, max) => Math.min(max, Math.max(min, v));
  function overlap(a) {
    return (
      Math.max(0, Math.min(a.x + a.width, box.x + box.width) - Math.max(a.x, box.x)) *
      Math.max(0, Math.min(a.y + a.height, box.y + box.height) - Math.max(a.y, box.y))
    );
  }
  const a = areas.reduce((best, r) => (overlap(r) > overlap(best) ? r : best));
  const width = clamp(box.width, 400, a.width),
    height = clamp(box.height, 340, a.height);
  return {
    width,
    height,
    x: clamp(box.x, a.x, a.x + a.width - width),
    y: clamp(box.y, a.y, a.y + a.height - height),
  };
}
