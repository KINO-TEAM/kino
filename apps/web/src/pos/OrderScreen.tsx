import { useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import { NetworkError } from "../shared/api/client";
import type { MenuGroup, MenuItem, Order, SelectedOptionInput } from "../shared/api/types";
import { formatDelta, formatWon } from "../shared/format";
import { errorMessage, Icon, Notice, Stepper } from "../shared/ui";
import { addLine, type CartLine, changeQuantity, toRequest } from "./cart";
import { OptionSheet } from "./OptionSheet";
import { useQuote } from "./useQuote";

type Menu = { groups: MenuGroup[]; items: MenuItem[] };
type Submit =
  | { status: "idle" }
  | { status: "sending" }
  | { status: "done"; order: Order }
  | { status: "error"; error: unknown };

const NO_GROUP = "none";

export function OrderScreen({ onOrderPlaced }: { onOrderPlaced: () => void }) {
  const api = useApi();
  const [menu, setMenu] = useState<Menu | null>(null);
  const [menuError, setMenuError] = useState<unknown>(null);
  const [reload, setReload] = useState(0);
  const [groupId, setGroupId] = useState<string | null>(null);
  const [optionFor, setOptionFor] = useState<MenuItem | null>(null);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [memo, setMemo] = useState("");
  const [submit, setSubmit] = useState<Submit>({ status: "idle" });
  // 같은 장바구니를 다시 보내면(연결 끊김 뒤 재시도) 같은 멱등 키를 쓴다.
  const idempotency = useRef<{ body: string; key: string } | null>(null);

  useEffect(() => {
    let current = true;
    setMenuError(null);
    Promise.all([api.listMenuGroups(), api.listMenuItems()]).then(
      ([groups, items]) => {
        if (!current) return;
        setMenu({ groups, items });
        setGroupId((prev) => prev ?? groups[0]?.id ?? NO_GROUP);
      },
      (error: unknown) => current && setMenuError(error),
    );
    return () => {
      current = false;
    };
  }, [api, reload]);

  const request = useMemo(() => (cart.length ? toRequest(cart, memo) : null), [cart, memo]);
  const quote = useQuote(request ? { items: request.items } : null);
  const visibleItems = useMemo(
    () => menu?.items.filter((m) => (m.menu_group_id ?? NO_GROUP) === groupId) ?? [],
    [menu, groupId],
  );
  const ungrouped = menu?.items.some((m) => m.menu_group_id === null) ?? false;

  // 접수 중에는 장바구니를 잠근다. 보낸 내용과 화면이 어긋나지 않게(성공하면 장바구니를 비우므로).
  const locked = submit.status === "sending";

  function pick(item: MenuItem) {
    if (locked || item.sale_status === "sold_out") return;
    if (item.option_group_ids.length > 0) setOptionFor(item);
    else add(item, [], 1);
  }

  function add(item: MenuItem, options: SelectedOptionInput[], quantity: number) {
    setCart((prev) => addLine(prev, item.id, options, quantity));
    setSubmit({ status: "idle" });
  }

  async function placeOrder() {
    if (!request) return;
    const body = JSON.stringify(request);
    if (idempotency.current?.body !== body) {
      idempotency.current = { body, key: crypto.randomUUID() };
    }
    setSubmit({ status: "sending" });
    try {
      const order = await api.createOrder(request, idempotency.current.key);
      idempotency.current = null;
      setCart([]);
      setMemo("");
      setSubmit({ status: "done", order });
      onOrderPlaced();
    } catch (error) {
      setSubmit({ status: "error", error });
    }
  }

  const quoted = quote.status === "ok" ? quote.quote : null;
  const shownQuote = quoted ?? (quote.status === "loading" ? quote.previous : null);
  const canSubmit = Boolean(request && quoted && submit.status !== "sending");

  return (
    <div className="pos">
      <section className="menu-board" aria-label="메뉴">
        {menuError ? (
          <Notice
            tone="error"
            action={
              <button type="button" className="btn" onClick={() => setReload((n) => n + 1)}>
                <Icon name="refresh" /> 다시 불러오기
              </button>
            }
          >
            메뉴를 불러오지 못했어요. {errorMessage(menuError)}
          </Notice>
        ) : !menu ? (
          <p className="muted pad">메뉴를 불러오고 있어요…</p>
        ) : (
          <>
            <nav className="group-tabs" aria-label="메뉴 그룹">
              {menu.groups.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  className={`group-tab ${g.id === groupId ? "group-tab--on" : ""}`}
                  aria-pressed={g.id === groupId}
                  onClick={() => setGroupId(g.id)}
                >
                  {g.name}
                </button>
              ))}
              {ungrouped && (
                <button
                  type="button"
                  className={`group-tab ${groupId === NO_GROUP ? "group-tab--on" : ""}`}
                  aria-pressed={groupId === NO_GROUP}
                  onClick={() => setGroupId(NO_GROUP)}
                >
                  기타
                </button>
              )}
            </nav>
            <div className="menu-grid">
              {visibleItems.length === 0 && (
                <p className="muted pad">이 그룹에는 아직 메뉴가 없어요.</p>
              )}
              {visibleItems.map((item) => {
                const soldOut = item.sale_status === "sold_out";
                return (
                  <button
                    key={item.id}
                    type="button"
                    className={`menu-card ${soldOut ? "menu-card--off" : ""}`}
                    disabled={soldOut || locked}
                    onClick={() => pick(item)}
                  >
                    <span className="menu-card__name">{item.name}</span>
                    <span className="menu-card__foot">
                      <span className="menu-card__price">{formatWon(item.price)}</span>
                      {soldOut ? (
                        <span className="tag tag--error">품절</span>
                      ) : (
                        item.option_group_ids.length > 0 && <span className="tag">옵션</span>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}
      </section>

      <aside className="cart" aria-label="현재 주문">
        <header className="cart__header">
          <h2 className="cart__title">
            <Icon name="cart" /> 현재 주문
          </h2>
          {cart.length > 0 && (
            <button
              type="button"
              className="btn btn--ghost"
              disabled={locked}
              onClick={() => {
                setCart([]);
                setSubmit({ status: "idle" });
              }}
            >
              모두 비우기
            </button>
          )}
        </header>

        <div className="cart__lines">
          {submit.status === "done" && cart.length === 0 && (
            <Notice tone="done">주문을 접수했어요 · {formatWon(submit.order.total)}</Notice>
          )}
          {cart.length === 0 ? (
            <p className="muted pad">왼쪽에서 메뉴를 눌러 주문을 담아 주세요.</p>
          ) : (
            <ul className="lines">
              {cart.map((line, index) => {
                const priced = shownQuote?.items[index];
                const name =
                  priced?.name ?? menu?.items.find((m) => m.id === line.menu_item_id)?.name ?? "";
                return (
                  <li key={line.key} className="line">
                    <div className="line__main">
                      <span className="line__name">{name}</span>
                      {priced && priced.selected_options.length > 0 && (
                        <ul className="line__opts">
                          {priced.selected_options.map((o) => (
                            <li key={`${o.option_group_id}-${o.option_id}`}>
                              {o.name}
                              {o.quantity > 1 && ` ×${o.quantity}`}{" "}
                              <span className="muted">{formatDelta(o.price_delta)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    <div className="line__side">
                      <span className="line__total">
                        {priced ? formatWon(priced.line_total) : "—"}
                      </span>
                      <Stepper
                        size="sm"
                        label={name}
                        value={line.quantity}
                        disabled={locked}
                        onChange={(q) => {
                          setCart((prev) => changeQuantity(prev, line.key, q));
                          setSubmit({ status: "idle" });
                        }}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <footer className="cart__footer">
          <label className="memo">
            <span className="memo__label">요청사항</span>
            <input
              className="memo__input"
              value={memo}
              maxLength={200}
              disabled={locked}
              placeholder="예: 덜 맵게, 문 앞에 두기"
              onChange={(event) => setMemo(event.target.value)}
            />
          </label>
          {quote.status === "error" && <Notice tone="error">{errorMessage(quote.error)}</Notice>}
          {submit.status === "error" &&
            (submit.error instanceof NetworkError ? (
              <Notice tone="warn">
                연결이 끊겨 주문이 저장됐는지 확인하지 못했어요. 그대로 다시 누르면 같은 주문으로
                확인해요(두 번 저장되지 않아요).
              </Notice>
            ) : (
              <Notice tone="error">{errorMessage(submit.error)}</Notice>
            ))}
          <div className="cart__sum">
            <span>합계</span>
            <span className="cart__sum-value" aria-live="polite">
              {shownQuote ? formatWon(shownQuote.total) : "0원"}
              {quote.status === "loading" && <span className="muted"> 계산 중</span>}
            </span>
          </div>
          <button
            type="button"
            className="btn btn--primary btn--xl"
            disabled={!canSubmit}
            onClick={placeOrder}
          >
            {submit.status === "sending" ? "접수하는 중…" : "주문 접수"}
          </button>
        </footer>
      </aside>

      {optionFor && (
        <OptionSheet
          menuItemId={optionFor.id}
          onClose={() => setOptionFor(null)}
          onAdd={(options, quantity) => {
            add(optionFor, options, quantity);
            setOptionFor(null);
          }}
        />
      )}
    </div>
  );
}
