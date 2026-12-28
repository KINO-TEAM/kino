import { useEffect, useState, type Dispatch } from "react";
import { ActionButton } from "@seed-design/react";
import { alertFor, ingredients, localDate, toStamp, usage, validBooking } from "./kitchen";
import { CountSheet } from "../../shared/stock/CountSheet";
import type { Ticket, Action } from "./shift";

export function useClock() {
  const [now, set] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => set(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return now;
}

export function Stock({ orders }: { orders: Ticket[] }) {
  const { held, used, unknown } = usage(orders);
  return (
    <section className="rh-card" aria-label="예상 재료 사용량">
      <div className="rh-row">
        <h3>재료 사용량</h3>
        {!unknown && (
          <CountSheet
            lines={[
              {
                name: "도우",
                unit: "g",
                expected: 5000 - used[0] - 100,
                wasted: 100,
                reserved: held[0],
                generation: 0,
              },
              {
                name: "소스",
                unit: "ml",
                expected: 2000 - used[1] - 40,
                wasted: 40,
                reserved: held[1],
                generation: 0,
              },
              {
                name: "포장 상자",
                unit: "개",
                expected: 32 - used[2],
                wasted: 0,
                reserved: held[2],
                generation: 0,
              },
            ]}
          />
        )}
      </div>
      <p>조리 중에는 예약량으로 표시해요. 직원이 조리 완료를 누르면 예상 사용량에 반영돼요.</p>
      <table>
        <thead>
          <tr>
            <th>재료</th>
            <th>예약</th>
            <th>예상 사용</th>
          </tr>
        </thead>
        <tbody>
          {ingredients.map((label, i) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{held[i]}</td>
              <td>{used[i]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {unknown > 0 && <strong>레시피 미확인 {unknown}개 항목 제외</strong>}
      <small>예시 메뉴의 가상 레시피 기준입니다. 실재고에 반영되지 않아요.</small>
    </section>
  );
}
export function KitchenPanel({
  order,
  send,
  now,
}: {
  order: Ticket;
  send: Dispatch<Action>;
  now: number;
}) {
  const { id, stage, version, booking } = order;
  const [date, setDate] = useState(() => localDate(booking?.at ?? now + 20 * 60000));
  const [lead, setLead] = useState(String(booking?.lead ?? 30));
  const stamp = toStamp(date);
  const canSave = lead !== "" && validBooking(stamp, Number(lead), now);
  const alert = alertFor(order, now);
  return (
    <article className="rh-card rh-kitchen" aria-label="주방 주문">
      <div className="rh-row">
        <h3>{order.label}</h3>
        <strong>{stage}</strong>
      </div>
      {order.lines
        .filter((l) => l.quantity > 0)
        .map((line, i) => (
          <div className="rh-line" key={i}>
            <strong>
              {line.name} × {line.quantity}
            </strong>
            {line.options.map((opt, j) => (
              <span key={j}>{opt}</span>
            ))}
          </div>
        ))}
      {stage !== "완료" && (
        <ActionButton
          variant="brandSolid"
          onClick={() => send({ type: "advance", id, version, from: stage })}
        >
          {stage === "대기" ? "조리 시작" : "조리 완료"}
        </ActionButton>
      )}
      {stage === "대기" && (
        <>
          <h3>예약 알림</h3>
          {booking && (
            <div className="rh-reminder" role="status">
              {localDate(booking.at).replace("T", " ")} · {booking.lead}분 전 알림{" "}
              {alert && " · " + alert}
            </div>
          )}
          <label>
            예약 시각 (한국 시간)
            <input type="datetime-local" value={date} onChange={(e) => setDate(e.target.value)} />
          </label>
          <label>
            몇 분 전에 알릴까요?
            <input
              type="number"
              min={0}
              max={1440}
              value={lead}
              onChange={(e) => setLead(e.target.value)}
            />
          </label>
          {!canSave && <p>미래 시각과 0~1,440분 사이의 정수를 입력하세요.</p>}
          <div className="rh-row">
            <ActionButton
              variant="neutralWeak"
              disabled={!canSave}
              onClick={() =>
                send({
                  type: "reserve",
                  id,
                  version,
                  at: stamp,
                  lead: Number(lead),
                  now: Date.now(),
                })
              }
            >
              {booking ? "예약 변경" : "예약 저장"}
            </ActionButton>
            {booking && (
              <ActionButton
                variant="neutralWeak"
                onClick={() => send({ type: "reserve", id, version, at: null, lead: 0, now })}
              >
                예약 해제
              </ActionButton>
            )}
          </div>
          <p>이 시연 창에서만 알려요. 조리를 시작하면 알림은 종료돼요.</p>
        </>
      )}
    </article>
  );
}
