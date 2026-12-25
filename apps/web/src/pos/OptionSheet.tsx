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
import { useContext, useEffect, useMemo, useState } from "react";
import { ApiError } from "../shared/api/client";
import { useApi } from "../shared/api/context";
import { PizzaSetLinks, usePractice } from "../shared/practice";
import type {
  MenuItem,
  MenuItemDetail,
  OptionGroup,
  SelectedOptionInput,
  Uuid,
} from "../shared/api/types";
import { formatDelta, formatWon } from "../shared/format";
import { errorMessage, Icon, Notice, Stepper } from "../shared/ui";
import { useQuote } from "./useQuote";

import { optionsFor, pizzaChoices, optionRank, type Picks, type Choice } from "./pizzaChoices";
import { baseName } from "./board";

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
  catalog,
  initial,
  onClose,
  onAdd,
}: {
  menuItemId: Uuid;
  catalog: MenuItem[];
  initial?: { options?: SelectedOptionInput[]; quantity: number };
  onClose: () => void;
  onAdd: (options: SelectedOptionInput[], quantity: number, item: MenuItem) => void;
}) {
  const api = useApi();
  const [menu, setMenu] = useState<MenuItemDetail | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [picks, setPicks] = useState<Picks>(() =>
    Object.fromEntries((initial?.options ?? []).map((o) => [o.option_id, o.quantity ?? 1])),
  );
  const [quantity, setQuantity] = useState(1);

  const [choices, setChoices] = useState<Choice[]>([]);
  const [choiceError, setChoiceError] = useState(false);
  const [initialPicks] = useState(picks);
  const [remembered, setRemembered] = useState<Picks>({});
  const catalogLinks = useContext(PizzaSetLinks);
  const links = usePractice()?.pizzaSets ?? catalogLinks;
  const rank = (group: OptionGroup) => optionRank(group, links?.flavorGroupId);
  useEffect(() => {
    let current = true;
    api.getMenuItem(menuItemId).then(
      async (detail) => {
        if (!current) return;
        // 세트 조회 중 버튼 위치가 달라지지 않게 구성이 정해지면 함께 표시한다.
        try {
          const linked = await pizzaChoices(detail, catalog, initialPicks, api.getMenuItem, links);
          if (current) setChoices(linked);
        } catch {
          if (current) setChoiceError(true);
        }
        if (!current) return;
        setMenu(detail);
      },
      (error: unknown) => current && setLoadError(error),
    );
    return () => {
      current = false;
    };
  }, [api, menuItemId, catalog, initialPicks, links]);
  const selectedChoice = choices.find((c) => c.item.id === menu?.id);
  function selectChoice(choice: Choice) {
    if (!menu || choice.item.id === menu.id) return;
    const history = { ...remembered };
    for (const group of menu.option_groups)
      for (const option of group.options) delete history[option.id];
    Object.assign(history, picks);
    setRemembered(history);
    setMenu(choice.item);
    setPicks(optionsFor(choice, history));
  }
  const [more, setMore] = useState(false);
  const base = choices[0]?.item;

  const extraCount =
    menu?.option_groups
      .filter((g) => rank(g) === 3)
      .reduce((n, g) => n + groupCount(g, picks), 0) ?? 0;
  const options: SelectedOptionInput[] = useMemo(
    () =>
      Object.entries(picks)
        .filter(([, q]) => q > 0)
        .map(([option_id, q]) => ({ option_id, quantity: q })),
    [picks],
  );
  const missing = menu?.option_groups
    .filter((g) => groupCount(g, picks) < g.min_select)
    .sort((a, b) => rank(a) - rank(b))[0];
  const quote = useQuote(
    menu && !missing ? { items: [{ menu_item_id: menu.id, quantity, options }] } : null,
  );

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

  const line = !missing && quote.status === "ok" ? quote.quote.items[0] : undefined;
  const hint =
    quote.status === "error" &&
    quote.error instanceof ApiError &&
    quote.error.problem.code === "OPTION_SELECTION_INVALID";

  return (
    <DialogRoot open onOpenChange={(open) => !open && onClose()}>
      <DialogBackdrop className="option-backdrop" />
      <DialogPositioner className="option-layer">
        <DialogContent className="sheet pizza-options" aria-labelledby="option-sheet-title">
          <DialogHeader className="sheet__header">
            <DialogTitle id="option-sheet-title" className="sheet__title">
              {base?.name ?? menu?.name ?? "메뉴 불러오는 중"}
              {menu && (
                <span className="sheet__price num">
                  {selectedChoice?.flavorId ? menu.name : formatWon(menu.price)}
                </span>
              )}
            </DialogTitle>
            <button type="button" className="icon-btn" aria-label="닫기" onClick={onClose}>
              <Icon name="close" size={24} />
            </button>
          </DialogHeader>

          <DialogBody className="sheet__body">
            {choiceError && (
              <Notice tone="warn">
                세트 연결을 불러오지 못했어요. 세트 분류에서 선택해 주세요.
              </Notice>
            )}
            {base && (
              <section aria-label="단품 · 세트">
                <div className="opt-group__head">
                  <h3 className="opt-group__name">단품 · 세트</h3>
                  <span className="opt-group__rule">기본가 · 맛 추가금</span>
                  {selectedChoice?.flavorId && (
                    <ActionButton
                      type="button"
                      size="medium"
                      variant="neutralWeak"
                      onClick={() => setChoices([])}
                    >
                      피자 맛 변경
                    </ActionButton>
                  )}
                </div>
                <div className="pack-choices">
                  {choices.map((c) => {
                    const delta = c.item.option_groups
                      .flatMap((g) => g.options)
                      .find((o) => o.id === c.flavorId)?.price_delta;
                    return (
                      <button
                        type="button"
                        key={c.item.id}
                        aria-pressed={c.item.id === menu?.id}
                        onClick={() => selectChoice(c)}
                      >
                        <strong>{c.flavorId ? c.item.name : "단품"}</strong>
                        <span>
                          {formatWon(c.item.price)}
                          {delta?.amount ? " " + formatDelta(delta) : ""}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>
            )}
            {loadError ? (
              <Notice tone="error">{errorMessage(loadError)}</Notice>
            ) : !menu ? (
              <p className="muted">옵션을 불러오고 있어요…</p>
            ) : (
              // 바쁜 매장에서 빠뜨리지 않게 필수 그룹을 먼저 보여 준다(서버 순서는 그대로 두고 표시만).
              [...menu.option_groups]
                .filter(
                  (g) =>
                    !(
                      selectedChoice?.flavorId &&
                      g.options.some((o) => o.id === selectedChoice.flavorId)
                    ) &&
                    (more || rank(g) < 3),
                )
                .sort((a, b) => rank(a) - rank(b))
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
                              data-wide={option.name.length > 22 || undefined}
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
                                <span className="opt__name" title={option.name}>
                                  {option.name}
                                </span>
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
            {menu?.option_groups.some((g) => rank(g) === 3) && (
              <button
                type="button"
                className="extra-toggle"
                aria-expanded={more}
                onClick={() => setMore(!more)}
              >
                {more ? "추가 옵션 접기" : "토핑 · 사이드 · 음료 추가"}
                {extraCount > 0 && " (" + extraCount + ")"}
                <Icon name={more ? "left" : "right"} />
              </button>
            )}
          </DialogBody>

          <DialogFooter className="sheet__footer">
            <div className="sheet__status" aria-live="polite">
              {missing && (
                <b>
                  {missing.name} · {missing.min_select - groupCount(missing, picks)}개 더 골라
                  주세요
                </b>
              )}
              {!missing && base && quote.status === "ok" && (
                <b>
                  {baseName(base.name)} · {selectedChoice?.flavorId ? menu?.name : "단품"}
                </b>
              )}
              {!missing &&
                quote.status === "error" &&
                (hint ? (
                  <Notice tone="warn">{errorMessage(quote.error)}</Notice>
                ) : (
                  <Notice tone="error">{errorMessage(quote.error)}</Notice>
                ))}
            </div>
            {initial ? (
              <span>1개만 변경</span>
            ) : (
              <Stepper label="메뉴" min={1} value={quantity} onChange={setQuantity} />
            )}
            <ActionButton
              variant="brandSolid"
              size="large"
              className="sheet__add"
              disabled={!line || !menu}
              onClick={() => menu && onAdd(options, quantity, menu)}
            >
              {line
                ? `${formatWon(line.line_total)} ${initial ? "적용" : "담기"}`
                : !missing && quote.status === "loading"
                  ? "계산 중…"
                  : initial
                    ? "적용"
                    : "담기"}
            </ActionButton>
          </DialogFooter>
        </DialogContent>
      </DialogPositioner>
    </DialogRoot>
  );
}
