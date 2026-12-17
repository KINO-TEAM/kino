// 장바구니는 "무엇을 몇 개"만 들고 있다. 가격·합계는 서버의 주문 미리 계산(quote)이 정한다.
import type { OrderCreateRequest, SelectedOptionInput, Uuid } from "../shared/api/types";

export interface CartLine {
  key: string;
  menu_item_id: Uuid;
  quantity: number;
  options: SelectedOptionInput[];
}

export function lineKey(menuItemId: Uuid, options: SelectedOptionInput[]): string {
  const sorted = [...options]
    .map((o) => `${o.option_id}x${o.quantity ?? 1}`)
    .sort()
    .join(",");
  return `${menuItemId}|${sorted}`;
}

/** 메뉴·옵션까지 같은 줄이면 수량을 합친다(계약 3절: 화면은 같은 줄을 합쳐 보여 줄 수 있음). */
export function addLine(
  cart: CartLine[],
  menuItemId: Uuid,
  options: SelectedOptionInput[],
  quantity = 1,
): CartLine[] {
  const key = lineKey(menuItemId, options);
  const existing = cart.find((l) => l.key === key);
  if (existing) {
    return cart.map((l) =>
      l.key === key ? { ...l, quantity: Math.min(99, l.quantity + quantity) } : l,
    );
  }
  return [...cart, { key, menu_item_id: menuItemId, quantity, options }];
}

export function changeQuantity(cart: CartLine[], key: string, quantity: number): CartLine[] {
  if (quantity <= 0) return cart.filter((l) => l.key !== key);
  return cart.map((l) => (l.key === key ? { ...l, quantity: Math.min(99, quantity) } : l));
}

export function toRequest(cart: CartLine[], memo: string): OrderCreateRequest {
  const trimmed = memo.trim();
  return {
    items: cart.map((l) => ({
      menu_item_id: l.menu_item_id,
      quantity: l.quantity,
      ...(l.options.length ? { options: l.options } : {}),
    })),
    ...(trimmed ? { memo: trimmed } : {}),
  };
}
