import { useCallback, useEffect, useState } from "react";
import { useApi } from "../shared/api/context";
import type { Order, OrderPage, OrderStatus, Uuid } from "../shared/api/types";
import { formatBusinessDate, formatDelta, formatTime, formatWon } from "../shared/format";
import { errorMessage, Icon, Notice } from "../shared/ui";

// 상태 이름은 계약에 있는 것만 쓴다. 나머지 상태는 D02 결정 후 추가.
const STATUS: Record<OrderStatus, { label: string; tone: "new" }> = {
  accepted: { label: "접수됨", tone: "new" },
};
const CHANNEL: Record<string, string> = {
  pos: "POS",
  baemin: "배달의민족",
  coupang_eats: "쿠팡이츠",
  yogiyo: "요기요",
  ddangyo: "땡겨요",
};

function StatusBadge({ status }: { status: OrderStatus }) {
  const s = STATUS[status];
  return (
    <span className={`badge badge--${s.tone}`}>
      <Icon name="receipt" size={16} /> {s.label}
    </span>
  );
}

export function OrderListScreen() {
  const api = useApi();
  const [page, setPage] = useState<OrderPage | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  const [selected, setSelected] = useState<Uuid | null>(null);
  const [detail, setDetail] = useState<Order | null>(null);
  const [detailError, setDetailError] = useState<unknown>(null);

  const load = useCallback(() => {
    setLoading(true);
    api.listOrders().then(
      (result) => {
        setPage(result);
        setError(null);
        setUpdatedAt(new Date());
        setLoading(false);
        setSelected((prev) => prev ?? result.items[0]?.id ?? null);
      },
      (e: unknown) => {
        setError(e);
        setLoading(false);
      },
    );
  }, [api]);

  useEffect(load, [load]);

  // 한 영업일 주문이 한 페이지(100건)를 넘으면 다음 커서로 이어 받는다.
  function loadMore() {
    if (!page?.next_cursor) return;
    setLoadingMore(true);
    api.listOrders({ business_date: page.business_date, cursor: page.next_cursor }).then(
      (next) => {
        setPage((prev) => (prev ? { ...next, items: [...prev.items, ...next.items] } : next));
        setError(null);
        setLoadingMore(false);
      },
      (e: unknown) => {
        setError(e);
        setLoadingMore(false);
      },
    );
  }

  useEffect(() => {
    if (!selected) return;
    let current = true;
    setDetail(null);
    setDetailError(null);
    api.getOrder(selected).then(
      (order) => current && setDetail(order),
      (e: unknown) => current && setDetailError(e),
    );
    return () => {
      current = false;
    };
  }, [api, selected]);

  return (
    <div className="orders">
      <section className="orders__list" aria-label="주문 목록">
        <header className="orders__header">
          <h2 className="orders__title">
            {page ? `${formatBusinessDate(page.business_date)} 영업일 주문` : "주문 목록"}
            {page && (
              <span className="orders__count">
                {page.next_cursor ? `${page.items.length}건 표시 중` : `${page.items.length}건`}
              </span>
            )}
          </h2>
          <button type="button" className="btn" onClick={load} disabled={loading}>
            <Icon name="refresh" /> {loading ? "불러오는 중" : "새로고침"}
          </button>
        </header>
        {error ? (
          <Notice tone="error">
            주문을 불러오지 못했어요. {errorMessage(error)}
            {updatedAt && ` 마지막 갱신 ${formatTime(updatedAt.toISOString())}`}
          </Notice>
        ) : null}
        {!page && !error && <p className="muted pad">주문을 불러오고 있어요…</p>}
        {page && page.items.length === 0 && (
          <p className="muted pad">
            아직 들어온 주문이 없어요. "주문 받기"에서 첫 주문을 넣어 보세요.
          </p>
        )}
        {page && page.items.length > 0 && (
          <ul className="order-rows">
            {page.items.map((o) => (
              <li key={o.id}>
                <button
                  type="button"
                  className={`order-row ${o.id === selected ? "order-row--on" : ""}`}
                  aria-pressed={o.id === selected}
                  onClick={() => setSelected(o.id)}
                >
                  <span className="order-row__time">{formatTime(o.ordered_at)}</span>
                  <span className="order-row__meta">
                    <StatusBadge status={o.status} />
                    <span className="muted">
                      {CHANNEL[o.channel]} · {o.item_count}개
                    </span>
                  </span>
                  <span className="order-row__total">{formatWon(o.total)}</span>
                </button>
              </li>
            ))}
            {page.next_cursor && (
              <li>
                <button
                  type="button"
                  className="btn order-rows__more"
                  onClick={loadMore}
                  disabled={loadingMore}
                >
                  {loadingMore ? "불러오는 중…" : "이전 주문 더 보기"}
                </button>
              </li>
            )}
          </ul>
        )}
      </section>

      <section className="orders__detail" aria-label="주문 상세">
        {!selected ? (
          <p className="muted pad">주문을 고르면 내용이 여기에 보여요.</p>
        ) : detailError ? (
          <Notice tone="error">{errorMessage(detailError)}</Notice>
        ) : !detail ? (
          <p className="muted pad">주문 내용을 불러오고 있어요…</p>
        ) : (
          <article className="receipt">
            <header className="receipt__head">
              <div>
                <p className="muted">
                  {formatBusinessDate(detail.business_date)} · {formatTime(detail.ordered_at)} ·{" "}
                  {CHANNEL[detail.channel]}
                </p>
                <h2 className="receipt__total">{formatWon(detail.total)}</h2>
              </div>
              <StatusBadge status={detail.status} />
            </header>
            <ul className="receipt__items">
              {detail.items.map((item) => (
                <li key={item.id} className="receipt__item">
                  <div className="receipt__row">
                    <span className="receipt__name">
                      {item.name} <span className="muted">×{item.quantity}</span>
                    </span>
                    <span className="receipt__amount">{formatWon(item.line_total)}</span>
                  </div>
                  {item.selected_options.length > 0 && (
                    <ul className="receipt__opts">
                      {item.selected_options.map((o) => (
                        <li key={`${o.option_group_id}-${o.option_id}-${o.name}`}>
                          {o.name}
                          {o.quantity > 1 && ` ×${o.quantity}`}{" "}
                          <span className="muted">{formatDelta(o.price_delta)}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                  {item.quantity > 1 && (
                    <p className="muted receipt__unit">개당 {formatWon(item.unit_price)}</p>
                  )}
                </li>
              ))}
            </ul>
            {detail.memo && (
              <p className="receipt__memo">
                <strong>요청사항</strong> {detail.memo}
              </p>
            )}
          </article>
        )}
      </section>
    </div>
  );
}
