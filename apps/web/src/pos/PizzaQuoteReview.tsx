import { useState } from "react";
import type { CatalogPlan, MenuItem } from "../shared/api/types";
import { formatWon } from "../shared/format";

type Line = CatalogPlan["items"][number];
type Row = Line & { name: string };
export type QuoteRows = Map<string, Row>;

function issue(line: Line, item: MenuItem, increase: number) {
  if (!Number.isSafeInteger(line.version) || line.version !== item.version)
    return "메뉴 버전이 달라요.";
  if (
    typeof line.channel !== "string" ||
    !line.channel.trim() ||
    typeof line.size !== "string" ||
    !line.size.trim()
  )
    return "판매처 또는 크기를 확인할 수 없어요.";
  if (line.sale_status !== item.sale_status || line.new_sale_status !== item.sale_status)
    return "판매 상태가 달라요.";
  if (
    line.price?.currency !== "KRW" ||
    item.price.currency !== "KRW" ||
    !Number.isSafeInteger(line.price.amount) ||
    line.price.amount < 0 ||
    line.price.amount !== item.price.amount
  )
    return "현재 가격이 달라요.";
  if (
    line.new_price?.currency !== "KRW" ||
    !Number.isSafeInteger(line.new_price.amount) ||
    line.new_price.amount - line.price.amount !== increase
  )
    return "변경 가격이 인상액과 맞지 않아요.";
}

// Return only names from the local menu. Never show partial prices from a rejected response.
export function checkQuote(
  plan: CatalogPlan,
  store: string,
  amount: number,
  selected: MenuItem[],
): QuoteRows | string[] {
  if (plan?.store_id !== store) return ["매장 정보가 일치하지 않아요."];
  if (plan.increase?.currency !== "KRW" || plan.increase.amount !== amount)
    return ["요청한 인상액과 견적이 달라요."];
  const targets = new Set(selected.map((m) => m.id));
  if (!Array.isArray(plan.items) || plan.items.some((line) => !targets.has(line?.menu_item_id)))
    return ["선택하지 않은 메뉴가 포함됐어요."];
  const lines = new Map<string, Line>();
  const duplicates = new Set<string>();
  for (const line of plan.items) {
    if (lines.has(line.menu_item_id)) duplicates.add(line.menu_item_id);
    lines.set(line.menu_item_id, line);
  }
  const errors: string[] = [];
  const rows: QuoteRows = new Map();
  for (const item of selected) {
    const line = lines.get(item.id);
    const problem = !line
      ? "견적에서 빠졌어요."
      : duplicates.has(item.id)
        ? "견적이 중복됐어요."
        : issue(line, item, amount);
    if (problem) errors.push(item.name + " · " + problem);
    else if (line) rows.set(item.id, { ...line, name: item.name });
  }
  return errors.length ? errors : rows;
}

function priceChange(row: Row, old: Row | undefined) {
  if (!old) return "추가";
  const difference = row.new_price.amount - old.new_price.amount;
  if (difference !== 0)
    return (difference > 0 ? "+" : "") + formatWon({ currency: "KRW", amount: difference });
  if (
    row.version !== old.version ||
    row.name !== old.name ||
    row.channel !== old.channel ||
    row.size !== old.size ||
    row.price.amount !== old.price.amount ||
    row.sale_status !== old.sale_status
  )
    return "변경가 동일";
  return "동일";
}

