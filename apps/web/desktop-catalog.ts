// 연습 범위는 합성 POS에 실제로 등장하는 메뉴 및 옵션 조합으로 한정한다.
import seed from "../../fixtures/seed/pizzanews-menu.json";
import shift from "../../fixtures/mvp/shift.json";
import { priceLine, type Catalog } from "./src/shared/api/mock/pricing";
const stamp = { version: 1, created_at: shift.as_of, updated_at: shift.as_of };
const catalog: Catalog = {
  menuItems: new Map(
    seed.menu_items.map((item) => [item.id, { ...item, ...stamp }]),
  ) as Catalog["menuItems"],
  optionGroups: new Map(
    seed.option_groups.map((group) => [group.id, { ...group, ...stamp }]),
  ) as Catalog["optionGroups"],
};
export const choices = Object.values(shift.pos).flatMap((order) => {
  const input = order.request.items[0]!;
  const variants = [input.options];
  if ("extra_cheese" in order.recipe_counts)
    variants.push(
      input.options.filter((o) => o.option_id !== "66ccda7f-827b-550e-a100-7a4150625744"),
    );
  return variants.flatMap((options, index) =>
    [1, 2].map((quantity) => {
      const quote = priceLine(catalog, { ...input, options, quantity });
      return {
        source: order.id,
        key: order.id + "-" + index + "-" + quantity,
        quantity,
        menu: quote.name,
        options: quote.selected_options.map((o) => o.name),
        total: quote.line_total.amount,
      };
    }),
  );
});
