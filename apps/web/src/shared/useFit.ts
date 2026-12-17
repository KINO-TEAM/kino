import { type RefObject, useEffect, useState } from "react";

/**
 * 상자 크기에 맞춰 타일 몇 열 × 몇 줄이 들어가는지 잰다. 창 크기·글자 크기가 바뀌어도
 * 글자가 잘리지 않게 타일 크기는 그대로 두고 개수를 줄인다(kino-pos-screen 21).
 */
export function useGridFit(
  ref: RefObject<HTMLElement | null>,
  {
    maxCols,
    minTileWidth,
    tileHeight,
    gap,
    ready = true,
  }: {
    maxCols: number;
    minTileWidth: number;
    tileHeight: number;
    gap: number;
    /** 격자가 화면에 그려진 뒤 다시 재도록(메뉴를 불러오기 전엔 상자가 없다). */
    ready?: boolean;
  },
): { cols: number; rows: number } {
  const [fit, setFit] = useState({ cols: maxCols, rows: 6 });
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const measure = () => {
      const style = getComputedStyle(el);
      const w = el.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const h = el.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      if (w <= 0 || h <= 0) return;
      const cols = Math.max(2, Math.min(maxCols, Math.floor((w + gap) / (minTileWidth + gap))));
      const rows = Math.max(2, Math.floor((h + gap) / (tileHeight + gap)));
      setFit((prev) => (prev.cols === cols && prev.rows === rows ? prev : { cols, rows }));
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, maxCols, minTileWidth, tileHeight, gap, ready]);
  return fit;
}
