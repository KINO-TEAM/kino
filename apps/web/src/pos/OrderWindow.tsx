import { useLayoutEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { Icon } from "../shared/ui";

const margin = 6;
type Box = { x: number; y: number; width: number; height: number };
type Corner = "nw" | "ne" | "sw" | "se";
type Drag = {
  id: number;
  startX: number;
  startY: number;
  box: Box;
  corner?: Corner;
  changed?: Box;
};
const boxes = new Map<string, Box>();
function restore(key: string) {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? "null");
    if (
      saved &&
      [saved.x, saved.y, saved.width, saved.height].every(Number.isFinite) &&
      saved.width > 0 &&
      saved.height > 0
    )
      return saved as Box;
  } catch {
    /* Storage may be blocked. */
  }
  return boxes.get(key);
}
function apply(el: HTMLElement, b: Box) {
  el.style.setProperty("--sheet-x", b.x + "px");
  el.style.setProperty("--sheet-y", b.y + "px");
  el.style.setProperty("--user-width", b.width + "px");
  el.style.setProperty("--user-height", b.height + "px");
}
const clamp = (n: number, min: number, max: number) => Math.min(max, Math.max(min, n));
function bounds(d: Drag, dx: number, dy: number): Box {
  const { box: b, corner } = d;
  const right = innerWidth - margin,
    bottom = innerHeight - margin;
  if (!corner)
    return {
      x: clamp(b.x + dx, margin, right - b.width),
      y: clamp(b.y + dy, margin, bottom - b.height),
      width: b.width,
      height: b.height,
    };
  const west = corner.endsWith("w"),
    north = corner.startsWith("n");
  const width = clamp(
    b.width + (west ? -dx : dx),
    500,
    west ? b.x + b.width - margin : right - b.x,
  );
  const height = clamp(
    b.height + (north ? -dy : dy),
    300,
    north ? b.y + b.height - margin : bottom - b.y,
  );
  return {
    x: west ? b.x + b.width - width : b.x,
    y: north ? b.y + b.height - height : b.y,
    width,
    height,
  };
}

export function OrderWindow({
  title,
  geometryKey,
  hidden = false,
  tabs,
  controls,
  children,
}: {
  title: string;
  geometryKey?: string;
  hidden?: boolean;
  tabs?: ReactNode;
  controls: ReactNode;
  children: ReactNode;
}) {
  const key = `kino.${geometryKey ?? "orderWindow"}.geometry.v1`;
  const label = geometryKey ? title : "수정창";
  const ref = useRef<HTMLElement>(null);
  const drag = useRef<Drag | null>(null);
  const [expanded, setExpanded] = useState(false);
  const [folded, setFolded] = useState(false);
  function toggleExpanded() {
    if (folded) setFolded(false);
    else setExpanded((v) => !v);
  }
  useLayoutEffect(() => {
    if (hidden) return;
    const saved = restore(key);
    if (saved && ref.current) apply(ref.current, saved);
  }, [hidden, key]);
  function start(e: PointerEvent<HTMLElement>, corner?: Corner) {
    if (
      folded ||
      drag.current ||
      e.button !== 0 ||
      !e.isPrimary ||
      (e.target as Element).closest("button")
    )
      return;
    const el = ref.current!;
    drag.current = {
      id: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      box: el.getBoundingClientRect(),
      corner,
    };
    el.setPointerCapture(e.pointerId);
    el.style.cursor = getComputedStyle(e.currentTarget).cursor;
    e.preventDefault();
  }
  function move(e: PointerEvent<HTMLElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    const dx = e.clientX - d.startX,
      dy = e.clientY - d.startY;
    if (!d.changed && Math.hypot(dx, dy) < 3) return;
    const el = e.currentTarget;
    if (el.hasAttribute("data-expanded")) {
      el.removeAttribute("data-expanded");
      setExpanded(false);
      if (!d.corner) {
        const { width, height } = el.getBoundingClientRect();
        d.box = {
          x: d.startX - ((d.startX - d.box.x) * width) / d.box.width,
          y: d.box.y,
          width,
          height,
        };
      }
    }
    d.changed = bounds(d, dx, dy);
    apply(el, d.changed);
  }
  function end(e: PointerEvent<HTMLElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    e.currentTarget.style.removeProperty("cursor");
    if (!d.changed) return;
    boxes.set(key, d.changed);
    try {
      localStorage.setItem(key, JSON.stringify(d.changed));
    } catch {
      /* Keep the session setting. */
    }
  }
  return (
    <section
      ref={ref}
      className="owin"
      data-geometry={geometryKey}
      aria-label={title}
      hidden={hidden}
      data-expanded={expanded || undefined}
      data-folded={folded || undefined}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
      onLostPointerCapture={end}
    >
      <header
        className="owin__bar"
        onPointerDown={(e) => start(e)}
        onDoubleClick={(e) => {
          if (!(e.target as Element).closest("button")) toggleExpanded();
        }}
      >
        <span className="owin__title" title="드래그해서 창 이동">
          <Icon name="move" size={17} />
          <small>창 이동</small>
          {tabs ? "주문 작성" : title}
        </span>
        {tabs ?? <span className="owin__tabs" />}
        {!tabs && (
          <button
            type="button"
            className="owin__btn"
            aria-label={label + (folded ? " 복원" : " 최소화")}
            onClick={() => {
              setExpanded(false);
              setFolded(!folded);
            }}
          >
            <Icon name={folded ? "restore" : "minus"} size={16} />
          </button>
        )}
        {!folded && (
          <button
            type="button"
            className="owin__btn"
            aria-label={expanded ? "창으로" : "최대화"}
            onClick={toggleExpanded}
          >
            <Icon name={expanded ? "restore" : "expand"} size={16} />
          </button>
        )}
        {controls}
      </header>
      {geometryKey ? (
        <div style={{ display: folded ? "none" : "contents" }}>{children}</div>
      ) : (
        children
      )}
      {(["nw", "ne", "sw", "se"] as const).map((c) => (
        <span
          aria-hidden="true"
          key={c}
          data-corner={c}
          title="드래그해서 크기 조절"
          onPointerDown={(e) => start(e, c)}
        />
      ))}
    </section>
  );
}
