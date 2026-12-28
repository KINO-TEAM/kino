import { ActionButton } from "@seed-design/react";
import { useEffect, useState } from "react";
import { formatTime } from "../shared/format";
import "./shift-summary.css";

// Match the server pressure sample lifetime. Receipt time never extends it.
const freshness = 10_000;
const levels = { light: "여유", normal: "보통", busy: "혼잡" };
type Shift = {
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

export function decodeShift(input: unknown, store: string, session: string): Shift {
  const data = input as Shift;
  const load = data?.load;
  const age = Date.now() - Date.parse(data?.observed_at);
  if (
    !data ||
    Object.keys(data).length !== 8 ||
    data.store !== store ||
    data.session !== session ||
    !day(data.day) ||
    typeof data.observed_at !== "string" ||
    !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-]\d\d:\d\d)$/.test(data.observed_at) ||
    !day(data.observed_at.slice(0, 10)) ||
    !(age >= 0 && age < freshness) ||
    !count(data.missing) ||
    !count(data.review) ||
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

type Sample = { data: Shift; observed: number; since: number };
function useShift(read: ReadShift) {
  const [sample, setSample] = useState<Sample | null>();
  useEffect(() => {
    let request: AbortController | undefined;
    let next: number, expiry: number;
    let lastObserved = -Infinity;
    function clear() {
      clearTimeout(next);
      clearTimeout(expiry);
      request?.abort();
    }
    async function refresh() {
      const current = new AbortController();
      request = current;
      try {
        const data = await read(current.signal);
        if (current.signal.aborted) return;
        const observed = Date.parse(data.observed_at);
        if (observed <= lastObserved) throw new Error("repeated shift");
        lastObserved = observed;
        clearTimeout(expiry);
        expiry = window.setTimeout(() => setSample(null), observed + freshness - Date.now());
        setSample((previous) => {
          const continuous =
            previous &&
            previous.data.day === data.day &&
            previous.data.load?.level === "busy" &&
            data.load?.level === "busy" &&
            observed - previous.observed < freshness;
          return { data, observed, since: continuous ? previous.since : observed };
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
  }, [read]);
  return sample;
}

function Advisory({ sample }: { sample: Sample }) {
  const [enabledAt, enable] = useState<number | null>(null);
  const busy = enabledAt !== null && sample.data.load?.level === "busy";
  return (
    <>
      <label>
        <input
          type="checkbox"
          checked={enabledAt !== null}
          onChange={(event) => enable(event.target.checked ? Date.now() : null)}
        />
        혼잡 제안
      </label>
      {busy && (
        <aside role="status">
          {sample.observed - Math.max(sample.since, enabledAt) >= 10 * 60_000
            ? "10분 이상 혼잡해요. 주문 접수 일시 중지를 검토해 주세요."
            : "혼잡해요. 예상 조리 시간 연장을 검토해 주세요."}
          <ActionButton variant="neutralWeak" size="medium" onClick={() => enable(null)}>
            제안 닫기
          </ActionButton>
        </aside>
      )}
    </>
  );
}

function ShiftDetails({ read, connected }: Props) {
  const sample = useShift(read);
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
        {connected && <Advisory sample={sample} />}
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
    </>
  );
}

type Props = { read: ReadShift; connected: boolean };
export function ShiftSummary(props: Props) {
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
      {open && <ShiftDetails {...props} />}
    </section>
  );
}
