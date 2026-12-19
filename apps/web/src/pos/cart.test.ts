import { it, expect } from "vitest";
import { mergeOrderItems, sameOrderItems } from "./cart";

const pizza = {
  menu_item_id: "pizza",
  quantity: 1,
  options: [{ option_id: "pan" }, { option_id: "cheese", quantity: 2 }],
};
const drink = { menu_item_id: "drink", quantity: 1 };

it("순서가 다른 같은 구성끼리 합치고 옵션 수량이 다른 줄은 유지한다", () => {
  const extra = { ...pizza, options: [{ option_id: "pan" }, { option_id: "cheese" }] };
  const items = [pizza, extra, drink, { ...pizza, options: [...pizza.options].reverse() }];
  const merged = mergeOrderItems(items);
  expect(merged).toEqual([{ ...pizza, quantity: 2 }, extra, drink]);
  expect(pizza.quantity).toBe(1);
  expect(sameOrderItems(items, [...merged].reverse())).toBe(true);
  expect(sameOrderItems(items, [pizza, pizza, drink, pizza])).toBe(false);
});
it("합쳐도 한 줄에 99개를 넘기거나 수량을 잃지 않는다", () => {
  const items = [
    { ...pizza, quantity: 98 },
    { ...pizza, quantity: 4 },
  ];
  const merged = mergeOrderItems(items);
  expect(merged.map((i) => i.quantity)).toEqual([99, 3]);
  expect(sameOrderItems(items, merged)).toBe(true);
});
