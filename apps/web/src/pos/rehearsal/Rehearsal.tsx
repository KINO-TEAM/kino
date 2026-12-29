import { formatWonAmount } from "../../shared/format";
import { PeakPanel, startPeak } from "./PeakPanel";
import { OvenPanel } from "./OvenPanel";
import { Channels, Slip } from "./PlatformPanel";
import { KitchenPanel, Stock, useClock } from "./KitchenPanel";
import { alertFor } from "./kitchen";
import { useEffect, useRef, useState, type Dispatch } from "react";
import { ActionButton } from "@seed-design/react";
import { useApi } from "../../shared/api/context";
import type { OrderSummary } from "../../shared/api/types";
import { readDemoPages } from "../readDemoPages";
import {
  canAdd,
  canRemove,
  subtotal,
  valid as validAmount,
  amount,
  initial,
  reduce,
  copyOrder,
  type Shift,
  type Ticket,
  type Action,
} from "./shift";
import "./rehearsal.css";

function Sale({ shift, send }: { shift: Shift; send: Dispatch<Action> }) {
  const [sku, select] = useState("combo");
  const [quantity, count] = useState(1);
  const product = shift.menu.find((m) => m.sku === sku)!;
  const [price, setPrice] = useState(String(product.price));
  const valid = validAmount(Number(price));
  return (
    <div className="rh-card">
      <h3>메뉴와 가격</h3>
      <label>
        메뉴
        <select
          value={sku}
          onChange={(e) => {
            select(e.target.value);
            setPrice(String(shift.menu.find((m) => m.sku === e.target.value)!.price));
          }}
        >
          {shift.menu.map((m, i) => (
            <option key={m.sku} value={m.sku}>
              {i < 3 ? "예시 · " : ""}
              {m.name}
              {m.soldOut ? " (품절)" : ""}
            </option>
          ))}
        </select>
      </label>
      <div className="rh-row">
        <span>현재 단가</span>
        <strong>{formatWonAmount(product.price)}</strong>
      </div>
      <div className="rh-row">
        <span>시연 역할</span>
        <ActionButton
          variant="neutralWeak"
          aria-pressed={shift.manager}
          onClick={() => send({ type: "role", manager: !shift.manager })}
        >
          {shift.manager ? "관리자 · 직원으로 전환" : "직원 · 관리자로 전환"}
        </ActionButton>
      </div>
      {shift.manager && (
        <>
          <label>
            변경 단가 (원)
            <input
              type="number"
              min="1"
              max="2147483647"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
            />
          </label>
          <div className="rh-row">
            <ActionButton
              variant="neutralWeak"
              disabled={!valid || product.price === Number(price)}
              onClick={() =>
                send({ type: "menu", sku, price: Number(price), soldOut: product.soldOut })
              }
            >
              가격 적용
            </ActionButton>
            <ActionButton
              variant="neutralWeak"
              onClick={() =>
                send({ type: "menu", sku, price: product.price, soldOut: !product.soldOut })
              }
            >
              {product.soldOut ? "판매 재개" : "품절 처리"}
            </ActionButton>
          </div>
        </>
      )}
      {product.simple ? (
        <>
          <div className="rh-row">
            <span>수량</span>
            <ActionButton
              variant="neutralWeak"
              aria-label="수량 줄이기"
              disabled={quantity <= 1}
              onClick={() => count(quantity - 1)}
            >
              −
            </ActionButton>
            {quantity}개
            <ActionButton
              variant="neutralWeak"
              aria-label="수량 늘리기"
              disabled={quantity >= 99}
              onClick={() => count(quantity + 1)}
            >
              +
            </ActionButton>
          </div>
          <ActionButton
            variant="brandSolid"
            disabled={product.soldOut || !validAmount(subtotal({ price: product.price, quantity }))}
            onClick={() => send({ type: "sell", id: crypto.randomUUID(), sku, quantity })}
          >
            {formatWonAmount(subtotal({ price: product.price, quantity }))} 시연 접수
          </ActionButton>
        </>
      ) : (
        <p>옵션 메뉴는 포장 주문을 복사해 확인하세요.</p>
      )}
    </div>
  );
}

