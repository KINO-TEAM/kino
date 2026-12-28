import { ActionButton } from "@seed-design/react";
import { useEffect, useRef, useState } from "react";
import { formatTime } from "../shared/format";
import "./shift-summary.css";

// Match the server pressure sample lifetime. Receipt time never extends it.
const freshness = 10_000;
const levels = { light: "여유", normal: "보통", busy: "혼잡" };
const statuses = {
  queued: "통지 대기",
  sent: "통지 완료",
  waste_review: "폐기 검토",
  missing: "집계 누락",
};
type Check = { number: number | null; status: keyof typeof statuses; pies: number | null };
type Shift = {
  checks: Check[];
  store: string;
  session: string;
  day: string;
  observed_at: string;
  missing: number;
  review: number;
  usage: { name: string; unit: string; reserved: number; consumed: number }[];
  load: null | {
    waiting: number;
    oven: number;
    packing: number;
    longest_seconds: number | null;
    level: keyof typeof levels;
  };
};
export type ReadShift = (signal: AbortSignal) => Promise<Shift>;

function count(value: number) {
  return Number.isSafeInteger(value) && value >= 0;
}
function day(value: string) {
  return (
    typeof value === "string" &&
    /^\d{4}-\d\d-\d\d$/.test(value) &&
    Number.isFinite(Date.parse(value)) &&
    new Date(value).toISOString().startsWith(value)
  );
}

function validChecks({ checks, missing, review }: Shift) {
  if (!Array.isArray(checks)) return false;
  const seen = new Set<number>();
  for (const row of checks) {
    if (
      !row ||
      Object.keys(row).length !== 3 ||
      typeof row.status !== "string" ||
      !Object.hasOwn(statuses, row.status)
    )
      return false;
    if (row.number === null) {
      if (row.status !== "missing") return false;
    } else {
      if (!count(row.number) || row.number === 0 || seen.has(row.number)) return false;
      seen.add(row.number);
    }
    if (row.status === "missing" || row.status === "waste_review") {
      if (row.pies !== null) return false;
      if (row.status === "missing") missing--;
      else review--;
    } else if (row.pies === null || !count(row.pies) || row.pies === 0) return false;
  }
  return missing === 0 && review === 0;
}

export function decodeShift(input: unknown, store: string, session: string): Shift {
  const data = input as Shift;
  const load = data?.load;
  const age = Date.now() - Date.parse(data?.observed_at);
  if (
    !data ||
    Object.keys(data).length !== 9 ||
    data.store !== store ||
    data.session !== session ||
    !day(data.day) ||
    typeof data.observed_at !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(data.observed_at) ||
    !day(data.observed_at.slice(0, 10)) ||
    !(age >= 0 && age < freshness) ||
    !count(data.missing) ||
    !count(data.review) ||
    !validChecks(data) ||
    !Array.isArray(data.usage) ||
    data.usage.some(
      (row) =>
        !row ||
        Object.keys(row).length !== 4 ||
        typeof row.name !== "string" ||
        !row.name.trim() ||
        !["g", "ml", "개"].includes(row.unit) ||
        !count(row.reserved) ||
        !count(row.consumed),
    ) ||
    (load !== null &&
      (!load ||
        Object.keys(load).length !== 5 ||
        ![load.waiting, load.oven, load.packing].every(count) ||
        (load.longest_seconds !== null && !count(load.longest_seconds)) ||
        typeof load.level !== "string" ||
        !Object.hasOwn(levels, load.level)))
  )
    throw new Error("invalid shift");
  return data;
}

