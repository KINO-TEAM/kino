import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "./shared/styles/tokens.css";
import "./shared/styles/app.css";
import "./pos/workspace.css";
import "./pos/desktop.css";
import "./practice-desktop.css";
import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import { SettingsProvider } from "./shared/settings";
import { ApiProvider } from "./shared/api/context";
import { createApiClient } from "./shared/api/client";
import { formatWon } from "./shared/format";
import { RequestFields } from "./pos/OrderEditor";
import { Stepper } from "./shared/ui";
import { MenuSummary } from "./pos/OrderListScreen";
import { KinoDock } from "./pos/KinoDock";
import { PhoneList, useCalls } from "./pos/phone/PhoneWindow";
const labels = {
  ledger: "주문 장부",
  queue: "오더 대기",
  order: "주문서",
  phone: "전화 대기",
  assistant: "키노 비서",
};
type Role = keyof typeof labels;
type Line = { menu: string; options: string[]; quantity: number };
type Choice = Line & { key: string; total: number };
const channels = {
  phone: "전화",
  counter: "매장",
  baemin: "배민",
  coupang_eats: "쿠팡이츠",
  yogiyo: "요기요",
  ddangyo: "땡겨요",
};
const statuses = { queued: "조리 대기", started: "조리 중", ready: "조리 완료", cancelled: "취소" };
type Row = {
  id: string;
  no: number;
  version: number;
  memo: string;
  note: string;
  rider: string;
  paid: boolean;
  total: number | null;
  items: Line[];
  kind: "takeout" | "delivery" | "dine_in";
  channel: keyof typeof channels;
  status: keyof typeof statuses;
  active: boolean;
  discount: string;
};
type Snapshot = {
  summary?: unknown;
  rows: Row[];
  store: string;
  target: string | null;
  catalog: Choice[];
};
function amount(total: number | null) {
  return total === null ? "미확인" : formatWon(won(total));
}
function source(r: Row) {
  return channels[r.channel] + " · " + { delivery: "배달", takeout: "포장", dine_in: "홀" }[r.kind];
}
function Lines({ items }: { items: Line[] }) {
  return (
    <div>
      {items.map((item, i) => (
        <MenuSummary
          key={i}
          lines={[{ name: item.menu, quantity: item.quantity, option_names: item.options }]}
        />
      ))}
    </div>
  );
}
const desk = (
  window as Window &
    typeof globalThis & {
      desk: {
        read(): Promise<Snapshot>;
        open(role: Role): Promise<void>;
        edit(id: string): Promise<void>;
        dirty(): Promise<void>;
        cancel(): Promise<void>;
        save(body: object): Promise<string>;
        subscribe(fn: (change: { id: string }) => void): () => void;
      };
    }
).desk;
const role = location.pathname.slice(1) as Role;
document.title = "연습 · " + labels[role];
const won = (amount: number) => ({ amount, currency: "KRW" as const });
const api = createApiClient({
  baseUrl: "",
  storeId: "practice",
  token: "practice",
  fetch: async (url, init) => {
    if (init?.method && init.method !== "GET") throw Error();
    if (url.startsWith("/v1/stores/practice/customers?")) return Response.json({ items: [] });
    if (url !== "/v1/stores/practice/orders?limit=100") throw Error();
    const { summary } = await desk.read();
    if (!summary) throw Error();
    return Response.json({ summary });
  },
});
function Phone() {
  const queue = useCalls();
  return (
    <PhoneList
      queue={queue}
      ring={() => "00000000000"}
      onOpen={() => {
        void desk.open("order");
      }}
    />
  );
}
function Editor({ rows, store, target, catalog }: Snapshot) {
  const [current, select] = useState(catalog[0]!);
  const [original] = useState(() => rows.find((r) => r.id === target));
  const [notes, write] = useState({
    store_request: original?.memo ?? "",
    rider_request: original?.rider ?? "",
    memo: original?.note ?? "",
  });
  const [busy, setBusy] = useState(false);
  const [error, warn] = useState(false);
  function pick(choice: Choice) {
    void desk.dirty();
    select(choice);
  }
  async function submit() {
    if (busy) return;
    setBusy(true);
    try {
      await desk.save({
        store,
        id: target,
        version: original?.version ?? 0,
        memo: notes.store_request,
        note: notes.memo,
        rider: notes.rider_request,
        ...(target ? {} : { template: current.key }),
      });
    } catch {
      warn(true);
      setBusy(false);
    }
  }
  return (
    <section className="desk-edit">
      <h2>
        {original ? "#" + original.no + " 수정 · " + source(original) : "새 주문 · 매장 포장"}
      </h2>
      {original ? (
        <>
          <Lines items={original.items} />
          <small>{original.discount} 기존 메뉴·옵션·수량과 금액은 고정됩니다.</small>
        </>
      ) : (
        <>
          <label>
            메뉴와 옵션
            <select
              value={current.key}
              onChange={(e) => pick(catalog.find((c) => c.key === e.target.value)!)}
            >
              {catalog
                .filter((c) => c.quantity === current.quantity)
                .map((c) => (
                  <option key={c.key} value={c.key}>
                    {c.menu} · {c.options.join(" · ")}
                  </option>
                ))}
            </select>
          </label>
          <Lines items={[current]} />
          <Stepper
            label={current.menu}
            value={current.quantity}
            min={1}
            max={2}
            onChange={(n) =>
              pick(
                catalog.find(
                  (c) =>
                    c.menu === current.menu &&
                    c.options.join() === current.options.join() &&
                    c.quantity === n,
                )!,
              )
            }
          />
        </>
      )}
      <b>주문 금액　{amount(original ? original.total : current.total)}</b>
      <RequestFields
        delivery={original?.kind === "delivery"}
        notes={notes}
        locked={busy}
        change={(key, value) => {
          void desk.dirty();
          write({ ...notes, [key]: value });
        }}
      />
      {error && <p role="alert">저장하지 못했습니다. 장부에서 다시 확인하세요.</p>}
      <footer>
        <button disabled={busy} onClick={() => desk.cancel()}>
          취소
        </button>
        <button disabled={busy} data-save onClick={submit}>
          저장
        </button>
      </footer>
    </section>
  );
}
function Board({ rows }: { rows: Row[] }) {
  return (
    <section>
      <h2>
        {role === "queue" ? "진행 중" : "전체 주문"} {rows.length}건
      </h2>
      {rows.map((r) => (
        <button
          className="desk-row"
          data-no={r.no}
          key={r.id}
          disabled={!r.active}
          onClick={() => desk.edit(r.id)}
        >
          <strong>
            #{r.no}
            <small>{source(r)}</small>
          </strong>
          <Lines items={r.items} />
          <b>{amount(r.total)}</b>
          <span data-status={r.status}>{statuses[r.status]}</span>
          {(r.memo || r.rider || r.note) && (
            <small>{[r.memo, r.rider, r.note].filter(Boolean).join(" · ")}</small>
          )}
        </button>
      ))}
    </section>
  );
}
function Desk() {
  const [data, set] = useState<Snapshot>();
  const [note, notify] = useState("");
  useEffect(() => {
    let seq = 0;
    async function refresh(id?: string) {
      const request = ++seq;
      try {
        const next = await desk.read();
        if (request !== seq) return;
        set(next);
        if (id && role === "ledger")
          notify("주문 " + next.rows.find((r) => r.id === id)?.no + " 저장됨");
      } catch {
        notify("조회 실패 · 창을 다시 여세요");
      }
    }
    const stop = desk.subscribe(({ id }) => void refresh(id));
    void refresh();
    return () => {
      seq++;
      stop();
    };
  }, []);
  return (
    <main className="desk" data-window={role}>
      <header>
        <h1>{labels[role]}</h1>
        <span>연습 전용 · 종료 시 초기화</span>
      </header>
      <nav>
        {(Object.keys(labels) as Role[])
          .filter((k) => k !== role)
          .map((k) => (
            <button key={k} data-role={k} onClick={() => desk.open(k)}>
              {k === "order" ? "새 주문" : labels[k]}
            </button>
          ))}
      </nav>
      <output>
        {role === "assistant" ? "매출 조회는 매장·전화 주문만 포함합니다. " : ""}
        {note}
      </output>
      {data &&
        (role === "order" ? (
          <Editor {...data} />
        ) : role === "phone" ? (
          <Phone />
        ) : role === "assistant" ? (
          <KinoDock
            ask={1}
            surface="practice"
            focus={null}
            orderOpen={false}
            navigate={(dest) => {
              if (dest === "new" || dest === "all")
                void desk.open(dest === "new" ? "order" : "ledger");
              else notify("연습 창에서는 전체 주문과 새 주문만 열 수 있습니다.");
            }}
          />
        ) : (
          <Board rows={data.rows} />
        ))}
    </main>
  );
}
createRoot(document.getElementById("root")!).render(
  <SettingsProvider>
    <ApiProvider value={api}>
      <Desk />
    </ApiProvider>
  </SettingsProvider>,
);
