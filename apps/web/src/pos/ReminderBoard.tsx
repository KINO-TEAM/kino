import {
  ActionButton,
  DialogRoot,
  DialogBackdrop,
  DialogPositioner,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogBody,
} from "@seed-design/react";
import { useEffect, useState } from "react";
import type { Desk } from "../shared/api/desk";

type Snapshot = Awaited<ReturnType<Desk["reminders"]>>;
const minute = 60_000;

function useReminders(desk: Desk) {
  const [snapshot, set] = useState<Snapshot | null>();
  useEffect(() => {
    let controller: AbortController | undefined;
    let next: number;
    let expiry: number;
    let last = -Infinity;
    let refreshMs = 15_000;
    async function refresh() {
      const current = new AbortController();
      controller = current;
      try {
        const started = performance.now();
        const data = await desk.reminders(current.signal);
        if (current.signal.aborted) return;
        refreshMs = data.items.some((item) => "preparation" in item) ? 5_000 : 15_000;
        const lifetime = refreshMs * 2;
        const observed = Date.parse(data.observed_at);
        const offset = Date.now() - observed;
        // Never extend the display window by a slow request or a slow device clock.
        const age = Math.max(offset, performance.now() - started);
        if (!(offset > -lifetime && age >= 0 && age < lifetime && observed > last))
          throw new Error("expired reminder");
        last = observed;
        clearTimeout(expiry);
        expiry = window.setTimeout(() => set(null), lifetime - age);
        set(data);
      } catch {
        if (current.signal.aborted) return;
        set(null);
      }
      next = window.setTimeout(refresh, refreshMs);
    }
    function clear() {
      controller?.abort();
      clearTimeout(next);
      clearTimeout(expiry);
    }
    function restart() {
      clear();
      set(null);
      if (navigator.onLine && !document.hidden && desk.active()) void refresh();
    }
    desk.reservationChanges.addEventListener("change", restart);
    window.addEventListener("offline", restart);
    window.addEventListener("online", restart);
    document.addEventListener("visibilitychange", restart);
    restart();
    return () => {
      clear();
      desk.reservationChanges.removeEventListener("change", restart);
      window.removeEventListener("offline", restart);
      window.removeEventListener("online", restart);
      document.removeEventListener("visibilitychange", restart);
    };
  }, [desk]);
  return snapshot;
}

function koreanTime(ms: number) {
  return new Date(ms + 9 * 3600000).toISOString().slice(0, 16).replace("T", " ");
}

function reminders(
  data: Snapshot,
  acknowledged: Set<string>,
  followUp: number,
  urgent: number,
  prep?: number,
) {
  const observed = Date.parse(data.observed_at);
  return data.items.flatMap(({ number, reservation: row, preparation, order_version }) => {
    const key = row.ref + "/" + row.version + "/" + (order_version ?? "legacy");
    const minutes =
      preparation === undefined
        ? prep
        : preparation
          ? preparation.base_minutes + preparation.extra_minutes
          : undefined;
    const remaining = Date.parse(row.at) - observed;
    const prepare =
      minutes !== undefined &&
      Number.isSafeInteger(minutes) &&
      minutes > 0 &&
      remaining <= minutes * minute;
    const notify = !acknowledged.has(key) && row.due !== null && Date.parse(row.due) <= observed;
    if (!prepare && !notify) return [];
    const at = koreanTime(Date.parse(row.at));
    const start = preparation && minutes ? koreanTime(Date.parse(row.at) - minutes * minute) : null;
    const level = !notify
      ? null
      : remaining <= urgent * minute
        ? "긴급"
        : remaining <= followUp * minute &&
            Date.parse(row.due!) < Date.parse(row.at) - followUp * minute
          ? "재알림"
          : "최초 알림";
    return [{ key, number, at, level, prepare, remaining, minutes, preparation, start }];
  });
}