type Sample = { data: Shift; observed: number; since: number; received: number };
function band(load: Shift["load"]) {
  if (!load) return null;
  const pies = load.waiting + load.oven + load.packing;
  if (!count(pies) || load.level !== (pies < 3 ? "light" : pies < 6 ? "normal" : "busy"))
    return null;
  return pies >= 6 ? "busy" : pies <= 3 ? "calm" : "normal";
}
function useShift(read: ReadShift, connected: boolean) {
  const lastObserved = useRef(-Infinity);
  const [sample, setSample] = useState<Sample | null>();
  useEffect(() => {
    let request: AbortController | undefined;
    let next: number, expiry: number;
    setSample(undefined);
    function clear() {
      clearTimeout(next);
      clearTimeout(expiry);
      request?.abort();
    }
    async function refresh() {
      const current = new AbortController();
      request = current;
      try {
        const started = performance.now();
        const data = await read(current.signal);
        if (current.signal.aborted) return;
        const received = performance.now();
        const observed = Date.parse(data.observed_at);
        const age = Math.max(received - started, Date.now() - observed);
        if (age >= freshness) throw new Error("expired shift");
        if (observed <= lastObserved.current) throw new Error("repeated shift");
        lastObserved.current = observed;
        clearTimeout(expiry);
        expiry = window.setTimeout(() => setSample(null), freshness - age);
        setSample((previous) => {
          const continuous =
            previous &&
            previous.data.day === data.day &&
            previous.data.session === data.session &&
            previous.data.store === data.store &&
            band(data.load) !== null &&
            band(previous.data.load) === band(data.load) &&
            received - previous.received < freshness &&
            observed - previous.observed < freshness;
          return { data, observed, received, since: continuous ? previous.since : observed };
        });
      } catch {
        if (current.signal.aborted) return;
        setSample(null);
      }
      next = window.setTimeout(refresh, 5000);
    }
    function suspend() {
      clear();
      setSample(null);
    }
    function resume() {
      if (document.hidden || !navigator.onLine) return suspend();
      clear();
      void refresh();
    }
    window.addEventListener("offline", suspend);
    window.addEventListener("online", resume);
    document.addEventListener("visibilitychange", resume);
    resume();
    return () => {
      clear();
      window.removeEventListener("offline", suspend);
      window.removeEventListener("online", resume);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [read, connected]);
  return sample;
}

const minute = 60_000;
type Advice = "resume" | "pause" | "extend";
type Declined = { at: number; escalated: boolean };
type Settings = {
  cooldown: number;
  resumeAfter: number;
  pauseAfter: number;
  declined: Partial<Record<Advice, Declined>>;
};
function Advisory({
  sample,
  settings,
  change,
}: {
  sample: Sample;
  settings: Settings;
  change: (next: Settings) => void;
}) {
  const [enabledAt, enable] = useState<number | null>(null);
  const [pausedAt, pause] = useState<number | null>(null);
  const { load } = sample.data;
  const pies = load ? load.waiting + load.oven + load.packing : 0;
  const active = pausedAt ?? enabledAt;
  const elapsed =
    active === null ? 0 : Math.min(sample.observed - sample.since, sample.received - active);
  const extension = pies >= 12 ? 15 : pies >= 9 ? 10 : 5;
  const advice = (): Advice | null => {
    if (enabledAt === null) return null;
    if (pausedAt !== null)
      return band(load) === "calm" && elapsed >= settings.resumeAfter * minute ? "resume" : null;
    if (band(load) !== "busy") return null;
    return elapsed >= settings.pauseAfter * minute || pies >= 12 ? "pause" : "extend";
  };
  const kind = advice();
  const last = kind && settings.declined[kind];
  const [raised, setRaised] = useState<Declined | null>(null);
  const suppressed = last && sample.received - last.at < settings.cooldown * minute;
  const escalation = kind === "extend" && pies >= 10 && suppressed;
  useEffect(() => {
    if (!escalation || !last) {
      setRaised(null);
    } else if (!last.escalated) {
      // Consume the extra alert on display. A later 9 → 10 swing cannot replay it.
      const updated = { ...last, escalated: true };
      setRaised(updated);
      change({ ...settings, declined: { ...settings.declined, extend: updated } });
    }
  }, [escalation, last, settings, change]);
  const show = kind && (!suppressed || (escalation && raised === last));
  return (
    <>
      <label>
        <input
          type="checkbox"
          checked={enabledAt !== null}
          onChange={(event) => {
            enable(event.target.checked ? performance.now() : null);
            pause(null);
          }}
        />
        혼잡 제안
      </label>
      {enabledAt !== null && (
        <>
          <label>
            <input
              type="checkbox"
              checked={pausedAt !== null}
              onChange={(event) => pause(event.target.checked ? performance.now() : null)}
            />
            접수를 직접 중지했어요
          </label>
          <details>
            <summary>제안 간격 설정</summary>
            <p>이 화면에서만 적용돼요. 실제 영업 상태는 직접 변경하세요.</p>
            {(["cooldown", "pauseAfter", "resumeAfter"] as const).map((key) => (
              <label key={key}>
                {
                  { cooldown: "거절 후 숨김", pauseAfter: "혼잡 지속", resumeAfter: "여유 지속" }[
                    key
                  ]
                }
                <select
                  value={settings[key]}
                  onChange={(event) => change({ ...settings, [key]: Number(event.target.value) })}
                >
                  {[5, 10, 15, 20, 30].map((n) => (
                    <option value={n} key={n}>
                      {n}분
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </details>
        </>
      )}
      {show && (
        <aside role="status">
          <span>
            {kind === "resume"
              ? `미완료 3판 이하로 ${settings.resumeAfter}분이 지났어요. 접수 재개를 검토해 주세요.`
              : kind === "pause"
                ? `미완료 ${pies}판 · 접수 일시 중지${pies >= 12 ? " 또는 15분 연장" : ""} 여부를 검토해 주세요.`
                : `미완료 ${pies}판 · 예상 조리 시간 ${extension}분 연장을 검토해 주세요.`}
          </span>
          <ActionButton
            variant="neutralWeak"
            size="medium"
            onClick={() =>
              change({
                ...settings,
                declined: {
                  ...settings.declined,
                  [kind]: { at: performance.now(), escalated: pies >= 10 },
                },
              })
            }
          >
            제안 닫기
          </ActionButton>
        </aside>
      )}
    </>
  );
}

function OrderChecks({ checks }: { checks: Check[] }) {
  if (!checks.length) return null;
  const pending = checks.filter((row) => row.pies !== null);
  const pies = pending.reduce((sum, row) => sum + (row.pies ?? 0), 0);
  return (
    <>
      <header>
        <h3>오늘 확인할 주문</h3>
        {pending.length > 0 && (
          <strong>
            직원 완료 미확인 {pending.length}건 · {pies}판
          </strong>
        )}
      </header>
      {pending.length > 0 && (
        <p>
          타이머가 끝난 주문은 포장 대기 추정에 이미 포함돼요. 직원이 완료하기 전까지 재료는 예약
          상태예요.
        </p>
      )}
      <div>
        <table aria-label="오늘 확인할 주문">
          <thead>
            <tr>
              <th>주문번호</th>
              <th>상태</th>
              <th>미확인 판수</th>
            </tr>
          </thead>
          <tbody>
            {checks.map((row, index) => (
              <tr key={row.number ?? "unknown-" + index}>
                <th scope="row">{row.number === null ? "번호 미확인" : row.number + "번"}</th>
                <td>{statuses[row.status]}</td>
                <td>{row.pies === null ? "—" : row.pies + "판"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function ShiftDetails({
  read,
  connected,
  settings,
  change,
}: Props & { settings: Settings; change: (next: Settings) => void }) {
  const sample = useShift(read, connected);
  if (!sample)
    return (
      <p role="status">
        {sample === undefined ? "운영 정보 조회 중…" : "운영 정보를 확인할 수 없어요."}
      </p>
    );
  const { day, observed_at, usage, missing, review, load } = sample.data;
  const wait = load?.longest_seconds;
  return (
    <>
      <header>
        <h3>주방 혼잡도</h3>
        <span>{formatTime(observed_at)} 기준</span>
        {connected && <Advisory key={day} sample={sample} settings={settings} change={change} />}
      </header>
      {load ? (
        <ul>
          <li>
            <strong>{levels[load.level]}</strong>
          </li>
          <li>제조 대기 {load.waiting}판</li>
          <li>오븐 {load.oven}판</li>
          <li>포장 대기 추정 {load.packing}판</li>
          <li>
            최장 대기 {wait == null ? "—" : Math.floor(wait / 60) + "분 " + (wait % 60) + "초"}
          </li>
        </ul>
      ) : (
        <p>주방 혼잡도를 확인할 수 없어요.</p>
      )}
      {!connected && <p>실시간 연결이 끊겨 혼잡 제안을 껐어요.</p>}
      <header>
        <h3>재료 사용 추정치</h3>
        <span>영업일 {day}</span>
      </header>
      <ul>
        <li>레시피 기준</li>
        <li>집계 누락 {missing}건</li>
        <li>폐기 검토 {review}건</li>
      </ul>
      {usage.length ? (
        <div>
          <table aria-label="재료 사용 추정치">
            <thead>
              <tr>
                <th>재료</th>
                <th>예약</th>
                <th>사용 추정</th>
              </tr>
            </thead>
            <tbody>
              {usage.map((row, index) => (
                <tr key={index}>
                  <th scope="row">
                    {row.name} ({row.unit})
                  </th>
                  <td>{row.reserved}</td>
                  <td>{row.consumed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>집계된 재료가 없어요.</p>
      )}
      <OrderChecks checks={sample.data.checks} />
    </>
  );
}

type Props = { read: ReadShift; connected: boolean };
export function ShiftSummary(props: Props) {
  const [settings, change] = useState<Settings>({
    cooldown: 10,
    pauseAfter: 10,
    resumeAfter: 5,
    declined: {},
  });
  const [open, setOpen] = useState(false);
  return (
    <section className="device-stock shift-summary" aria-label="오늘의 운영">
      <h2>
        <ActionButton
          size="medium"
          variant="neutralWeak"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          오늘의 운영<span aria-hidden="true">{open ? "접기" : "보기"}</span>
        </ActionButton>
      </h2>
      {open && <ShiftDetails {...props} settings={settings} change={change} />}
    </section>
  );
}
