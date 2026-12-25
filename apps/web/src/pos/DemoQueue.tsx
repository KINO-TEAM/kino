import { ActionButton } from "@seed-design/react";
import { useEffect, useState } from "react";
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
  const [order, setOrder] = useState<Order | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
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
  }, [api, row]);
  if (failed) return <p role="alert">주문 상세를 확인할 수 없어요. 장부에서 다시 확인해 주세요.</p>;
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

type Batch = { day: string; rows: OrderSummary[]; cursor: string | null };
export function DemoQueue({ back }: { back: () => void }) {
  const api = useApi();
  const [batch, setBatch] = useState<Batch | null>(null);
  const [selected, setSelected] = useState<OrderSummary | null>(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    if (!loading) return;
    let active = true;
    api
      .listOrders({
        status: "accepted",
        fulfillment_type: "takeout",
        limit: 50,
        business_date: batch?.day,
        cursor: batch?.cursor,
      })
      .then((page) => {
        if (!active) return;
        const day = page.business_date;
        if (
          !day ||
          (batch && batch.day !== day) ||
          (page.next_cursor && page.next_cursor === batch?.cursor)
        )
          throw new Error();
        const rows = new Map(batch?.rows.map((row) => [row.id, row]));
        for (const row of page.items) if (matches(row, day)) rows.set(row.id, row);
        setBatch({ day, rows: [...rows.values()], cursor: page.next_cursor });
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
  }, [api, batch, loading]);
  return (
    <section className="demo-queue" aria-label="포장 주문 대기창">
      <header>
        <ActionButton variant="neutralWeak" onClick={back}>
          주문 장부
        </ActionButton>
        <h2>포장 접수 내역</h2>
        {batch && (
          <span>
            {batch.day} · 불러온 주문 {batch.rows.length}건{batch.cursor && " · 더 있음"}
          </span>
        )}
      </header>
      <div className="demo-queue__rows">
        {batch?.rows.map((row) => (
          <button
            type="button"
            key={row.id}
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
        {failed ? (
          <p role="alert">장부를 불러오지 못했어요.</p>
        ) : loading ? (
          <p role="status">접수 내역을 읽고 있어요.</p>
        ) : (
          batch && !batch.rows.length && !batch.cursor && <p>접수된 포장 주문이 없어요.</p>
        )}
        {batch?.cursor && !loading && (
          <ActionButton
            variant="neutralWeak"
            onClick={() => {
              setFailed(false);
              setLoading(true);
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
