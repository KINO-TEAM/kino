import { useEffect, useState } from "react";
import type { MenuItem } from "../shared/api/types";
import hours from "../../../../fixtures/mvp/store-hours.json";

const korea = 9 * 3_600_000;
const day = 24 * 3_600_000;
function businessEnd(now: number, cutoff: string) {
  const end = Date.parse(
    new Date(now + korea).toISOString().slice(0, 10) + "T" + cutoff + ":00+09:00",
  );
  return end > now ? end : end + day;
}

// Training panel only. Never submit a timed sale change from an unattended browser.
export function useSaleWindow(store: string, training: boolean) {
  const enabled = training && store === hours.mock.storeId;
  const [mode, choose] = useState("manual");
  const [until, setUntil] = useState("");
  const [now, tick] = useState(Date.now);
  const [plans, setPlans] = useState(new Map<string, number | null>());
  const cutoff = hours.mock.cutoff;
  const key = (row: MenuItem) => JSON.stringify([store, row.id, row.version]);
  useEffect(() => {
    choose("manual");
    setUntil("");
    setPlans(new Map());
  }, [store, enabled]);
  useEffect(() => {
    if (!enabled || !plans.size) return;
    const id = window.setInterval(() => tick(Date.now()), 15000);
    return () => clearInterval(id);
  }, [plans, enabled]);
  function deadline() {
    if (mode === "manual" || !enabled) return null;
    if (mode === "today" && cutoff) return businessEnd(Date.now(), cutoff);
    return Date.parse(until + ":00+09:00");
  }
  function remember(row: MenuItem, due: number | null) {
    if (!enabled || row.sale_status !== "sold_out") return;
    setPlans((prev) => new Map(prev).set(key(row), due));
    choose("manual");
    setUntil("");
    tick(Date.now());
  }
  function hint(row: MenuItem) {
    if (!enabled || row.sale_status !== "sold_out") return null;
    const due = plans.get(key(row));
    return (
      <small className="sale-window-note">
        {due === undefined
          ? "기한 미확인"
          : due === null
            ? "직접 해제"
            : now >= due
              ? "판매 재개 확인 필요"
              : new Date(due + korea).toISOString().slice(5, 16).replace("T", " ") +
                " 판매 재개 확인"}
      </small>
    );
  }
  const selected = deadline();
  const invalid = selected !== null && !(selected > Date.now());
  const controls = enabled && (
    <div className="sale-window">
      <label>
        메뉴 품절 기간
        <select value={mode} onChange={(e) => choose(e.target.value)}>
          <option value="manual">직접 해제</option>
          {cutoff && <option value="today">오늘 영업 종료까지</option>}
          <option value="until">지정 시각까지</option>
        </select>
      </label>
      {mode === "until" && (
        <input
          aria-label="판매 재개 확인 시각 (한국 시간)"
          type="datetime-local"
          value={until}
          onChange={(e) => setUntil(e.target.value)}
        />
      )}
      {invalid && <span role="alert">미래의 판매 재개 확인 시각을 선택하세요.</span>}
      <span>연습용 · 다음 품절 건만 적용합니다. 이 화면에서 시각을 확인하고 직접 해제하세요.</span>
    </div>
  );
  return { controls, hint, remember, deadline, invalid };
}
