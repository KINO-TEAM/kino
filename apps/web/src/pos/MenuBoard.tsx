import { SearchInput } from "@seed-design/react";
import { useMemo, useRef, useState } from "react";
import type { MenuGroup, MenuItem } from "../shared/api/types";
import { formatWon } from "../shared/format";
import { useSettings } from "../shared/settings";
import { useGridFit } from "../shared/useFit";
import { Icon } from "../shared/ui";
import { buildBoard, SIZE_ORDER, type Size } from "./board";

const initials = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ";
function matches(name: string, query: string) {
  const text = name.toLowerCase().replace(/\s/g, "");
  return (
    text.includes(query) ||
    text
      .replace(/[가-힣]/g, (c) => initials.charAt(Math.floor((c.charCodeAt(0) - 0xac00) / 588)))
      .includes(query)
  );
}
const sizeNames = { R: "레귤러", L: "라지", F: "패밀리" };
export function MenuBoard({
  items,
  groups,
  locked,
  pick,
}: {
  items: MenuItem[];
  groups: MenuGroup[];
  locked: boolean;
  pick: (item: MenuItem) => void;
}) {
  const [settings] = useSettings();
  const [group, setGroup] = useState<string | null>(null);
  const [size, setSize] = useState<Size>("L");
  const [search, setSearch] = useState("");
  const [index, setIndex] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const scale = { normal: 1, large: 1.12, xlarge: 1.28 }[settings.textSize];
  const height = Math.round(62 * scale);
  const fit = useGridFit(ref, {
    maxCols: settings.tileCols,
    minTileWidth: Math.round(96 * scale),
    tileHeight: height,
    gap: 8,
  });
  const categories = useMemo(() => {
    const all = buildBoard(groups, items);
    const pizza = all.find((g) => g.label === "피자");
    const half = all.find((g) => g.label === "반반피자");
    if (!pizza) return all;
    return [
      { ...pizza, tiles: [...(half?.tiles ?? []), ...pizza.tiles] },
      ...all.filter((g) => g !== pizza && g !== half),
    ];
  }, [groups, items]);
  const active = categories.find((c) => c.id === group) ?? categories[0];
  const term = search.toLowerCase().replace(/\s/g, "");
  const tiles = term ? categories.flatMap((c) => c.tiles) : (active?.tiles ?? []);
  const sized = !term && tiles.some((t) => t.variants.some((v) => v.size));
  const shown = tiles.flatMap((tile) =>
    tile.variants
      .filter(({ size: variantSize, item }) => {
        if (settings.hideSoldOut && item.sale_status === "sold_out") return false;
        return term ? matches(item.name, term) : variantSize === null || variantSize === size;
      })
      .map(({ item, size }) => ({ tile, item, size })),
  );
  const perPage = Math.max(1, fit.cols * fit.rows);
  const pages = Math.max(1, Math.ceil(shown.length / perPage));
  const page = Math.min(index, pages - 1);
  return (
    <section className="menu-board" aria-label="메뉴">
      <div className="menu-bar">
        <nav aria-label="메뉴 분류">
          {categories.map((c) => (
            <button
              key={c.id}
              type="button"
              aria-label={c.label === "스파게티 & 사이드" ? c.label : undefined}
              aria-pressed={!term && active?.id === c.id}
              onClick={() => {
                setSearch("");
                setIndex(0);
                setGroup(c.id);
              }}
            >
              {c.label === "알뜰셋트"
                ? "세트"
                : c.label === "스파게티 & 사이드"
                  ? "사이드"
                  : c.label}
            </button>
          ))}
        </nav>
        <SearchInput.Root
          className="menu-search"
          value={search}
          onValueChange={(value) => {
            setSearch(value);
            setIndex(0);
          }}
        >
          <Icon name="search" size={18} />
          <SearchInput.Input aria-label="전체 메뉴 검색" placeholder="메뉴 · 초성 검색" />
          <SearchInput.ClearButton aria-label="검색어 지우기">
            <Icon name="close" size={18} />
          </SearchInput.ClearButton>
        </SearchInput.Root>
      </div>
      <div className="size-bar">
        {sized &&
          SIZE_ORDER.map((s) => (
            <button
              key={s}
              type="button"
              aria-label={s + " " + sizeNames[s]}
              aria-pressed={size === s}
              onClick={() => {
                setSize(s);
                setIndex(0);
              }}
            >
              <b>{s}</b> <span className="size-label">{sizeNames[s]}</span>
            </button>
          ))}
        <span aria-live="polite">
          {term ? "검색 결과" : "메뉴"} {shown.length}개
        </span>
        {pages > 1 && (
          <>
            <button
              type="button"
              aria-label="이전 메뉴 페이지"
              disabled={!page}
              onClick={() => setIndex(page - 1)}
            >
              <Icon name="left" />
            </button>
            {page + 1} / {pages}
            <button
              type="button"
              aria-label="다음 메뉴 페이지"
              disabled={page + 1 === pages}
              onClick={() => setIndex(page + 1)}
            >
              <Icon name="right" />
            </button>
          </>
        )}
      </div>
      <div
        className="menu-grid"
        ref={ref}
        style={{
          gridTemplateColumns: "repeat(" + fit.cols + ", minmax(0,1fr))",
          gridAutoRows: "minmax(" + height + "px, 1fr)",
          gridTemplateRows:
            "repeat(" +
            Math.min(fit.rows, Math.max(1, Math.ceil(shown.length / fit.cols))) +
            ", minmax(" +
            height +
            "px,1fr))",
        }}
      >
        {!shown.length && (
          <p className="board__empty muted">{term ? "검색 결과 없음" : "메뉴 없음"}</p>
        )}
        {shown.slice(page * perPage, (page + 1) * perPage).map(({ tile, item, size }) => {
          const sold = item.sale_status === "sold_out";
          return (
            <button
              type="button"
              key={item.id}
              className="menu-key"
              data-half={tile.name === "반반피자" || undefined}
              disabled={locked || sold}
              aria-label={item.name + " " + (sold ? "품절" : formatWon(item.price))}
              onClick={() => pick(item)}
            >
              <b>
                {tile.name.replace(/ 추가$/, "")}
                {term && size ? " (" + size + ")" : ""}
              </b>
              <span>
                {sold ? "품절" : item.option_group_ids.length && !size ? "옵션" : ""}
                <strong className="num">{item.price.amount.toLocaleString("ko-KR")}</strong>
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
