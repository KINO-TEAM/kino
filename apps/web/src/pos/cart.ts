// 장바구니는 "무엇을 몇 개"만 들고 있다. 가격·합계는 서버의 주문 미리 계산(quote)이 정한다.
import type {
  OrderCreateRequest,
  OrderItemInput,
  SelectedOptionInput,
  Uuid,
} from "../shared/api/types";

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

/** 수정 중 같은 구성은 첫 줄의 위치에 모은다. 한 줄의 상한을 넘으면 나머지를 보존한다. */
export function mergeOrderItems(items: OrderItemInput[]): OrderItemInput[] {
  const merged: OrderItemInput[] = [];
  const last = new Map<string, OrderItemInput>();
  for (const item of items) {
    const key = lineKey(item.menu_item_id, item.options ?? []);
    const target = last.get(key);
    const moved = target ? Math.min(99 - target.quantity, item.quantity) : 0;
    if (target) target.quantity += moved;
    if (item.quantity > moved) {
      const line = { ...item, quantity: item.quantity - moved };
      merged.push(line);
      last.set(key, line);
    }
  }
  return merged;
}

/** 메뉴 순서나 옵션 나열 순서가 달라도 구성별 총수량이 같으면 원래 견적을 유지한다. */
export function sameOrderItems(a: OrderItemInput[], b: OrderItemInput[]): boolean {
  const counts = new Map<string, number>();
  function count(items: OrderItemInput[], direction: 1 | -1) {
    for (const item of items) {
      const key = lineKey(item.menu_item_id, item.options ?? []);
      counts.set(key, (counts.get(key) ?? 0) + direction * item.quantity);
    }
  }
  count(a, 1);
  count(b, -1);
  return [...counts.values()].every((n) => n === 0);
}