export function ReminderBoard({ desk }: { desk: Desk }) {
  const snapshot = useReminders(desk);
  const [open, show] = useState(false);
  const [acknowledged, acknowledge] = useState(new Set<string>());
  const [followUp, changeFollowUp] = useState(15);
  const [urgentBefore, changeUrgent] = useState(5);
  const rows = snapshot
    ? reminders(snapshot, acknowledged, followUp, urgentBefore, desk.preparationMinutes)
    : [];
  const urgent = rows.some((row) => row.level === "긴급");
  const status = urgent ? "긴급 " : rows.some((row) => row.level === "재알림") ? "재알림 " : "";
  return (
    <>
      <ActionButton
        variant={urgent ? "brandSolid" : "neutralWeak"}
        size="medium"
        onClick={() => show(true)}
      >
        <span aria-live="polite">
          예약 알림 {snapshot ? `${status}${rows.length}${snapshot.more ? "+" : ""}` : "확인 필요"}
        </span>
      </ActionButton>
      {open && (
        <DialogRoot open onOpenChange={show}>
          <DialogBackdrop />
          <DialogPositioner>
            <DialogContent className="sheet registered-order" aria-labelledby="reminder-title">
              <DialogHeader className="sheet__header">
                <DialogTitle id="reminder-title">예약 알림</DialogTitle>
                <ActionButton size="medium" variant="neutralWeak" onClick={() => show(false)}>
                  닫기
                </ActionButton>
              </DialogHeader>
              <DialogBody className="sheet__body">
                <p>
                  한국 시간 · 알림 확인은 이 화면에만 적용됩니다. 제조는 주방에서 직접 시작하세요.
                </p>
                <details>
                  <summary>재알림 시각 설정</summary>
                  <p>이 화면에서만 적용됩니다. 각 예약의 첫 알림 시각보다 앞당기지 않습니다.</p>
                  <label>
                    재알림 기준
                    <select
                      value={followUp}
                      onChange={(e) => changeFollowUp(Number(e.target.value))}
                    >
                      {[10, 15, 20, 25].map((value) => (
                        <option key={value} value={value}>
                          {value}분 전
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    긴급 표시
                    <select
                      value={urgentBefore}
                      onChange={(e) => changeUrgent(Number(e.target.value))}
                    >
                      {[1, 3, 5].map((value) => (
                        <option key={value} value={value}>
                          {value}분 전
                        </option>
                      ))}
                    </select>
                  </label>
                </details>
                {!snapshot ? (
                  <p role="alert">예약 알림을 확인할 수 없습니다.</p>
                ) : (
                  <>
                    {snapshot.more && (
                      <p role="alert">
                        예약 시간순으로 50건까지 확인했습니다. 이후 예약은 별도로 확인하세요.
                      </p>
                    )}
                    {!rows.length && <p>표시할 알림이 없습니다.</p>}
                    {rows.map((row) => (
                      <article key={row.key} className="reminder">
                        <h3>
                          #{row.number} · {row.at}
                        </h3>
                        {row.level && <strong>{row.level}</strong>}
                        {row.remaining < 0 && <span> · 예약 시각 지남</span>}
                        {row.prepare && <p>제조 시작 검토 · 예상 {row.minutes}분</p>}
                        {row.preparation && (
                          <>
                            <p>
                              시작 권장 {row.start}
                              {!row.prepare && ` · 예상 ${row.minutes}분`}
                            </p>
                            <p>
                              메뉴 최장 {row.preparation.base_minutes}분 · 미완료{" "}
                              {row.preparation.unfinished_pies}판 · 혼잡 가산{" "}
                              {row.preparation.extra_minutes}분
                            </p>
                          </>
                        )}
                        {row.preparation === null && (
                          <p>예상 시간 미확인 · 주방에 직접 확인하세요.</p>
                        )}
                        {row.level && (
                          <ActionButton
                            size="medium"
                            variant="neutralWeak"
                            aria-label={row.number + "번 알림 확인"}
                            onClick={() => acknowledge((prev) => new Set(prev).add(row.key))}
                          >
                            알림 확인
                          </ActionButton>
                        )}
                      </article>
                    ))}
                  </>
                )}
              </DialogBody>
            </DialogContent>
          </DialogPositioner>
        </DialogRoot>
      )}
    </>
  );
}
