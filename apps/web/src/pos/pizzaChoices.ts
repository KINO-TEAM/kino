import type { MenuItem, MenuItemDetail, OptionGroup, Uuid } from "../shared/api/types";
import type { PizzaSets } from "../shared/practice";
import { SIZE_ORDER } from "./board";

export type Picks = Record<Uuid, number>;
export type Choice = { item: MenuItemDetail; flavorId?: Uuid };

// 피자뉴스 연습 데이터에 등록한 ID만 연결한다. 일반 메뉴와 운영 API에서는 추정하지 않는다.
export async function pizzaChoices(
  current: MenuItemDetail,
  catalog: MenuItem[],
  picks: Picks,
  load: (id: Uuid) => Promise<MenuItemDetail>,
  links: PizzaSets | undefined,
): Promise<Choice[]> {
  if (!links || current.sale_status !== "on_sale") return [];
  const size = SIZE_ORDER.find(
    (s) =>
      links.sizes[s].setIds.includes(current.id) || links.flavors.some((f) => f[s] === current.id),
  );
  if (!size) return [];
  const { setIds, toppingGroupId } = links.sizes[size];
  const fromSet = setIds.includes(current.id);
  const flavor = links.flavors.find((f) => (fromSet ? picks[f.optionId] : f[size] === current.id));
  if (!flavor) return [];
  const available = (item: MenuItem) =>
    item.sale_status === "on_sale" && item.option_group_ids.includes(toppingGroupId);
  if (!catalog.some((m) => m.id === flavor[size] && available(m))) return [];
  const pizza = fromSet ? await load(flavor[size]) : current;
  if (!available(pizza)) return [];
  const candidates = catalog.filter(
    (m) =>
      setIds.includes(m.id) && available(m) && m.option_group_ids.includes(links.flavorGroupId),
  );
  const details = await Promise.all(
    candidates.map((m) => (m.id === current.id ? current : load(m.id))),
  );
  const choices: Choice[] = [{ item: pizza }];
  for (const item of details) {
    const group = item.option_groups.find((g) => g.id === links.flavorGroupId);
    if (
      available(item) &&
      group?.min_select === 1 &&
      group.max_select === 1 &&
      group.options.some((o) => o.id === flavor.optionId && o.sale_status === "on_sale")
    ) {
      choices.push({ item, flavorId: flavor.optionId });
    }
  }
  return choices.length > 1 && choices.some((c) => c.item.id === current.id) ? choices : [];
}

export function optionsFor({ item, flavorId }: Choice, previous: Picks): Picks {
  const next: Picks = {};
  for (const group of item.option_groups) {
    if (flavorId && group.options.some((o) => o.id === flavorId)) {
      next[flavorId] = 1;
      continue;
    }
    for (const o of group.options) {
      if (previous[o.id] && o.sale_status === "on_sale") next[o.id] = previous[o.id]!;
    }
  }
  return next;
}

// 화면 정렬에만 쓰며 세트 연결이나 선택값에 영향을 주지 않는다.
export function optionRank(group: OptionGroup, flavorGroupId?: Uuid) {
  if (group.id === flavorGroupId || group.price_rule === "max") return 0;
  if (/도우|엣지/.test(group.name)) return 1;
  return group.min_select ? 2 : 3;
}
