import {
  ActionButton,
  BadgeLabel,
  BadgeRoot,
  DialogBackdrop,
  DialogBody,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogPositioner,
  DialogRoot,
  DialogTitle,
} from "@seed-design/react";
import { useEffect, useMemo, useState } from "react";
import { ApiError } from "../shared/api/client";
import { useApi } from "../shared/api/context";
import type { MenuItemDetail, OptionGroup, SelectedOptionInput, Uuid } from "../shared/api/types";
import { formatDelta, formatWon } from "../shared/format";
import { errorMessage, Icon, Notice, Stepper } from "../shared/ui";
import { useQuote } from "./useQuote";

type Picks = Record<Uuid, number>; // option_id → 수량

function groupCount(group: OptionGroup, picks: Picks): number {
  return group.options.reduce((sum, o) => sum + (picks[o.id] ?? 0), 0);
}

function ruleText(group: OptionGroup): string {
  if (group.min_select === group.max_select) return `${group.max_select}개 선택`;
  if (group.min_select === 0) return `최대 ${group.max_select}개`;
  return `${group.min_select}~${group.max_select}개`;
}

export function OptionSheet({
  menuItemId,
  initial,
  onClose,
  onAdd,
}: {
  menuItemId: Uuid;
  initial?: { options?: SelectedOptionInput[]; quantity: number };
  onClose: () => void;
  onAdd: (options: SelectedOptionInput[], quantity: number) => void;
}) {
  const api = useApi();
  const [menu, setMenu] = useState<MenuItemDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [picks, setPicks] = useState<Picks>(() =>
    Object.fromEntries((initial?.options ?? []).map((o) => [o.option_id, o.quantity ?? 1])),
  );
  const [quantity, setQuantity] = useState(initial?.quantity ?? 1);

  useEffect(() => {
    let current = true;
    api.getMenuItem(menuItemId).then(
      (detail) => current && setMenu(detail),
      (error: unknown) => current && setLoadError(error),
    );
    return () => {
      current = false;
    };
  }, [api, menuItemId]);

  const options: SelectedOptionInput[] = useMemo(
    () =>
      Object.entries(picks)
        .filter(([, q]) => q > 0)
        .map(([option_id, q]) => ({ option_id, quantity: q })),
    [picks],
  );
  const request = useMemo(
    () => (menu ? { items: [{ menu_item_id: menu.id, quantity, options }] } : null),
    [menu, quantity, options],
  );
  const quote = useQuote(request);

  function tap(group: OptionGroup, optionId: Uuid) {
    setPicks((prev) => {
      const selected = (prev[optionId] ?? 0) > 0;
      if (group.max_select === 1) {
        const next = { ...prev };
        for (const o of group.options) delete next[o.id];
        if (!selected || group.min_select === 1) next[optionId] = 1;
        return next;
      }
      if (selected) {
        const next = { ...prev };
        delete next[optionId];
        return next;
      }
      if (groupCount(group, prev) >= group.max_select) return prev;
      return { ...prev, [optionId]: 1 };
    });
  }

  function setOptionQuantity(optionId: Uuid, value: number) {
    setPicks((prev) => {
      const next = { ...prev };
      if (value <= 0) delete next[optionId];
      else next[optionId] = value;
      return next;
    });
  }

  const line = quote.status === "ok" ? quote.quote.items[0] : undefined;
  const hint =
    quote.status === "error" &&
    quote.error instanceof ApiError &&
    quote.error.problem.code === "OPTION_SELECTION_INVALID";

  return (
    <DialogRoot open onOpenChange={(open) => !open && onClose()}>
      <DialogBackdrop />
      <DialogPositioner>
        <DialogContent className="sheet" aria-labelledby="option-sheet-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="option-sheet-title" className="sheet__title">
              {menu?.name ?? "메뉴 불러오는 중"}
              {menu && <span className="sheet__price num">{formatWon(menu.price)}</span>}
            </DialogTitle>
            <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}>
              <Icon name="close" size={24} />
            </button>
          </DialogHeader>

          <DialogBody className="sheet__body">
            {loadError ? (
              <Notice tone="error">{errorMessage(loadError)}</Notice>
            ) : !menu ? (
              <p className="muted">옵션을 불러오고 있어요…</p>
            ) : (
              // 바쁜 매장에서 빠뜨리지 않게 필수 그룹을 먼저 보여 준다(서버 순서는 그대로 두고 표시만).
              [...menu.option_groups]
                .sort((a, b) => Number(b.min_select > 0) - Number(a.min_select > 0))
                .map((group) => {
                  const count = groupCount(group, picks);
                  const full = count >= group.max_select;
                  return (
                    <section key={group.id} className="opt-group" aria-label={group.name}>
                      <div className="opt-group__head">
                        <h3 className="opt-group__name">{group.name}</h3>
                        <BadgeRoot
                          size="medium"
                          variant="weak"
                          tone={group.min_select > 0 ? "brand" : "neutral"}
                        >
                          <BadgeLabel>{group.min_select > 0 ? "필수" : "선택"}</BadgeLabel>
                        </BadgeRoot>
                        <span className="opt-group__rule">
                          {ruleText(group)}
                          {group.price_rule === "max" && " · 비싼 쪽 가격 기준"}
                        </span>
                        <span className="opt-group__count">
                          {count}/{group.max_select}
                        </span>
                      </div>
                      <div className="opt-grid">
                        {group.options.map((option) => {
                          const picked = picks[option.id] ?? 0;
                          const soldOut = option.sale_status === "sold_out";
                          const multi = option.max_quantity > 1 && picked > 0;
                          return (
                            <div
                              key={option.id}
                              className={`opt ${picked ? "opt--on" : ""} ${soldOut ? "opt--off" : ""}`}
                            >
                              <button
                                type="button"
                                className="opt__btn"
                                aria-pressed={picked > 0}
                                disabled={soldOut || (!picked && full && group.max_select > 1)}
                                onClick={() => tap(group, option.id)}
                              >
                                <span className="opt__check" aria-hidden="true">
                                  {picked > 0 && <Icon name="check" size={16} />}
                                </span>
                                <span className="opt__name">{option.name}</span>
                                <span className="opt__delta">
                                  {soldOut ? "품절" : formatDelta(option.price_delta)}
                                </span>
                              </button>
                              {multi && (
                                <Stepper
                                  size="sm"
                                  label={option.name}
                                  value={picked}
                                  max={Math.min(
                                    option.max_quantity,
                                    picked + group.max_select - count,
                                  )}
                                  onChange={(v) => setOptionQuantity(option.id, v)}
                                />
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </section>
                  );
                })
            )}
          </DialogBody>

          <DialogFooter className="sheet__footer">
            <div className="sheet__status">
              {quote.status === "error" &&
                (hint ? (
                  <Notice tone="warn">{errorMessage(quote.error)}</Notice>
                ) : (
                  <Notice tone="error">{errorMessage(quote.error)}</Notice>
                ))}
            </div>
            <Stepper label="메뉴" min={1} value={quantity} onChange={setQuantity} />
            <ActionButton
              variant="brandSolid"
              size="large"
              className="sheet__add"
              disabled={!line}
              onClick={() => onAdd(options, quantity)}
            >
              {line
                ? `${formatWon(line.line_total)} ${initial ? "적용" : "담기"}`
                : quote.status === "loading"
                  ? "계산 중…"
                  : "담기"}
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