function Scope({ rows, narrow }: { rows: QuoteRows; narrow: (targets: QuoteRows) => void }) {
  const choices = (field: "channel" | "size") => [
    ...new Set([...rows.values()].map((row) => row[field]!)),
  ];
  const [channels, setChannels] = useState<string[]>([]);
  const [sizes, setSizes] = useState(() => choices("size"));
  function group(
    field: "channel" | "size",
    title: string,
    values: string[],
    update: (next: string[]) => void,
  ) {
    return (
      <fieldset>
        <legend>{title}</legend>
        {choices(field).map((value) => (
          <label key={value}>
            <input
              type="checkbox"
              aria-label={value + " " + title}
              checked={values.includes(value)}
              onChange={(e) =>
                update(
                  e.target.checked ? [...values, value] : values.filter((item) => item !== value),
                )
              }
            />
            {value}
          </label>
        ))}
      </fieldset>
    );
  }
  const subset = new Map(
    [...rows].filter(([, line]) => channels.includes(line.channel!) && sizes.includes(line.size!)),
  );
  return (
    <div className="pq-scope">
      {group("channel", "판매처", channels, setChannels)}
      {group("size", "크기", sizes, setSizes)}
      <span>
        견적 {rows.size}개 중 {subset.size}개 선택
      </span>
      <button type="button" disabled={!subset.size} onClick={() => narrow(subset)}>
        선택 범위 재견적
      </button>
    </div>
  );
}

export function PizzaQuoteReview({
  rows,
  previous,
  narrow,
}: {
  rows: QuoteRows;
  previous?: QuoteRows;
  narrow: (targets: QuoteRows) => void;
}) {
  const [checked, mark] = useState<string[]>([]);
  const [pending, filter] = useState(false);
  const remaining = [...rows.values()].filter(
    (row) => !pending || !checked.includes(row.menu_item_id),
  );
  return (
    <>
      <Scope rows={rows} narrow={narrow} />
      <div className="pq-count">
        <strong role="status">
          검토 {checked.length}/{rows.size}개
        </strong>
        <span>검토 표시는 승인이나 가격 반영에 쓰이지 않아요.</span>
        <label>
          <input type="checkbox" checked={pending} onChange={(e) => filter(e.target.checked)} />
          미검토만
        </label>
      </div>
      {previous && (
        <div className="pq-history">
          <strong>직전 견적과 비교</strong>
          {[...previous.values()]
            .filter((row) => !rows.has(row.menu_item_id))
            .map((row) => (
              <span key={row.menu_item_id}>제외 · {row.name}</span>
            ))}
        </div>
      )}
      {remaining.length === 0 ? (
        <p>검토할 항목이 없어요.</p>
      ) : (
        <div className="pq-result">
          <table aria-label="피자 가격 검토">
            <thead>
              <tr>
                <th>메뉴 · 버전</th>
                <th>판매처 · 크기</th>
                <th>현재</th>
                <th>변경 후</th>
                {previous && <th>직전 대비</th>}
                <th>검토</th>
              </tr>
            </thead>
            <tbody>
              {remaining.map((row) => {
                const id = row.menu_item_id;
                const old = previous?.get(id);
                const done = checked.includes(id);
                return (
                  <tr key={id}>
                    <th scope="row">
                      {row.name} <span>v{row.version}</span>
                      {row.sale_status === "sold_out" && <small>품절</small>}
                      {old && old.sale_status !== row.sale_status && (
                        <small>이전 {old.sale_status === "sold_out" ? "품절" : "판매 중"}</small>
                      )}
                      {old && old.name !== row.name && <small>이전 {old.name}</small>}
                      {old && old.version !== row.version && <small>이전 v{old.version}</small>}
                    </th>
                    <td>
                      {row.channel} · {row.size}
                      {old && (old.channel !== row.channel || old.size !== row.size) && (
                        <small>
                          이전 {old.channel} · {old.size}
                        </small>
                      )}
                    </td>
                    <td>
                      {formatWon(row.price)}
                      {old && old.price.amount !== row.price.amount && (
                        <small>이전 {formatWon(old.price)}</small>
                      )}
                    </td>
                    <td>
                      <strong>{formatWon(row.new_price)}</strong>
                      {old && old.new_price.amount !== row.new_price.amount && (
                        <small>이전 {formatWon(old.new_price)}</small>
                      )}
                    </td>
                    {previous && <td>{priceChange(row, old)}</td>}
                    <td>
                      <label>
                        <input
                          type="checkbox"
                          aria-label={row.name + " 검토"}
                          checked={done}
                          onChange={() =>
                            mark(done ? checked.filter((item) => item !== id) : [...checked, id])
                          }
                        />
                      </label>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
