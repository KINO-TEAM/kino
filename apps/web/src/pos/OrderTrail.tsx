import type { Trail } from "../shared/api/desk";
import { formatWon } from "../shared/format";

const won = (amount: number) => formatWon({ amount, currency: "KRW" });
const actions = { edit: "주문 수정", partial_cancel: "부분 취소", cancel: "전체 취소" };

export function OrderTrail({ data }: { data: Trail }) {
  if (!data.items.length) return <p>변경 이력이 없습니다.</p>;
  return (
    <>
      <p>승인된 주문 변경 · 개정 {data.version} · 한국 시간</p>
      <p>
        직원 완료 여부와 폐기 선택은 변경 당시의 기록입니다. 실제 폐기나 환불 여부는 별도로
        확인하세요.
      </p>
      <table className="order-trail" aria-label="주문 변경 전후">
        <thead>
          <tr>
            <th>변경 · 시각</th>
            <th>금액 · 수량 (전 → 후)</th>
            <th>변경 당시</th>
          </tr>
        </thead>
        <tbody>
          {data.items.map((row) => (
            <tr key={row.version}>
              <th scope="row">
                개정 {row.version} · <strong>{actions[row.action]}</strong>
                <time dateTime={row.at}>
                  {new Date(Date.parse(row.at) + 9 * 3600000)
                    .toISOString()
                    .slice(0, 16)
                    .replace("T", " ")}
                </time>
              </th>
              <td>
                <span>
                  {won(row.before_total)} → {won(row.after_total)}
                </span>
                <span>
                  {row.before_quantity}개 → {row.after_quantity}개
                </span>
              </td>
              <td>
                <span>직원 완료 {row.staff_done ? "예" : "아니요"}</span>
                <span>폐기 선택 {row.waste === null ? "없음" : row.waste ? "예" : "아니요"}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
