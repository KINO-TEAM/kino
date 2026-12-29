import type { OrderQuote } from "../shared/api/types";
import { formatWon } from "../shared/format";

type Props = {
  price: Pick<OrderQuote, "items_total" | "adjustments">;
  receipt?: boolean;
};

export function OrderBreakdown({ price, receipt = false }: Props) {
  if (!price.adjustments.length) return null;
  return (
    <dl className={receipt ? "breakdown breakdown--receipt" : "breakdown"}>
      <div>
        <dt>메뉴</dt>
        <dd className="num">{formatWon(price.items_total)}</dd>
      </div>
      {/* Rows are display-only. Even identical adjustments can occur more than once. */}
      {price.adjustments.map((a, index) => (
        <div key={index}>
          <dt>{a.name}</dt>
          <dd className="num">
            {a.kind === "discount" ? "−" : "+"}
            {formatWon(a.amount)}
          </dd>
        </div>
      ))}
    </dl>
  );
}
