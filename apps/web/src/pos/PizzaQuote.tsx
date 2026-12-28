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
import { useState, useRef } from "react";
import { useApi } from "../shared/api/context";
import type { CatalogPlan, MenuItem, MenuGroup } from "../shared/api/types";
import { formatWon } from "../shared/format";
import "./pizza-quote.css";

function current(plan: CatalogPlan, store: string, amount: number, selected: MenuItem[]) {
  const pending = new Map(selected.map((item) => [item.id, item]));
  return (
    plan.store_id === store &&
    plan.increase?.currency === "KRW" &&
    plan.increase.amount === amount &&
    Array.isArray(plan.items) &&
    plan.items.length === selected.length &&
    plan.items.every((line) => {
      const item = pending.get(line.menu_item_id);
      return (
        item &&
        pending.delete(item.id) &&
        item.version === line.version &&
        item.price.amount === line.price.amount &&
        line.price.currency === "KRW" &&
        line.new_price.currency === "KRW" &&
        Number.isSafeInteger(line.new_price.amount) &&
        line.new_price.amount - line.price.amount === amount &&
        line.sale_status === item.sale_status &&
        line.new_sale_status === item.sale_status &&
        line.channel?.trim() &&
        line.size?.trim()
      );
    })
  );
}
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
  const [result, set] = useState<{ api: typeof api; plan: CatalogPlan }>();
  const [error, fail] = useState(false);
  const [busy, wait] = useState(false);
  const loading = useRef(false);
  const selected = items.filter((item) => selection.includes(item.id));
  const increase = Number(amount);
  const plan =
    result?.api === api && current(result.plan, api.storeId, increase, selected)
      ? result.plan
      : undefined;
  const valid = /^[1-9]\d*$/.test(amount) && Number.isSafeInteger(increase) && selected.length > 0;
  function reset() {
    set(undefined);
    fail(false);
  }
  async function quote() {
    if (loading.current || !valid) return;
    loading.current = true;
    wait(true);
    reset();
    try {
      const data = await api.quotePizzaPrices({
        menu_item_ids: selected.map((m) => m.id),
        increase: { currency: "KRW", amount: increase },
      });
      if (!current(data, api.storeId, increase, selected)) throw Error();
      set({ api, plan: data });
    } catch {
      fail(true);
    } finally {
      loading.current = false;
      wait(false);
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
            <p>피자 본품을 선택하세요. 견적을 조회해도 판매 가격은 바뀌지 않아요.</p>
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
                  onChange={(e) => {
                    reset();
                    edit(e.target.value);
                  }}
                />{" "}
                원
              </label>
              <ActionButton
                disabled={busy || !valid}
                onClick={() => void quote()}
                variant="brandSolid"
              >
                {busy ? "조회 중" : plan ? "다시 견적" : "견적 보기"}
              </ActionButton>
            </div>
            <div className="pq-count">
              <strong>선택 {selected.length}개</strong>
              <button
                type="button"
                disabled={busy || !selection.length}
                onClick={() => {
                  select([]);
                  reset();
                }}
              >
                선택 해제
              </button>
            </div>
            {error && (
              <p role="alert">
                견적을 확인하지 못했어요. 피자 본품, 메뉴 변경 여부와 매장 권한을 확인하세요.
              </p>
            )}
            {plan && (
              <div className="pq-result">
                <table>
                  <thead>
                    <tr>
                      <th>메뉴</th>
                      <th>판매처 · 크기</th>
                      <th>현재</th>
                      <th>변경 후</th>
                    </tr>
                  </thead>
                  <tbody>
                    {plan.items.map((line) => (
                      <tr key={line.menu_item_id}>
                        <th>{items.find((m) => m.id === line.menu_item_id)?.name}</th>
                        <td>
                          {line.channel} · {line.size}
                        </td>
                        <td>{formatWon(line.price)}</td>
                        <td>
                          <strong>{formatWon(line.new_price)}</strong>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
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
                        reset();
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
