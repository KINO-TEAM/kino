import { ActionButton } from "@seed-design/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useApi } from "../shared/api/context";
import { useSettings } from "../shared/settings";
import { useGridFit } from "../shared/useFit";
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

const TEXT_SCALE = { normal: 1, large: 1.15, xlarge: 1.3 } as const;

export function OrderScreen({ onOrderPlaced }: { onOrderPlaced: () => void }) {
  const api = useApi();
  const [settings] = useSettings();
  const scale = TEXT_SCALE[settings.textSize];
  const tilesRef = useRef<HTMLDivElement>(null);
  const fit = useGridFit(tilesRef, {
    maxCols: settings.tileCols,
    minTileWidth: Math.round(156 * scale),
    tileHeight: Math.round(88 * scale),
    gap: 8,
  });
  const pageSize = fit.cols * fit.rows;
  const [menu, setMenu] = useState<Menu | null>(null);
  const [menuError, setMenuError] = useState<unknown>(null);
  const [reload, setReload] = useState(0);
  const [groupId, setGroupId] = useState<string | null>(null);
  const [pageIndex, setPageIndex] = useState(0);
  const [optionFor, setOptionFor] = useState<MenuItem | null>(null);
  const [cart, setCart] = useState<CartLine[]>([]);
  const [memo, setMemo] = useState("");
  const [submit, setSubmit] = useState<Submit>({ status: "idle" });
  // 같은 주문서를 다시 보내면(연결 끊김 뒤 재시도) 같은 멱등 키를 쓴다.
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
  const groupItems = useMemo(
    () =>
      menu?.items.filter(
        (m) =>
          (m.menu_group_id ?? NO_GROUP) === groupId &&
          !(settings.hideSoldOut && m.sale_status === "sold_out"),
      ) ?? [],
    [menu, groupId, settings.hideSoldOut],
  );
  const pageCount = Math.max(1, Math.ceil(groupItems.length / pageSize));
  const page = Math.min(pageIndex, pageCount - 1);
  const tiles = groupItems.slice(page * pageSize, (page + 1) * pageSize);
  const ungrouped = menu?.items.some((m) => m.menu_group_id === null) ?? false;

  // 접수 중에는 주문서를 잠근다. 보낸 내용과 화면이 어긋나지 않게(성공하면 주문서를 비우므로).
  const locked = submit.status === "sending";

  function selectGroup(id: string) {
    setGroupId(id);
    setPageIndex(0);
  }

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
  const lineCount = cart.reduce((sum, l) => sum + l.quantity, 0);

  return (
    <div className="pos">
      <section className="board" aria-label="메뉴">
        {menuError ? (
          <div className="pad">
            <Notice
              tone="error"
              action={
                <ActionButton
                  variant="neutralWeak"
                  size="small"
                  onClick={() => setReload((n) => n + 1)}
                >
                  다시 불러오기
                </ActionButton>
              }
            >
              메뉴를 불러오지 못했어요. {errorMessage(menuError)}
            </Notice>
          </div>
        ) : !menu ? (
          <p className="muted pad">메뉴를 불러오고 있어요…</p>
        ) : (
          <>
            <nav className="cats" aria-label="메뉴 그룹">
              {menu.groups.map((g) => (
                <button
                  key={g.id}
                  type="button"
                  className="cat"
                  aria-pressed={g.id === groupId}
                  onClick={() => selectGroup(g.id)}
                >
                  {g.name}
                </button>
              ))}
              {ungrouped && (
                <button
                  type="button"
                  className="cat"
                  aria-pressed={groupId === NO_GROUP}
                  onClick={() => selectGroup(NO_GROUP)}
                >
                  기타
                </button>
              )}
            </nav>
            <div
              className="tiles"
              ref={tilesRef}
              style={{
                gridTemplateColumns: `repeat(${fit.cols}, minmax(0, 1fr))`,
                gridAutoRows: `${Math.round(88 * scale)}px`,
              }}
            >
              {tiles.length === 0 && <p className="muted pad">이 그룹에는 아직 메뉴가 없어요.</p>}
              {tiles.map((item) => {
                const soldOut = item.sale_status === "sold_out";
                const hasOptions = item.option_group_ids.length > 0;
                return (
                  <button
                    key={item.id}
                    type="button"
                    className="tile"
                    data-sold-out={soldOut || undefined}
                    disabled={soldOut || locked}
                    onClick={() => pick(item)}
                  >
                    <span className="tile__name">{item.name}</span>
                    <span className="tile__foot">
                      <span className="tile__mark">
                        {soldOut ? "품절" : hasOptions ? "옵션" : ""}
                      </span>
                      <span className="tile__price">{formatWon(item.price)}</span>
                    </span>
                  </button>
                );
              })}
            </div>
            <footer className="pager">
              <span className="pager__info">{groupItems.length}개 메뉴</span>
              <span className="pager__ctl">
                <button
                  type="button"
                  className="pager__btn"
                  aria-label="이전 메뉴 페이지"
                  disabled={page === 0}
                  onClick={() => setPageIndex(page - 1)}
                >
                  <Icon name="left" />
                </button>
                <span className="pager__num" aria-live="polite">
                  {page + 1} / {pageCount}
                </span>
                <button
                  type="button"
                  className="pager__btn"
                  aria-label="다음 메뉴 페이지"
                  disabled={page >= pageCount - 1}
                  onClick={() => setPageIndex(page + 1)}
                >
                  <Icon name="right" />
                </button>
              </span>
            </footer>
          </>
        )}
      </section>

      <aside className="ticket" aria-label="현재 주문">
        <header className="ticket__head">
          <h2 className="ticket__title">
            주문서{lineCount > 0 && <span className="ticket__count">{lineCount}개</span>}
          </h2>
          {cart.length > 0 && (
            <ActionButton
              variant="ghost"
              size="small"
              disabled={locked}
              onClick={() => {
                setCart([]);
                setSubmit({ status: "idle" });
              }}
            >
              모두 비우기
            </ActionButton>
          )}
        </header>

        <div className="ticket__lines">
          {submit.status === "done" && cart.length === 0 && (
            <div className="pad-sm">
              <Notice tone="done">주문을 접수했어요 · {formatWon(submit.order.total)}</Notice>
            </div>
          )}
          {cart.length === 0 ? (
            <p className="muted pad">메뉴를 누르면 여기에 담겨요.</p>
          ) : (
            <ul className="lines">
              {cart.map((line, index) => {
                const priced = shownQuote?.items[index];
                const name =
                  priced?.name ?? menu?.items.find((m) => m.id === line.menu_item_id)?.name ?? "";
                return (
                  <li key={line.key} className="line">
                    <span className="line__name">{name}</span>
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
                    <span className="line__total num">
                      {priced ? formatWon(priced.line_total) : "—"}
                    </span>
                    {priced && priced.selected_options.length > 0 && (
                      <ul className="line__opts">
                        {priced.selected_options.map((o) => (
                          <li key={`${o.option_group_id}-${o.option_id}`}>
                            <span>
                              ㄴ {o.name}
                              {o.quantity > 1 && ` ×${o.quantity}`}
                            </span>
                            <span className="num">{formatDelta(o.price_delta)}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <footer className="ticket__foot">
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
          <div className="ticket__sum">
            <span>합계</span>
            <span className="ticket__sum-value num" aria-live="polite">
              {shownQuote ? formatWon(shownQuote.total) : "0원"}
            </span>
          </div>
          <ActionButton
            variant="brandSolid"
            size="large"
            className="ticket__submit"
            disabled={!canSubmit}
            onClick={placeOrder}
          >
            {submit.status === "sending" ? "접수하는 중…" : "주문 접수"}
          </ActionButton>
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
