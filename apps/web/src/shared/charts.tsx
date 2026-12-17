// 작은 창에 들어가는 막대 그래프. 값은 모두 서버 summary 그대로 쓰고 화면은 길이 비율만 정한다.
// 색은 한 가지(크기만 표현), 이름·값은 글자로 함께 적어 색만으로 읽지 않게 한다.
import type { Money, OrderChannel } from "./api/types";
import { formatWon } from "./format";

export const CHANNEL_LABEL: Record<OrderChannel, string> = {
  pos: "POS",
  baemin: "배민",
  coupang_eats: "쿠팡이츠",
  yogiyo: "요기요",
  ddangyo: "땡겨요",
};

export function ChannelBars({
  rows,
}: {
  rows: { channel: OrderChannel; order_count: number; total: Money }[];
}) {
  const max = Math.max(1, ...rows.map((r) => r.total.amount));
  const sorted = [...rows].sort((a, b) => b.total.amount - a.total.amount);
  return (
    <table className="hbars">
      <caption className="sr-only">채널별 매출</caption>
      <tbody>
        {sorted.map((r) => (
          <tr key={r.channel}>
            <th scope="row">
              <span className="channel" data-channel={r.channel}>
                {CHANNEL_LABEL[r.channel]}
              </span>
            </th>
            <td className="hbars__bar">
              <span
                className="hbars__fill"
                style={{ width: `${(r.total.amount / max) * 100}%` }}
                title={`${CHANNEL_LABEL[r.channel]} ${r.order_count}건 ${formatWon(r.total)}`}
              />
            </td>
            <td className="num hbars__count">{r.order_count}건</td>
            <td className="num hbars__amount">{formatWon(r.total)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** 시간대별 주문 건수. 사이에 주문이 없는 시간은 0으로 채워 빈칸을 보이게 한다. */
export function HourColumns({
  rows,
}: {
  rows: { hour: number; order_count: number; total: Money }[];
}) {
  if (rows.length === 0) return null;
  const first = rows[0]!.hour;
  const last = rows.at(-1)!.hour;
  const span = (last - first + 24) % 24;
  const hours = Array.from({ length: span + 1 }, (_, i) => (first + i) % 24);
  const byHour = new Map(rows.map((r) => [r.hour, r]));
  const max = Math.max(1, ...rows.map((r) => r.order_count));
  return (
    <figure className="cols" aria-label="시간대별 주문 건수">
      <div className="cols__plot">
        {hours.map((h) => {
          const r = byHour.get(h);
          const n = r?.order_count ?? 0;
          return (
            <div
              key={h}
              className="cols__col"
              title={`${h}시 ${n}건${r ? ` ${formatWon(r.total)}` : ""}`}
            >
              <span className="cols__value num">{n > 0 ? n : ""}</span>
              <span className="cols__fill" style={{ height: `${(n / max) * 100}%` }} />
              <span className="cols__label">{h}</span>
            </div>
          );
        })}
      </div>
      <figcaption className="cols__caption">시간대별 주문 건수(시)</figcaption>
    </figure>
  );
}
