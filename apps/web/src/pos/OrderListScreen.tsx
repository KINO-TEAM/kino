import { ActionButton, BadgeLabel, BadgeRoot } from "@seed-design/react";
import { useCallback, useEffect, useState } from "react";
import { useApi } from "../shared/api/context";
import type { Order, OrderChannel, OrderPage, OrderStatus, Uuid } from "../shared/api/types";
import {
  formatBusinessDate,
  formatDelta,
  formatElapsed,
  formatTime,
  formatWon,
} from "../shared/format";
import { CHANNEL_LABEL } from "../shared/charts";
import { errorMessage, Icon, Notice } from "../shared/ui";
import { useNow } from "../shared/useNow";

// 상태 이름은 계약에 있는 것만 쓴다. 나머지 상태는 D02 결정 후 추가.
const STATUS: Record<OrderStatus, string> = {
  accepted: "접수",
};
const CHANNEL = CHANNEL_LABEL;
/** 이 시간 안에 들어온 주문은 "새 주문"으로 강조한다(화면 표시만). */
const NEW_MS = 3 * 60_000;

function StatusBadge({ status }: { status: OrderStatus }) {
  return (
    <BadgeRoot size="medium" variant="weak" tone="informative">
      <BadgeLabel>{STATUS[status]}</BadgeLabel>
    </BadgeRoot>
  );
}

function ChannelCell({ channel }: { channel: OrderChannel }) {
  return (
    <span className="channel" data-channel={channel}>
      {CHANNEL[channel]}
    </span>
  );
}

