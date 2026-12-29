import { formatWonAmount } from "../../shared/format";
import type { Dispatch } from "react";
import { ActionButton } from "@seed-design/react";
import { channels, incoming, summary } from "./platform";
import { amount, subtotal, type Ticket, type Action } from "./shift";

type Props = { storeId: string; orders: Ticket[]; send: Dispatch<Action> };

export function Channels({ storeId, orders, send }: Props) {
  const totals = summary(orders);
  return (
    <section className="rh-card" aria-label="모의 배달앱">
      <h3>모의 배달앱</h3>
      <p>각 앱에서 선결제 주문 042번을 한 건씩 받아요. 재수신해도 주문은 늘지 않아요.</p>
      <div className="rh-apps">
        {channels.map((channel) => {
          const event = incoming(channel, storeId);
          const seen = orders.some((o) => o.id === event.order.id);
          return (
            <ActionButton variant="neutralWeak" key={channel} onClick={() => send(event)}>
              {channel} {seen ? "재수신" : "수신"}
            </ActionButton>
          );
        })}
      </div>
      <h3>시연 마감 · {totals.count}건</h3>
      <div className="rh-row">
        <span>직접 수금</span>
        <strong>{formatWonAmount(totals.collected)}</strong>
      </div>
      <div className="rh-row">
        <span>앱 선결제</span>
        <strong>{formatWonAmount(totals.prepaid)}</strong>
      </div>
      <div className="rh-row">
        <span>미수</span>
        <strong>{formatWonAmount(totals.unpaid)}</strong>
      </div>
      <div className="rh-row">
        <strong>주문 합계</strong>
        <strong className="rh-total">{formatWonAmount(totals.total)}</strong>
      </div>
      <small>이 창에 담긴 주문만 합산해요. 실제 매출과 정산에는 반영되지 않아요.</small>
    </section>
  );
}

export function Slip({ order, send }: { order: Ticket; send: Dispatch<Action> }) {
  const { app, id, version, stage } = order;
  return (
    <article className="rh-card" aria-label="전표 미리보기">
      <div className="rh-row">
        <h3>전표 미리보기</h3>
        <span>시연용 · 출력 안 함</span>
      </div>
      <strong>
        {order.label} · {stage}
      </strong>
      {order.lines
        .filter((l) => l.quantity > 0)
        .map((l, i) => (
          <div key={i} className="rh-line">
            <div className="rh-row">
              <span>
                {l.name} × {l.quantity}
              </span>
              <strong>{formatWonAmount(subtotal(l))}</strong>
            </div>
            {l.options.map((opt, j) => (
              <small key={j}>{opt}</small>
            ))}
          </div>
        ))}
      <div className="rh-row">
        <strong>{order.payment ?? "미수"}</strong>
        <strong className="rh-total">{formatWonAmount(amount(order))}</strong>
      </div>
      {app && (
        <>
          <h3>조리 완료 알림</h3>
          <p>실제 앱에는 보내지 않아요.</p>
          {stage !== "완료" ? (
            <p>주방·예약 탭에서 조리를 완료하세요.</p>
          ) : (
            <>
              <div role="status" className="rh-reminder">
                {app.channel} 모의 전송 · {app.delivery}
              </div>
              {app.delivery !== "전송됨" && (
                <div className="rh-row">
                  {app.delivery === "대기" && (
                    <ActionButton
                      variant="neutralWeak"
                      onClick={() => send({ type: "notify", id, version, fail: true })}
                    >
                      전송 실패 재현
                    </ActionButton>
                  )}
                  <ActionButton
                    variant="brandSolid"
                    onClick={() => send({ type: "notify", id, version, fail: false })}
                  >
                    {app.delivery === "실패" ? "모의 재시도" : "모의 전송"}
                  </ActionButton>
                </div>
              )}
            </>
          )}
        </>
      )}
    </article>
  );
}
