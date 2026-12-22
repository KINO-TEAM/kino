import { useState } from "react";
import { columns, key } from "./model";
import "./ledger.css";

export function Columns({
  value,
  change,
}: {
  value: typeof columns;
  change: (v: typeof columns) => void;
}) {
  const [open, toggle] = useState(false);
  const [id, select] = useState(0);
  const [failed, warn] = useState(false);
  const index = value.findIndex((c) => c.id === id);
  const current = value[index]!;
  function save(next: typeof columns) {
    change(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
      warn(false);
    } catch {
      warn(true);
    }
  }
  function move(by: number) {
    const next = value.slice();
    next.splice(index, 1);
    next.splice(index + by, 0, current);
    save(next);
  }
  function update(diff: Partial<typeof current>) {
    save(value.map((c) => (c === current ? { ...c, ...diff } : c)));
  }
  return (
    <>
      <button aria-expanded={open} onClick={() => toggle(!open)}>
        열 설정
      </button>
      {open && (
        <div className="ledger-config">
          <select
            aria-label="설정할 열"
            value={id}
            onChange={(e) => select(Number(e.target.value))}
          >
            {value.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
                {c.visible ? "" : " (숨김)"}
              </option>
            ))}
          </select>
          <button
            disabled={id === 0 || id === 6}
            onClick={() => update({ visible: !current.visible })}
          >
            {current.visible ? "열 숨기기" : "열 표시"}
          </button>
          <button disabled={index === 0} onClick={() => move(-1)}>
            왼쪽
          </button>
          <button disabled={index === value.length - 1} onClick={() => move(1)}>
            오른쪽
          </button>
          <label>
            너비{" "}
            <input
              type="range"
              min={Math.min(5, columns[id]!.width)}
              max={36}
              value={current.width}
              onChange={(e) => update({ width: Number(e.target.value) })}
            />
            {current.width}
          </label>
          <button onClick={() => save(columns)}>기본 열 복원</button>
          {failed && <span role="status">이 창에만 적용됨</span>}
        </div>
      )}
    </>
  );
}
