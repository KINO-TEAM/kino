import { ActionButton } from "@seed-design/react";
import { useEffect, useState } from "react";
import { ApiError } from "../shared/api/client";
import { useApi } from "../shared/api/context";
import type { MenuGroup, MenuItem, Order, OrderItemInput, OrderPatch } from "../shared/api/types";
import { formatWon } from "../shared/format";
import { errorMessage, Notice, Stepper } from "../shared/ui";
import { lineKey } from "./cart";
import { MenuBoard } from "./MenuBoard";
import { OptionSheet } from "./OptionSheet";
import { useQuote } from "./useQuote";
import "./order-editor.css";

function linesOf(order: Order): OrderItemInput[] {
  return order.items.map((i) => ({
    menu_item_id: i.menu_item_id ?? "",
    quantity: i.quantity,
    options: i.selected_options.map((o) => ({
      option_id: o.option_id ?? "",
      quantity: o.quantity,
    })),
  }));
}

export function OrderEditor({
  order,
  cancel,
  finish,
}: {
  order: Order;
  cancel: () => void;
  finish: (order: Order | null) => void;
}) {
  const api = useApi();
  const [original] = useState(() => linesOf(order));
  const [lines, setLines] = useState(original);
  const [notes, setNotes] = useState({
    memo: order.memo ?? "",
    store_request: order.store_request ?? "",
    rider_request: order.rider_request ?? "",
    utensils_needed: order.utensils_needed,
  });
  const [menu, setMenu] = useState<MenuItem[]>([]);
  const [menuError, setMenuError] = useState("");
  const [groups, setGroups] = useState<MenuGroup[]>([]);
  const [options, setOptions] = useState<{ id: string; index?: number } | null>(null);
  const [stage, setStage] = useState<"edit" | "confirm" | "saving" | "reload">("edit");
  const [problem, setProblem] = useState("");
  useEffect(() => {
    let live = true;
    Promise.all([api.listMenuItems(), api.listMenuGroups()]).then(
      ([items, categories]) => {
        if (live) {
          setMenu(items);
          setGroups(categories);
        }
      },
      (e) => {
        if (live) setMenuError(errorMessage(e));
      },
    );
    return () => {
      live = false;
    };
  }, [api]);
  const changed = JSON.stringify(lines) !== JSON.stringify(original);
  const dirty =
    changed ||
    notes.memo !== (order.memo ?? "") ||
    notes.store_request !== (order.store_request ?? "") ||
    notes.rider_request !== (order.rider_request ?? "") ||
    notes.utensils_needed !== order.utensils_needed;
  const quote = useQuote(
    changed && lines.length
      ? {
          items: lines,
          adjustments: order.adjustments.map((a) => ({ ...a, amount: a.amount.amount })),
        }
      : null,
  );
  const pricing = changed ? (quote.status === "ok" ? quote.quote : null) : order;
  const paidConflict =
    pricing && order.payment_status === "paid" && pricing.total.amount !== order.total.amount;
  const locked = stage !== "edit";
  function change(next: OrderItemInput[]) {
    setLines(next);
    setProblem("");
  }
  async function save() {
    if (stage !== "confirm" || !pricing || paidConflict || !dirty) return;
    setStage("saving");
    const patch: OrderPatch = {
      ...notes,
      ...(changed ? { items: lines, expected_total: pricing.total.amount } : {}),
    };
    try {
      await api.updateOrder(order.id, order.version, patch);
    } catch (e) {
      if (e instanceof ApiError && e.problem.status < 500) {
        setProblem(errorMessage(e));
        setStage(
          e.problem.status === 412 || e.problem.code === "QUOTE_CHANGED" ? "reload" : "edit",
        );
      } else {
        setProblem("저장 결과를 확인할 수 없어요. 주문을 다시 조회해 주세요.");
        setStage("reload");
      }
      return;
    }
    try {
      const fresh = await api.getOrder(order.id);
      finish(fresh);
    } catch {
      setProblem("수정은 저장됐어요. 최신 주문을 다시 조회해 주세요.");
      setStage("reload");
    }
  }
  return (
    <div className="order-edit">
      {menuError ? (
        <Notice tone="error">{menuError}</Notice>
      ) : (
        <MenuBoard
          items={menu}
          groups={groups}
          locked={locked}
          pick={(m) => {
            if (m.option_group_ids.length) setOptions({ id: m.id });
            else change([...lines, { menu_item_id: m.id, quantity: 1 }]);
          }}
        />
      )}
      <div className="edit-ticket">
        <h3>{order.order_no}번 주문 메뉴</h3>
        {lines.map((line, index) => {
          const item = menu.find((m) => m.id === line.menu_item_id);
          const priced = pricing?.items[index];
          const name = priced?.name ?? item?.name ?? order.items[index]?.name ?? "메뉴";
          return (
            <div key={index} className="edit-line">
              <div>
                <b>{name}</b>
                <strong>{priced && formatWon(priced.line_total)}</strong>
              </div>
              {priced?.selected_options.length ? (
                <p>
                  {priced.selected_options
                    .map((o) => o.name + (o.quantity > 1 ? " ×" + o.quantity : ""))
                    .join(" · ")}
                </p>
              ) : null}
              <div>
                <Stepper
                  value={line.quantity}
                  label={name}
                  min={1}
                  disabled={locked}
                  onChange={(quantity) =>
                    change(lines.map((v, i) => (i === index ? { ...v, quantity } : v)))
                  }
                />
                {!locked && (
                  <span>
                    {!!item?.option_group_ids.length && (
                      <ActionButton
                        variant="neutralWeak"
                        size="medium"
                        onClick={() => setOptions({ id: item.id, index })}
                      >
                        옵션 변경
                      </ActionButton>
                    )}
                    <ActionButton
                      size="medium"
                      variant="neutralWeak"
                      onClick={() => change(lines.filter((_, i) => i !== index))}
                    >
                      삭제
                    </ActionButton>
                  </span>
                )}
              </div>
            </div>
          );
        })}
        {!lines.length && <p>메뉴를 한 개 이상 추가해 주세요.</p>}
        <h3>요청사항</h3>
        {(["store_request", "rider_request", "memo"] as const).map((k) =>
          k === "rider_request" && order.fulfillment_type !== "delivery" ? null : (
            <label key={k}>
              {{ store_request: "가게 요청", rider_request: "배달 요청", memo: "주문 메모" }[k]}
              <textarea
                rows={2}
                value={notes[k]}
                disabled={locked}
                maxLength={k === "memo" ? 200 : 500}
                onChange={(e) => {
                  setProblem("");
                  setNotes({ ...notes, [k]: e.target.value });
                }}
              />
            </label>
          ),
        )}
        <label className="edit-utensils">
          <input
            type="checkbox"
            checked={notes.utensils_needed}
            disabled={locked}
            onChange={(e) => setNotes({ ...notes, utensils_needed: e.target.checked })}
          />
          수저 필요
        </label>
        <p>
          연습 주문만 수정합니다. 메뉴 변경 시 현재 가격으로 다시 계산하고 기존 할인과 추가 비용은
          유지합니다.
        </p>
      </div>
      <footer>
        {stage === "confirm" && <p>변경할 메뉴와 요청사항을 확인한 뒤 저장해 주세요.</p>}
        {problem && <Notice tone="error">{problem}</Notice>}
        {quote.status === "error" && <Notice tone="error">{errorMessage(quote.error)}</Notice>}
        {paidConflict && (
          <Notice tone="warn">이미 수금한 주문은 합계가 달라지면 저장할 수 없어요.</Notice>
        )}
        <div>
          <strong className="num">
            기존 {formatWon(order.total)} →{" "}
            {pricing ? formatWon(pricing.total) : quote.status === "loading" ? "견적 확인 중" : "—"}
          </strong>
          {stage === "reload" ? (
            <ActionButton variant="brandSolid" size="medium" onClick={() => finish(null)}>
              주문 다시 조회
            </ActionButton>
          ) : (
            <span>
              <ActionButton
                size="medium"
                variant="neutralWeak"
                disabled={stage === "saving"}
                onClick={() => (locked ? setStage("edit") : cancel())}
              >
                {locked ? "다시 수정" : "수정 취소"}
              </ActionButton>
              <ActionButton
                size="medium"
                variant="brandSolid"
                disabled={
                  !dirty || !pricing || !!paidConflict || stage === "saving" || !lines.length
                }
                onClick={() => {
                  if (locked) void save();
                  else setStage("confirm");
                }}
              >
                {stage === "saving" ? "저장 중…" : locked ? "변경 저장" : "변경 확인"}
              </ActionButton>
            </span>
          )}
        </div>
      </footer>
      {options && (
        <OptionSheet
          menuItemId={options.id}
          catalog={menu}
          initial={
            options.index === undefined
              ? undefined
              : { quantity: 1, options: lines[options.index]?.options }
          }
          onClose={() => setOptions(null)}
          onAdd={(picks, quantity, item) => {
            const next = { menu_item_id: item.id, quantity, options: picks };
            change(
              options.index === undefined
                ? [...lines, next]
                : lines.flatMap((v, i): OrderItemInput[] => {
                    if (i !== options.index) return [v];
                    if (v.quantity === 1) return [next];
                    if (
                      lineKey(v.menu_item_id, v.options ?? []) ===
                      lineKey(next.menu_item_id, next.options)
                    )
                      return [v];
                    return [{ ...v, quantity: v.quantity - 1 }, next];
                  }),
            );
            setOptions(null);
          }}
        />
      )}
    </div>
  );
}
