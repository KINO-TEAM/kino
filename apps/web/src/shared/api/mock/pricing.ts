// Mock 서버 전용. 계약 2-1절의 옵션 검사·금액 규칙을 흉내 낸다.
// 화면 코드는 이 파일을 import하지 않는다(화면은 서버 응답만 보여 준다).
// 정본 규칙은 packages/business-core의 orders/domain/pricing.py이고, 실제 API가 붙으면 이 파일은 지운다.

import type {
  MenuItem,
  Money,
  OptionGroup,
  OrderItemInput,
  OrderQuoteItem,
  SelectedOption,
} from "../types";

export class MockProblem extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly title: string,
    readonly detail: string,
    readonly errors?: Record<string, string | null>[],
  ) {
    super(detail);
  }
}

export const won = (amount: number): Money => ({ amount, currency: "KRW" });

export interface Catalog {
  menuItems: Map<string, MenuItem>;
  optionGroups: Map<string, OptionGroup>;
}

function invalid(detail: string, error: Record<string, string | null>): MockProblem {
  return new MockProblem(422, "OPTION_SELECTION_INVALID", "옵션을 다시 골라 주세요", detail, [
    error,
  ]);
}

export function priceLine(catalog: Catalog, input: OrderItemInput): OrderQuoteItem {
  const menu = catalog.menuItems.get(input.menu_item_id);
  if (!menu) {
    throw new MockProblem(
      422,
      "MENU_ITEM_NOT_FOUND",
      "없는 메뉴가 있어요",
      "주문에 없는 메뉴가 들어 있어요. 메뉴를 다시 불러와 주세요.",
      [{ menu_item_id: input.menu_item_id }],
    );
  }
  if (menu.sale_status === "sold_out") {
    throw new MockProblem(
      409,
      "MENU_ITEM_SOLD_OUT",
      "품절된 메뉴가 있어요",
      `${menu.name}은(는) 지금 품절이에요.`,
      [{ menu_item_id: menu.id }],
    );
  }

  const selections = input.options ?? [];
  const seen = new Set<string>();
  const groups = menu.option_group_ids.map((id) => catalog.optionGroups.get(id)!);
  const chosen = new Map<string, SelectedOption[]>();

  for (const selection of selections) {
    const quantity = selection.quantity ?? 1;
    const group = groups.find((g) => g.options.some((o) => o.id === selection.option_id));
    const base = { menu_item_id: menu.id, option_id: selection.option_id };
    if (!group) {
      throw invalid("이 메뉴에 고를 수 없는 옵션이 있어요.", { ...base, option_group_id: null });
    }
    const option = group.options.find((o) => o.id === selection.option_id)!;
    const where = { ...base, option_group_id: group.id };
    if (seen.has(option.id)) {
      throw invalid(`'${option.name}'이(가) 두 번 들어 있어요.`, where);
    }
    seen.add(option.id);
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > option.max_quantity) {
      throw invalid(`'${option.name}'은(는) ${option.max_quantity}개까지 고를 수 있어요.`, where);
    }
    if (option.sale_status === "sold_out") {
      throw new MockProblem(
        409,
        "OPTION_SOLD_OUT",
        "품절된 옵션이 있어요",
        `'${option.name}'은(는) 지금 품절이에요.`,
        [where],
      );
    }
    const list = chosen.get(group.id) ?? [];
    list.push({
      option_group_id: group.id,
      option_group_name: group.name,
      price_rule: group.price_rule,
      option_id: option.id,
      name: option.name,
      price_delta: option.price_delta,
      quantity,
    });
    chosen.set(group.id, list);
  }

  let unit = menu.price.amount;
  const selected: SelectedOption[] = [];
  for (const group of groups) {
    const picked = chosen.get(group.id) ?? [];
    const count = picked.reduce((sum, o) => sum + o.quantity, 0);
    if (count < group.min_select || count > group.max_select) {
      const need =
        group.min_select === group.max_select
          ? `${group.min_select}개를`
          : count < group.min_select
            ? `${group.min_select}개 이상`
            : `${group.max_select}개까지`;
      throw invalid(`'${group.name}'에서 ${need} 골라 주세요.`, {
        menu_item_id: menu.id,
        option_group_id: group.id,
      });
    }
    picked.sort(
      (a, b) =>
        group.options.findIndex((o) => o.id === a.option_id) -
        group.options.findIndex((o) => o.id === b.option_id),
    );
    if (picked.length > 0) {
      unit +=
        group.price_rule === "max"
          ? Math.max(...picked.map((o) => o.price_delta.amount))
          : picked.reduce((sum, o) => sum + o.price_delta.amount * o.quantity, 0);
    }
    selected.push(...picked);
  }

  return {
    menu_item_id: menu.id,
    name: menu.name,
    selected_options: selected,
    unit_price: won(unit),
    quantity: input.quantity,
    line_total: won(unit * input.quantity),
  };
}
