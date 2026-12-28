import {
  ActionButton,
  DialogRoot,
  DialogBackdrop,
  DialogPositioner,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogBody,
} from "@seed-design/react";
import { useLayoutEffect, useState, useRef } from "react";
import { useApi } from "../shared/api/context";
import type { MenuItem, MenuGroup } from "../shared/api/types";
import { formatWon } from "../shared/format";
import { checkQuote, PizzaQuoteReview, type QuoteRows } from "./PizzaQuoteReview";
import "./pizza-quote.css";

export function PizzaQuote({
  items,
  groups,
  close,
}: {
  items: MenuItem[];
  groups: MenuGroup[];
  close: () => void;
}) {
  const api = useApi();
  const [selection, select] = useState<string[]>([]);
  const [amount, edit] = useState("");
  const [group, filter] = useState("");
  const baseline = useRef<QuoteRows | undefined>(undefined);
  const [result, set] = useState<{ rows: QuoteRows; previous?: QuoteRows; request: number }>();
  const [errors, fail] = useState<string[]>([]);
  const [busy, wait] = useState(false);
  const generation = useRef(0);
  const selected = items.filter((item) => selection.includes(item.id));
  const increase = Number(amount);
  const complete =
    selected.length === selection.length &&
    new Set(selected.map((item) => item.id)).size === selection.length;
  const valid =
    /^[1-9]\d*$/.test(amount) && Number.isSafeInteger(increase) && selected.length > 0 && complete;
  const scope = JSON.stringify(
    selected.map((item) => [
      item.id,
      item.version,
      item.price.amount,
      item.price.currency,
      item.sale_status,
      item.menu_group_id,
      item.name,
    ]),
  );

  useLayoutEffect(() => {
    baseline.current = undefined;
    select([]);
    edit("");
    filter("");
  }, [api, api.storeId]);

  // Invalidate in-flight requests even if the same menu revision later returns.
  useLayoutEffect(() => {
    set(undefined);
    fail([]);
    wait(false);
    return () => {
      generation.current++;
    };
  }, [api, api.storeId, amount, scope]);

  async function quote(restrict?: QuoteRows) {
    const targets = restrict ? selected.filter((item) => restrict.has(item.id)) : selected;
    if (!targets.length || (restrict && restrict.size !== targets.length)) return;
    if (busy || !valid) return;
    const request = ++generation.current;
    wait(true);
    set(undefined);
    fail([]);
    try {
      const data = await api.quotePizzaPrices({
        menu_item_ids: targets.map((m) => m.id),
        increase: { currency: "KRW", amount: increase },
      });
      if (request !== generation.current) return;
      const rows = checkQuote(data, api.storeId, increase, targets);
      if (Array.isArray(rows)) return fail(rows);
      if (
        restrict &&
        [...rows].some(([id, line]) => {
          const prior = restrict.get(id);
          return !prior || line.channel !== prior.channel || line.size !== prior.size;
        })
      )
        return fail(["판매처 또는 크기가 달라요. 전체 견적을 다시 확인하세요."]);
      set({ rows, previous: baseline.current, request });
      baseline.current = rows;
    } catch {
      if (request === generation.current)
        fail(["견적을 확인하지 못했어요. 피자 본품, 메뉴 변경 여부와 매장 권한을 확인하세요."]);
    } finally {
      if (request === generation.current) wait(false);
    }
  }
  return (
    <DialogRoot
      open
      onOpenChange={(e) => {
        if (!e) close();
      }}
    >
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet pizza-quote" aria-labelledby="quote-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="quote-title">피자 가격 견적</DialogTitle>
            <ActionButton size="small" variant="neutralWeak" onClick={close}>
              닫기
            </ActionButton>
          </DialogHeader>
          <DialogBody className="sheet__body">
            <p>
              피자 본품을 선택하세요. 전체 선택 견적 후 판매처와 크기를 좁힐 수 있어요. 판매 가격은
              바뀌지 않아요.
            </p>
            <div className="pq-controls">
              <select
                disabled={busy}
                value={group}
                onChange={(e) => filter(e.target.value)}
                aria-label="대상 분류"
              >
                <option value="">전체 분류</option>
                {groups.map((g) => (
                  <option key={g.id} value={g.id}>
                    {g.name}
                  </option>
                ))}
              </select>
              <label>
                인상액{" "}
                <input
                  aria-label="인상액"
                  placeholder="예: 1000"
                  inputMode="numeric"
                  value={amount}
                  disabled={busy}
                  onChange={(e) => edit(e.target.value)}
                />{" "}
                원
              </label>
              <ActionButton
                disabled={busy || !valid}
                onClick={() => void quote()}
                variant="brandSolid"
              >
                {busy ? "조회 중" : result ? "다시 견적" : "견적 보기"}
              </ActionButton>
            </div>
            <div className="pq-count">
              <strong>선택 {selected.length}개</strong>
              <button type="button" disabled={busy || !selection.length} onClick={() => select([])}>
                선택 해제
              </button>
            </div>
            {!complete && (
              <p role="alert">메뉴 목록과 선택이 달라요. 선택을 해제하고 다시 골라 주세요.</p>
            )}
            {errors.length > 0 && (
              <div role="alert">
                {errors.map((error, index) => (
                  <p key={index}>{error}</p>
                ))}
              </div>
            )}
            {result && (
              <PizzaQuoteReview
                key={result.request}
                rows={result.rows}
                previous={result.previous}
                narrow={quote}
              />
            )}
            <div className="pq-options">
              {items
                .filter((item) => !group || group === item.menu_group_id)
                .map((m) => (
                  <label key={m.id}>
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={selection.includes(m.id)}
                      aria-label={m.name}
                      onChange={(e) => {
                        select(
                          e.target.checked
                            ? [...selection, m.id]
                            : selection.filter((id) => id !== m.id),
                        );
                      }}
                    />
                    {m.name}
                    <span>{formatWon(m.price)}</span>
                  </label>
                ))}
            </div>
          </DialogBody>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
