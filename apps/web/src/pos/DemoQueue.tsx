import { readDemoPages } from "./readDemoPages";
import { ActionButton } from "@seed-design/react";
import { useEffect, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import type { Order, OrderSummary } from "../shared/api/types";
import { formatTime } from "../shared/format";
import "./DemoQueue.css";

function matches(row: OrderSummary | Order, day: string) {
  return (
    row.business_date === day &&
    row.status === "accepted" &&
    row.channel === "pos" &&
    row.fulfillment_type === "takeout" &&
    /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(row.id)
  );
}

function Ticket({ row }: { row: OrderSummary }) {
  const api = useApi();
  const [retry, setRetry] = useState(0);
  const [order, setOrder] = useState<Order | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    setOrder(null);
    setFailed(false);
    api
      .getOrder(row.id)
      .then((result) => {
        if (!active) return;
        if (
          result.id === row.id &&
          result.order_no === row.order_no &&
          matches(result, row.business_date)
        )
          setOrder(result);
        else setFailed(true);
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, [api, row, retry]);
  if (failed)
    return (
      <p role="alert">
        주문 상세를 확인할 수 없어요.{" "}
        <ActionButton variant="neutralWeak" onClick={() => setRetry((n) => n + 1)}>
          상세 다시 시도
        </ActionButton>
      </p>
    );
  if (!order) return <p role="status">주문 상세를 읽고 있어요.</p>;
  return (
    <>
      <h2>{order.order_no}번 · 포장</h2>
      <p>{formatTime(order.ordered_at)} 접수</p>
      {order.items.map((item) => (
        <div className="demo-ticket" key={item.id}>
          <div>
            <strong>{item.name}</strong>
            <b>{item.quantity}개</b>
          </div>
          {item.selected_options.map((option, index) => (
            <div key={index}>
              <span>{option.name}</span>
              <span>× {option.quantity}</span>
            </div>
          ))}
        </div>
      ))}
    </>
  );
}

type Batch = { day: string; rows: OrderSummary[]; cursor: string | null; updated: Date };
export function DemoQueue({
  back,
  refreshKey = 0,
  refresh,
}: {
  back: () => void;
  refreshKey?: number;
  refresh?: () => void;
}) {
  const api = useApi();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [selected, setSelected] = useState<OrderSummary | null>(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [request, setRequest] = useState(0);
  const pages = useRef(1);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setFailed(false);
    setSelected(null);
    readDemoPages(
      api,
      { status: "accepted", fulfillment_type: "takeout", limit: 50 },
      pages.current,
      () => active,
    )
      .then(({ page, depth }) => {
        if (!active) return;
        pages.current = depth;
        setBatch({
          day: page.business_date,
          rows: page.items.filter((row) => matches(row, page.business_date)),
          cursor: page.next_cursor,
          updated: new Date(),
        });
      })
      .catch(() => {
        if (active) setFailed(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [api, refreshKey, request]);
  function reload() {
    if (refresh) refresh();
    else setRequest((n) => n + 1);
  }
  return (
    <section className="demo-queue" aria-label="포장 주문 대기창">
      <header>
        <ActionButton variant="neutralWeak" onClick={back}>
          주문 장부
        </ActionButton>
        <h2>포장 접수 내역</h2>
        {batch && (
          <span>
            {batch.day} · 불러온 주문 {batch.rows.length}건{batch.cursor && " · 더 있음"} · 마지막
            갱신 {formatTime(batch.updated.toISOString())}
          </span>
        )}
        <ActionButton variant="neutralWeak" onClick={reload} disabled={loading}>
          {failed ? "다시 시도" : "새로고침"}
        </ActionButton>
      </header>
      <div className="demo-queue__rows">
        {failed ? (
          <p role="alert">장부를 불러오지 못했어요.{batch && " 마지막 조회 결과예요."}</p>
        ) : loading ? (
          <p role="status">접수 내역을 읽고 있어요.</p>
        ) : (
          batch && !batch.rows.length && !batch.cursor && <p>매장 직접 포장 접수분이 없어요.</p>
        )}
        {batch?.rows.map((row) => (
          <button
            type="button"
            key={row.id}
            disabled={failed || loading}
            aria-pressed={selected?.id === row.id}
            onClick={() => setSelected(row)}
          >
            <b>{row.order_no}번</b>
            <span>
              {row.item_lines.map((item) => item.name + " × " + item.quantity).join(", ")}
            </span>
            <time>{formatTime(row.ordered_at)}</time>
          </button>
        ))}
        {batch?.cursor && !loading && !failed && (
          <ActionButton
            variant="neutralWeak"
            onClick={() => {
              pages.current++;
              setRequest((n) => n + 1);
            }}
          >
            다음 주문 보기
          </ActionButton>
        )}
      </div>
      <article aria-label="포장 주문 상세" aria-live="polite">
        {selected ? (
          <Ticket key={selected.id} row={selected} />
        ) : (
          <p>왼쪽에서 주문을 선택하면 메뉴와 옵션이 보여요.</p>
        )}
      </article>
    </section>
  );
}