function Details({ order, shift, send }: { order: Ticket; shift: Shift; send: Dispatch<Action> }) {
  const { id, version } = order;
  return (
    <article className="rh-card" aria-label="시연 주문 상세">
      <div className="rh-row">
        <h3>{order.label}</h3>
        <span>버전 {version}</span>
      </div>
      {order.lines.map((l, i) => {
        const product = shift.menu.find((m) => m.sku === l.sku);
        return (
          <div className="rh-line" key={i}>
            <div className="rh-row">
              <strong>
                {l.name} × {l.quantity}
              </strong>
              <b>{formatWonAmount(subtotal(l))}</b>
            </div>
            <small>{l.options.join(" · ")}</small>
            <p>
              단가 {formatWonAmount(l.price)}
              {l.cancelled > 0 && " · 취소 " + l.cancelled + "개"}
            </p>
            {!order.payment && order.stage === "대기" && (
              <div className="rh-row">
                <ActionButton
                  variant="neutralWeak"
                  disabled={!canRemove(order, l)}
                  onClick={() => send({ type: "adjust", id, version, line: i, delta: -1 })}
                >
                  1개 부분 취소
                </ActionButton>
                {product?.simple && !l.options.length && (
                  <ActionButton
                    variant="neutralWeak"
                    disabled={!canAdd(order, product)}
                    onClick={() => send({ type: "adjust", id, version, line: i, delta: 1 })}
                  >
                    +1개 · {formatWonAmount(product.price)}
                  </ActionButton>
                )}
              </div>
            )}
          </div>
        );
      })}
      <div className="rh-row">
        <strong>합계</strong>
        <strong className="rh-total">{formatWonAmount(amount(order))}</strong>
      </div>
      {order.payment ? (
        <p role="status">
          {order.payment === "선결제" ? "앱 선결제 · 수금 제외" : order.payment + " 수금 기록 완료"}
        </p>
      ) : (
        <>
          <p>외부 결제 확인 후 수동으로 기록하세요. 시연 중 실제 결제는 발생하지 않아요.</p>
          <div className="rh-row">
            {(["현금", "카드"] as const).map((method) => (
              <ActionButton
                key={method}
                variant="neutralWeak"
                onClick={() => send({ type: "collect", id, version, method })}
              >
                {method} 수금 확인
              </ActionButton>
            ))}
          </div>
        </>
      )}
    </article>
  );
}

