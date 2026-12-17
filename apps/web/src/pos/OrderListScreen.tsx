import { ActionButton, BadgeLabel, BadgeRoot } from "@seed-design/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type {
  Order,
  OrderChannel,
  OrderListQuery,
  OrderPage,
  OrderStatus,
  OrderSummary,
  PaymentMethod,
  Uuid,
} from "../shared/api/types";
import {
  formatBusinessDate,
  formatDelta,
  formatElapsed,
  formatPhone,
  formatTime,
  formatWon,
  FULFILLMENT_LABEL,
  PAYMENT_LABEL,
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

type Filter = "all" | "delivery" | "takeout" | "dine_in" | "unpaid";

const FILTER_QUERY: Record<Filter, OrderListQuery> = {
  all: {},
  delivery: { fulfillment_type: "delivery" },
  takeout: { fulfillment_type: "takeout" },
  dine_in: { fulfillment_type: "dine_in" },
  unpaid: { payment_status: "unpaid" },
};

function PayCell({ o }: { o: Pick<OrderSummary, "payment_method" | "payment_status"> }) {
  return (
    <span className="paycell" data-unpaid={o.payment_status === "unpaid" || undefined}>
      {o.payment_method ? PAYMENT_LABEL[o.payment_method] : "—"}
      <span className="paycell__state">{o.payment_status === "paid" ? "받음" : "미수"}</span>
    </span>
  );
}

function kindText(o: Pick<OrderSummary, "fulfillment_type" | "table_label">) {
  return o.fulfillment_type === "dine_in" && o.table_label
    ? o.table_label
    : FULFILLMENT_LABEL[o.fulfillment_type];
}

export function OrderListScreen({
  refreshKey = 0,
  onChanged,
}: {
  refreshKey?: number;
  onChanged?: () => void;
}) {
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
  const [filter, setFilter] = useState<Filter>("all");
  const [paying, setPaying] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    api.listOrders(FILTER_QUERY[filter]).then(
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
  }, [api, filter]);

  useEffect(load, [load, refreshKey]);

  const payment = useRef<{ input: string; key: string } | null>(null);
  async function markPaid(method: PaymentMethod) {
    if (!detail) return;
    setPaying(true);
    try {
      const input = JSON.stringify([detail.id, detail.version, method]);
      if (payment.current?.input !== input) payment.current = { input, key: crypto.randomUUID() };
      const paid = await api.recordPayment(
        detail.id,
        { payment_method: method, payment_status: "paid" },
        payment.current.key,
      );
      setDetail((prev) =>
        prev?.id === paid.id && prev.version <= paid.version ? { ...prev, ...paid } : prev,
      );
      load();
      onChanged?.();
    } catch (e) {
      setDetailError(e);
    } finally {
      setPaying(false);
    }
  }

  // 한 영업일 주문이 한 페이지(100건)를 넘으면 다음 커서로 이어 받는다.
  function loadMore() {
    if (!page?.next_cursor) return;
    setLoadingMore(true);
    api
      .listOrders({
        ...FILTER_QUERY[filter],
        business_date: page.business_date,
        cursor: page.next_cursor,
      })
      .then(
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

  const s = page?.summary;
  const countOf = (f: Filter) =>
    !s
      ? 0
      : f === "all"
        ? s.order_count
        : f === "unpaid"
          ? s.unpaid.order_count
          : (s.by_fulfillment.find((b) => b.fulfillment_type === f)?.order_count ?? 0);

  return (
    <div className="orders">
      <section className="orders__list" aria-label="주문 목록">
        <header className="orders__head">
          <h2 className="orders__title">
            {page ? `${formatBusinessDate(page.business_date)} 영업일` : "주문 현황"}
          </h2>
          <div className="status-tabs" role="tablist" aria-label="주문 거르기">
            {(["all", "delivery", "takeout", "dine_in", "unpaid"] as const).map((f) => (
              <button
                key={f}
                type="button"
                role="tab"
                aria-selected={filter === f}
                className="status-tab"
                data-tone={f === "unpaid" && countOf(f) > 0 ? "warn" : undefined}
                onClick={() => {
                  setFilter(f);
                  setSelected(null);
                }}
              >
                {f === "all" ? "전체" : f === "unpaid" ? "미수" : FULFILLMENT_LABEL[f]}{" "}
                <span className="num">{countOf(f)}</span>
              </button>
            ))}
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
            {page.summary.unpaid.order_count > 0 && (
              <span className="kpi kpi--warn">
                <span className="kpi__label">미수</span>
                <span className="kpi__value num">
                  {page.summary.unpaid.order_count}건 {formatWon(page.summary.unpaid.total)}
                </span>
              </span>
            )}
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
          <p className="muted pad">{filter === "all" ? "주문 없음" : "해당 주문 없음"}</p>
        )}
        {page && page.items.length > 0 && (
          <div className="table-wrap">
            <table className="otable">
              <thead>
                <tr>
                  <th className="otable__turn">번호</th>
                  <th>시각</th>
                  <th>채널</th>
                  <th>방식</th>
                  <th>손님</th>
                  <th className="otable__menu">메뉴</th>
                  <th className="num">금액</th>
                  <th>결제</th>
                  <th>상태</th>
                </tr>
                <tr className="otable__sum">
                  <td colSpan={6}>
                    {filter === "all" ? "합계" : "이 목록"}{" "}
                    <span className="num">
                      {filter === "all" ? page.summary.order_count : countOf(filter)}
                    </span>
                    건
                    {page.next_cursor && (
                      <span className="muted"> · {page.items.length}건 표시 중</span>
                    )}
                  </td>
                  <td className="num">
                    {filter === "all"
                      ? formatWon(page.summary.total)
                      : filter === "unpaid"
                        ? formatWon(page.summary.unpaid.total)
                        : formatWon(
                            page.summary.by_fulfillment.find((b) => b.fulfillment_type === filter)
                              ?.total ?? { amount: 0, currency: "KRW" },
                          )}
                  </td>
                  <td colSpan={2} />
                </tr>
              </thead>
              <tbody>
                {page.items.map((o) => (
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
                    <td className="otable__turn num">{o.order_no}</td>
                    <td className="num">
                      {formatTime(o.ordered_at)}
                      <div className="otable__elapsed">{formatElapsed(o.ordered_at, now)}</div>
                    </td>
                    <td className="otable__channel" data-channel={o.channel}>
                      {CHANNEL[o.channel]}
                    </td>
                    <td className="otable__kind" data-kind={o.fulfillment_type}>
                      {kindText(o)}
                    </td>
                    <td className="otable__who">
                      {o.contact_masked ? (
                        <>
                          <span>
                            {o.contact_masked.customer_name ?? ""}
                            {o.contact_masked.phone_last4 && (
                              <span className="num"> ·{o.contact_masked.phone_last4}</span>
                            )}
                          </span>
                          {o.contact_masked.address_short && (
                            <div className="otable__elapsed">{o.contact_masked.address_short}</div>
                          )}
                        </>
                      ) : (
                        <span className="muted">—</span>
                      )}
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
                    <td className="num otable__amount">{formatWon(o.total)}</td>
                    <td>
                      <PayCell o={o} />
                    </td>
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
        {!selected ? null : detailError ? (
          <div className="pad-sm">
            <Notice tone="error">{errorMessage(detailError)}</Notice>
          </div>
        ) : !detail ? (
          <p className="muted pad">주문 내용을 불러오고 있어요…</p>
        ) : (
          <article className="receipt">
            <header className="receipt__head">
              <span className="receipt__turn num">#{detail.order_no}</span>
              <span className="receipt__meta">
                <ChannelCell channel={detail.channel} />
                <span className="kindtag" data-kind={detail.fulfillment_type}>
                  {kindText(detail)}
                </span>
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
            {detail.contact && (
              <dl className="rinfo">
                {detail.contact.customer_name && (
                  <div>
                    <dt>손님</dt>
                    <dd>{detail.contact.customer_name}</dd>
                  </div>
                )}
                {detail.contact.phone && (
                  <div>
                    <dt>전화</dt>
                    <dd className="num">{formatPhone(detail.contact.phone)}</dd>
                  </div>
                )}
                {detail.contact.address && (
                  <div>
                    <dt>주소</dt>
                    <dd>
                      {detail.contact.address} {detail.contact.address_detail}
                    </dd>
                  </div>
                )}
              </dl>
            )}
            {(detail.store_request ||
              detail.rider_request ||
              detail.utensils_needed ||
              detail.memo) && (
              <dl className="rinfo rinfo--req">
                {detail.store_request && (
                  <div>
                    <dt>가게 요청</dt>
                    <dd>{detail.store_request}</dd>
                  </div>
                )}
                {detail.rider_request && (
                  <div>
                    <dt>배달 요청</dt>
                    <dd>{detail.rider_request}</dd>
                  </div>
                )}
                {detail.utensils_needed && (
                  <div>
                    <dt>수저</dt>
                    <dd>필요</dd>
                  </div>
                )}
                {detail.memo && (
                  <div>
                    <dt>메모</dt>
                    <dd>{detail.memo}</dd>
                  </div>
                )}
              </dl>
            )}
            {detail.adjustments.length > 0 && (
              <dl className="breakdown breakdown--receipt">
                <div>
                  <dt>메뉴</dt>
                  <dd className="num">{formatWon(detail.items_total)}</dd>
                </div>
                {detail.adjustments.map((a) => (
                  <div key={a.kind + a.name}>
                    <dt>{a.name}</dt>
                    <dd className="num">
                      {a.kind === "discount" ? "−" : "+"}
                      {formatWon(a.amount)}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
            <footer className="receipt__total">
              <span>합계</span>
              <span className="num">{formatWon(detail.total)}</span>
            </footer>
            <div className="receipt__pay">
              <PayCell o={detail} />
              {detail.payment_status === "unpaid" && (
                <span className="receipt__payact">
                  {(["card", "cash", "transfer"] as const).map((m) => (
                    <ActionButton
                      key={m}
                      variant={detail.payment_method === m ? "brandSolid" : "neutralWeak"}
                      size="medium"
                      disabled={paying}
                      onClick={() => void markPaid(m)}
                    >
                      {PAYMENT_LABEL[m]} 받음
                    </ActionButton>
                  ))}
                </span>
              )}
            </div>
          </article>
        )}
      </section>
    </div>
  );
}
