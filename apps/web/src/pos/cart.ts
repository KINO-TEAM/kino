// 장바구니는 "무엇을 몇 개"만 들고 있다. 가격·합계는 서버의 주문 미리 계산(quote)이 정한다.
import type {
  OrderCreateRequest,
  OrderItemInput,
  OrderEditItem,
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

// 한 판을 나눠 옵션을 바꿔도 편집 중에는 출처를 유지한다. 새로 담은 줄은 출처가 없다.
export type EditLine = OrderItemInput & { sourceId?: Uuid };

function editKey(line: EditLine) {
  return (line.sourceId ?? "") + ":" + lineKey(line.menu_item_id, line.options ?? []);
}

/** 기존 줄은 각자 접수 단가가 있다. 원본과 구성이 모두 같은 줄끼리만 합친다. */
export function mergeOrderItems(items: EditLine[]): EditLine[] {
  const merged: EditLine[] = [];
  const last = new Map<string, EditLine>();
  for (const item of items) {
    const key = editKey(item);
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

/** 메뉴 순서나 옵션 나열 순서가 달라도 원본별 구성과 수량이 같으면 원래 견적을 유지한다. */
export function sameOrderItems(a: EditLine[], b: EditLine[]): boolean {
  const counts = new Map<string, number>();
  function count(items: EditLine[], direction: 1 | -1) {
    for (const item of items) {
      const key = editKey(item);
      counts.set(key, (counts.get(key) ?? 0) + direction * item.quantity);
    }
  }
  count(a, 1);
  count(b, -1);
  return [...counts.values()].every((n) => n === 0);
}

/** 원래 구성으로 남은 수량에만 원본 ID를 한 번 보낸다. 교체분과 99개 초과분은 새 줄이다. */
export function toEditItems(lines: EditLine[], original: EditLine[]): OrderEditItem[] {
  const available = new Set(original.map(editKey));
  return lines.map((line) => {
    const { sourceId, ...item } = line;
    return sourceId && available.delete(editKey(line))
      ? { ...item, order_item_id: sourceId }
      : item;
  });
}
