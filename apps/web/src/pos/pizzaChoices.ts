import type { MenuItem, MenuItemDetail, OptionGroup, Uuid } from "../shared/api/types";
import { baseName } from "./board";

export type Picks = Record<Uuid, number>;
export type Choice = { item: MenuItemDetail; flavorId?: Uuid };
export const isSet = (item: MenuItem) => /(셋트|세트)$/.test(item.name);
export const isPizza = (item: MenuItem) =>
  /피자\([RLF]\)$/.test(item.name) && baseName(item.name) !== "반반피자";
const flavors = (g: OptionGroup) => /^(셋트|세트)피자 선택$/.test(g.name);
const sizeFrom = (item: MenuItemDetail) =>
  item.option_groups.find((g) => /^[RLF]토핑 추가$/.test(g.name))?.name[0];

// 피자뉴스 연습 메뉴의 이름과 옵션 그룹이 일치할 때만 단축 경로를 연다.
// 실제 주문에는 원래 메뉴와 옵션 ID만 보낸다. 연결을 추측할 수 없으면 기존 분류를 사용한다.
export async function pizzaChoices(
  current: MenuItemDetail,
  catalog: MenuItem[],
  picks: Picks,
  load: (id: Uuid) => Promise<MenuItemDetail>,
): Promise<Choice[]> {
  let pizza = current;
  if (isSet(current)) {
    const flavor = current.option_groups.find(flavors)?.options.find((o) => picks[o.id]);
    if (!flavor) return [];
    const base = catalog.find(
      (m) => m.name === flavor.name + "(" + sizeFrom(current) + ")" && m.sale_status === "on_sale",
    );
    if (!base) return [];
    pizza = await load(base.id);
  }
  if (!isPizza(pizza)) return [];
  const size = sizeFrom(pizza);
  if (!size || !pizza.name.endsWith("(" + size + ")")) return [];
  const topping = pizza.option_groups.find((g) => g.name === size + "토핑 추가")!;
  const candidates = catalog.filter(
    (m) => isSet(m) && m.sale_status === "on_sale" && m.option_group_ids.includes(topping.id),
  );
  const details = await Promise.all(
    candidates.map((m) => (m.id === current.id ? current : load(m.id))),
  );
  const choices: Choice[] = [{ item: pizza }];
  for (const item of details) {
    const group = item.option_groups.find(flavors);
    const flavor = group?.options.find(
      (o) => o.name === pizza.name.slice(0, -3) && o.sale_status === "on_sale",
    );
    if (
      flavor &&
      group?.min_select === 1 &&
      group.max_select === 1 &&
      item.sale_status === "on_sale" &&
      sizeFrom(item) === size
    )
      choices.push({ item, flavorId: flavor.id });
  }
  return choices.length > 1 && choices.some((c) => c.item.id === current.id) ? choices : [];
}
export function optionsFor({ item, flavorId }: Choice, previous: Picks): Picks {
  const next: Picks = {};
  for (const group of item.option_groups) {
    if (flavorId && flavors(group)) {
      next[flavorId] = 1;
      continue;
    }
    const chosen = group.options.filter((o) => previous[o.id] && o.sale_status === "on_sale");
    if (chosen.length) {
      for (const o of chosen) next[o.id] = previous[o.id]!;
    } else if (group.min_select === 1 && group.max_select === 1 && /도우|음료/.test(group.name)) {
      const included = group.options.find(
        (o) => o.sale_status === "on_sale" && o.price_delta.amount === 0,
      );
      if (included) next[included.id] = 1;
    }
  }
  return next;
}
export function optionRank(group: OptionGroup) {
  if (flavors(group) || group.price_rule === "max") return 0;
  if (/도우|엣지/.test(group.name)) return 1;
  return group.min_select ? 2 : 3;
}
