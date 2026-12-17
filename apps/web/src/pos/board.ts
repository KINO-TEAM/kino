// 메뉴판 화면 배치용 묶음. 서버 메뉴는 그대로 두고, 화면에서만 사이즈별 메뉴를 한 칸에 모은다.
// 배민식 메뉴는 "콤비네이션피자(R)", "(L)", "(F)"가 서로 다른 메뉴·그룹이라 칸이 세 배로 늘어난다.
// 주문·가격은 여전히 각 사이즈 메뉴(menu_item_id) 그대로 보낸다.
import type { MenuGroup, MenuItem } from "../shared/api/types";

export const SIZE_ORDER = ["R", "L", "F"] as const;
export type Size = (typeof SIZE_ORDER)[number];

export interface BoardTile {
  key: string;
  name: string;
  /** 사이즈가 없는 메뉴면 길이 1, size는 null. */
  variants: { size: Size | null; item: MenuItem }[];
}

export interface BoardCategory {
  id: string;
  label: string;
  tiles: BoardTile[];
}

const SIZE_RE = /\((R|L|F)\)$/;

/** "Regular(레귤러) 피자" → "피자", "반반피자(내맘대로2가지맛)" → "반반피자", "알뜰셋트 메뉴" → "알뜰셋트". */
export function shortGroupName(name: string): string {
  const short = name
    .replace(/\([^)]*\)/g, " ")
    .replace(/\b[A-Za-z]+\b/g, " ")
    .replace(/\s*메뉴$/, "")
    .replace(/\s+/g, " ")
    .trim();
  return short || name;
}

/** "포테이토베이컨피자(R)" → "포테이토베이컨". 이름이 "피자"뿐이면 남긴다(반반피자). */
export function baseName(name: string): string {
  const base = name.replace(SIZE_RE, "").trim();
  if (base === "반반피자") return base;
  const stripped = base.replace(/피자$/, "");
  return stripped.length >= 2 ? stripped : base;
}

export function buildBoard(groups: MenuGroup[], items: MenuItem[]): BoardCategory[] {
  const order = new Map(groups.map((g, i) => [g.id, i]));
  const tiles = new Map<string, BoardTile & { groupId: string }>();
  for (const item of items) {
    const size = (item.name.match(SIZE_RE)?.[1] as Size | undefined) ?? null;
    const groupId = item.menu_group_id ?? "none";
    const key = size ? `size:${item.name.replace(SIZE_RE, "")}` : `item:${item.id}`;
    const tile = tiles.get(key);
    if (tile) {
      tile.variants.push({ size, item });
      // 가장 앞 그룹(예: 레귤러)에 칸을 둔다.
      if ((order.get(groupId) ?? 99) < (order.get(tile.groupId) ?? 99)) tile.groupId = groupId;
    } else {
      tiles.set(key, {
        key,
        name: size ? baseName(item.name) : item.name,
        variants: [{ size, item }],
        groupId,
      });
    }
  }
  for (const tile of tiles.values()) {
    tile.variants.sort(
      (a, b) => SIZE_ORDER.indexOf(a.size ?? "R") - SIZE_ORDER.indexOf(b.size ?? "R"),
    );
  }
  const categories: BoardCategory[] = [
    ...groups.map((g) => ({ id: g.id, label: shortGroupName(g.name), tiles: [] as BoardTile[] })),
    { id: "none", label: "기타", tiles: [] },
  ];
  const byId = new Map(categories.map((c) => [c.id, c]));
  for (const { groupId, ...tile } of tiles.values()) byId.get(groupId)?.tiles.push(tile);
  return categories.filter((c) => c.tiles.length > 0);
}