export function Rehearsal({ close }: { close: () => void }) {
  const api = useApi();
  const dialog = useRef<HTMLDialogElement>(null);
  const now = useClock();
  const [peak, setPeak] = useState(startPeak);
  const [tab, setTab] = useState<
    "주문·수금" | "주방·예약" | "배달앱·마감" | "오븐 연습" | "혼잡 연습"
  >("주문·수금");
  const kitchen = tab === "주방·예약",
    platform = tab === "배달앱·마감";
  const [shift, update] = useState<Shift>(() => initial([], api.storeId));
  const [selected, select] = useState<string>();
  const [rows, setRows] = useState<OrderSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, reload] = useState(0);
  const [pending, setPending] = useState(false);
  const order = shift.orders.find((o) => o.id === selected);
  function send(action: Action) {
    setError("");
    update((state) => reduce(state, action));
    if (action.type === "sell") select(action.id);
    if (action.type === "copy") select(action.order.id);
  }
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    let active = true;
    Promise.all([
      api.listMenuItems(),
      readDemoPages(
        api,
        { fulfillment_type: "takeout", status: "accepted", limit: 50 },
        1,
        () => active,
      ),
    ])
      .then(([catalog, { page }]) => {
        if (!active) return;
        update(initial(catalog, api.storeId));
        setRows(
          page.items.filter(
            (row) =>
              row.business_date === page.business_date &&
              row.channel === "pos" &&
              row.fulfillment_type === "takeout" &&
              row.payment_status === "unpaid" &&
              /^[0-9a-f-]{36}$/i.test(row.id),
          ),
        );
        setLoading(false);
      })
      .catch(() => {
        if (active) setError("메뉴와 장부를 불러오지 못했어요.");
      });
    return () => {
      active = false;
    };
  }, [api, retry]);
  async function copy(row: OrderSummary) {
    setPending(true);
    setError("");
    try {
      const snapshot = copyOrder(await api.getOrder(row.id), row);
      if (!snapshot) setError("현재 영업일의 할인 없는 미수 포장 주문만 복사할 수 있어요.");
      else send({ type: "copy", order: snapshot });
    } catch {
      setError("주문 상세를 가져오지 못했어요. 다시 시도하세요.");
    } finally {
      setPending(false);
    }
  }
  return (
    <dialog ref={dialog} aria-label="매장 업무 시연" onCancel={close} className="rh">
      <header>
        <h2>매장 업무 시연</h2>
        <span>시연 가정 · 조리 시작 또는 수금 후 수량 잠금 · 종료 시 초기화</span>
        <ActionButton variant="neutralWeak" onClick={close}>
          시연 종료
        </ActionButton>
      </header>
      <nav aria-label="시연 업무">
        {(["주문·수금", "주방·예약", "배달앱·마감", "오븐 연습", "혼잡 연습"] as const).map(
          (label) => (
            <ActionButton
              key={label}
              variant={tab === label ? "brandSolid" : "neutralWeak"}
              aria-pressed={tab === label}
              onClick={() => setTab(label)}
            >
              {label}
            </ActionButton>
          ),
        )}
        <span role="status">
          {shift.orders.filter((o) => alertFor(o, now)).length > 0 &&
            "예약 알림 " + shift.orders.filter((o) => alertFor(o, now)).length + "건"}
        </span>
      </nav>
      {error && (
        <div role="alert">
          {error}{" "}
          {loading && (
            <ActionButton
              variant="neutralWeak"
              onClick={() => {
                setError("");
                reload((n) => n + 1);
              }}
            >
              다시 시도
            </ActionButton>
          )}
        </div>
      )}
      {tab === "혼잡 연습" ? (
        <PeakPanel practice={peak} update={setPeak} />
      ) : tab === "오븐 연습" ? (
        <OvenPanel />
      ) : loading ? (
        !error && <p role="status">메뉴와 장부를 읽고 있어요.</p>
      ) : (
        <div className="rh-layout">
          {platform ? (
            <Channels storeId={shift.storeId} orders={shift.orders} send={send} />
          ) : kitchen ? (
            <Stock orders={shift.orders} />
          ) : (
            <Sale shift={shift} send={send} />
          )}
          <section className="rh-card">
            <h3>시연 주문 · {shift.orders.length}건</h3>
            {shift.orders.map((o) => (
              <button
                key={o.id}
                type="button"
                className="rh-ticket"
                aria-pressed={selected === o.id}
                onClick={() => select(o.id)}
              >
                <strong>
                  {o.label} · {o.stage} ·{" "}
                  {o.payment === "선결제" ? "선결제" : o.payment ? "수금" : "미수"}
                </strong>
                {alertFor(o, now) && <b>{alertFor(o, now)}</b>}
                <span>
                  {o.lines[0]?.name} · {formatWonAmount(amount(o))}
                </span>
              </button>
            ))}
            {!shift.orders.length && (
              <p>주문·수금에서 접수하거나 배달앱·마감에서 모의 주문을 받아 보세요.</p>
            )}
            <h3>장부에서 복사</h3>
            <small>오늘 포장 최근 50건 중 직접 접수한 미수 주문</small>
            {rows.length === 0 && <p>가져올 주문이 없어요.</p>}
            {rows.map((row) => (
              <ActionButton
                key={row.id}
                variant="neutralWeak"
                disabled={pending || shift.orders.some((o) => o.id === row.id)}
                onClick={() => void copy(row)}
              >
                포장 {row.order_no}번 복사 · {formatWonAmount(row.total.amount)}
              </ActionButton>
            ))}
          </section>
          {order ? (
            platform ? (
              <Slip order={order} send={send} />
            ) : kitchen ? (
              <KitchenPanel
                key={order.id + "-" + order.version}
                order={order}
                send={send}
                now={now}
              />
            ) : (
              <Details shift={shift} order={order} send={send} />
            )
          ) : (
            <article className="rh-card">
              <h3>주문 상세</h3>
              <p>가운데 목록에서 시연 주문을 선택하세요.</p>
            </article>
          )}
        </div>
      )}
    </dialog>
  );
}