export function OrderListScreen({ refreshKey = 0 }: { refreshKey?: number }) {
  const api = useApi();
  const now = useNow();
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

  useEffect(load, [load, refreshKey]);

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

  // "순서"는 그 영업일에 들어온 차례(콜신저 방식). 목록은 최근 주문부터 온다.
  // 주문 번호가 계약에 생기면(계약 6절) 그 값으로 바꾼다.
  const turnOf = (index: number) => (page ? page.summary.order_count - index : 0);
  const selectedIndex = page?.items.findIndex((o) => o.id === selected) ?? -1;

  return (
    <div className="orders">
      <section className="orders__list" aria-label="주문 목록">
        <header className="orders__head">
          <h2 className="orders__title">
            {page ? `${formatBusinessDate(page.business_date)} 영업일` : "주문 현황"}
          </h2>
          <div className="status-tabs" role="tablist" aria-label="주문 상태">
            <button type="button" role="tab" aria-selected="true" className="status-tab">
              전체 <span className="num">{page?.summary.order_count ?? 0}</span>
            </button>
          </div>
          <span className="orders__updated muted">
            {updatedAt && `${formatTime(updatedAt.toISOString())} 갱신`}
          </span>
          <ActionButton variant="neutralWeak" size="small" onClick={load} disabled={loading}>
            <Icon name="refresh" size={16} /> {loading ? "불러오는 중" : "새로고침"}
          </ActionButton>
        </header>

        {page && page.summary.order_count > 0 && (
          <div className="kpis" aria-label="오늘 요약">
            <span className="kpi">
              <span className="kpi__label">주문</span>
              <span className="kpi__value num">{page.summary.order_count}건</span>
            </span>
            <span className="kpi">
              <span className="kpi__label">합계</span>
              <span className="kpi__value num">{formatWon(page.summary.total)}</span>
            </span>
            <span className="kpis__channels">
              {page.summary.by_channel.map((c) => (
                <span key={c.channel} className="channel channel--chip" data-channel={c.channel}>
                  {CHANNEL[c.channel]} <span className="num">{c.order_count}</span>
                </span>
              ))}
            </span>
          </div>
        )}
        {error ? (
          <div className="pad-sm">
            <Notice tone="error">
              주문을 불러오지 못했어요. {errorMessage(error)}
              {updatedAt && ` 마지막 갱신 ${formatTime(updatedAt.toISOString())}`}
            </Notice>
          </div>
        ) : null}
        {!page && !error && <p className="muted pad">주문을 불러오고 있어요…</p>}
        {page && page.items.length === 0 && (
          <p className="muted pad">
            아직 들어온 주문이 없어요. "주문 받기"에서 주문을 넣어 보세요.
          </p>
        )}
        {page && page.items.length > 0 && (
          <div className="table-wrap">
            <table className="otable">
              <thead>
                <tr>
                  <th className="otable__turn">순서</th>
                  <th>시각</th>
                  <th>경과</th>
                  <th>채널</th>
                  <th className="otable__menu">메뉴</th>
                  <th className="num">수량</th>
                  <th className="num">금액</th>
                  <th>상태</th>
                </tr>
                <tr className="otable__sum">
                  <td colSpan={5}>
                    합계 <span className="num">{page.summary.order_count}</span>건
                    {page.next_cursor && (
                      <span className="muted"> · {page.items.length}건 표시 중</span>
                    )}
                  </td>
                  <td />
                  <td className="num">{formatWon(page.summary.total)}</td>
                  <td />
                </tr>
              </thead>
              <tbody>
                {page.items.map((o, index) => (
                  <tr
                    key={o.id}
                    className="otable__row"
                    data-new={
                      now.getTime() - new Date(o.ordered_at).getTime() < NEW_MS || undefined
                    }
                    aria-selected={o.id === selected}
                    tabIndex={0}
                    onClick={() => setSelected(o.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        setSelected(o.id);
                      }
                    }}
                  >
                    <td className="otable__turn num">{turnOf(index)}</td>
                    <td className="num">{formatTime(o.ordered_at)}</td>
                    <td className="otable__elapsed">{formatElapsed(o.ordered_at, now)}</td>
                    <td className="otable__channel" data-channel={o.channel}>
                      {CHANNEL[o.channel]}
                    </td>
                    <td className="otable__menu">
                      {o.item_lines.map((l, i) => (
                        <div key={i} className="mline">
                          <span className="mline__name">
                            {l.name}
                            {l.quantity > 1 && <span className="num"> ×{l.quantity}</span>}
                          </span>
                          {l.option_names.length > 0 && (
                            <span className="mline__opts">ㄴ {l.option_names.join(", ")}</span>
                          )}
                        </div>
                      ))}
                    </td>
                    <td className="num">{o.item_count}</td>
                    <td className="num otable__amount">{formatWon(o.total)}</td>
                    <td>
                      <StatusBadge status={o.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {page.next_cursor && (
              <div className="pad-sm">
                <ActionButton
                  variant="neutralWeak"
                  size="medium"
                  className="orders__more"
                  onClick={loadMore}
                  disabled={loadingMore}
                >
                  {loadingMore ? "불러오는 중…" : "이전 주문 더 보기"}
                </ActionButton>
              </div>
            )}
          </div>
        )}
      </section>

      <section className="orders__detail" aria-label="주문 상세">
        {!selected ? (
          <p className="muted pad">주문을 고르면 내용이 여기에 보여요.</p>
        ) : detailError ? (
          <div className="pad-sm">
            <Notice tone="error">{errorMessage(detailError)}</Notice>
          </div>
        ) : !detail ? (
          <p className="muted pad">주문 내용을 불러오고 있어요…</p>
        ) : (
          <article className="receipt">
            <header className="receipt__head">
              <span className="receipt__turn num">
                {selectedIndex >= 0 ? `#${turnOf(selectedIndex)}` : ""}
              </span>
              <span className="receipt__meta">
                <ChannelCell channel={detail.channel} />
                <StatusBadge status={detail.status} />
              </span>
              <span className="receipt__when muted">
                {formatBusinessDate(detail.business_date)} 영업일 · {formatTime(detail.ordered_at)}{" "}
                · {formatElapsed(detail.ordered_at, now)}
              </span>
            </header>
            <table className="rtable">
              <tbody>
                {detail.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <div className="rtable__name">{item.name}</div>
                      {item.selected_options.map((o) => (
                        <div
                          key={`${o.option_group_id}-${o.option_id}-${o.name}`}
                          className="rtable__opt"
                        >
                          ㄴ {o.name}
                          {o.quantity > 1 && ` ×${o.quantity}`}{" "}
                          <span className="num">{formatDelta(o.price_delta)}</span>
                        </div>
                      ))}
                      {item.quantity > 1 && (
                        <div className="rtable__opt">개당 {formatWon(item.unit_price)}</div>
                      )}
                    </td>
                    <td className="num rtable__qty">{item.quantity}</td>
                    <td className="num rtable__amount">{formatWon(item.line_total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {detail.memo && (
              <p className="receipt__memo">
                <strong>요청사항</strong> {detail.memo}
              </p>
            )}
            <footer className="receipt__total">
              <span>합계</span>
              <span className="num">{formatWon(detail.total)}</span>
            </footer>
          </article>
        )}
      </section>
    </div>
  );
}
