import { OrderEvidence } from "./OrderEvidence";
import { ReminderBoard } from "./ReminderBoard";
import { OrderTrail } from "./OrderTrail";
import type { Evidence, Trail } from "../shared/api/desk";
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
import { useEffect, useState, useRef } from "react";
import type { Desk, Booking, History, RequestBooking, Queue } from "../shared/api/desk";
import "./registered-order.css";

type Props = { desk: Desk } & (
  { order: string; number: number } | { order?: never; number?: never }
);
type Mode = "변경 이력" | "수금·알림" | "예약 관리" | "전표 이력" | "예약 대기";
function kst(time: string) {
  return new Date(Date.parse(time) + 9 * 3600000).toISOString().slice(0, 16);
}
function Editor({ item, save }: { item: Booking; save: (command: RequestBooking) => void }) {
  const row = item.reservation;
  const [confirm, setConfirm] = useState(false);
  const [at, setAt] = useState(row ? kst(row.at) : "");
  const [minutes, setMinutes] = useState(
    row?.due ? String((Date.parse(row.at) - Date.parse(row.due)) / 60000) : "30",
  );
  if (row?.due === null) return <p>취소된 예약입니다.</p>;
  const editable = !item.cancelled;
  const ready =
    editable &&
    !!at &&
    /^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(at) &&
    /^\d{1,5}$/.test(minutes) &&
    Number(minutes) <= 10080;
  return (
    <>
      {row ? (
        <>
          <p>
            영업일 {row.day} · 예약 개정 {row.version}
          </p>
          <p>
            예약 {kst(row.at).replace("T", " ")} · 알림 {kst(row.due).replace("T", " ")} (한국 시간)
          </p>
          <p>
            {row.released ? "알림 발송 대기 등록됨 · 발송 결과 미확인" : "알림 발송 대기 등록 전"}
          </p>
        </>
      ) : (
        <p>등록된 예약이 없습니다.</p>
      )}
      {!editable && <p>취소된 주문입니다.</p>}
      {confirm && row ? (
        <>
          <p>주문은 그대로 두고 예약만 취소할까요?</p>
          <ActionButton size="medium" variant="neutralWeak" onClick={() => setConfirm(false)}>
            돌아가기
          </ActionButton>
          <ActionButton
            size="medium"
            variant="brandSolid"
            onClick={() => save({ at: row.at, version: row.version, cancel: true })}
          >
            예약 취소 확정
          </ActionButton>
        </>
      ) : (
        <>
          {editable && (
            <>
              <label>
                예약 시각 (한국 시간)
                <input type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} />
              </label>
              <label>
                알림 (분 전)
                <input
                  type="number"
                  min="0"
                  max="10080"
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                />
              </label>
              <ActionButton
                variant="brandSolid"
                size="medium"
                disabled={!ready}
                onClick={() =>
                  save({
                    at: at + ":00+09:00",
                    minutes: Number(minutes),
                    version: row?.version ?? 0,
                    cancel: false,
                  })
                }
              >
                {row ? "예약 변경" : "예약 등록"}
              </ActionButton>
            </>
          )}
          {row && (
            <ActionButton size="medium" variant="neutralWeak" onClick={() => setConfirm(true)}>
              예약 취소
            </ActionButton>
          )}
        </>
      )}
    </>
  );
}

const devices = {
  queued: "출력 대기",
  held: "보류",
  unknown: "미확인",
  waiting: "응답 대기",
  printed: "출력됨",
  failed: "실패",
};
function Slips({ entries }: History) {
  const roots = new Map(
    entries.filter((row) => row.action === "original").map((row) => [row.id, row]),
  );
  return (
    <>
      <p>발급 당시 출력 결과와 기기 결과를 따로 표시합니다. 수금 여부는 별도로 확인하세요.</p>
      {!entries.length ? (
        <p>발급 이력이 없습니다.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>용도</th>
              <th>회차</th>
              <th>발급 구분</th>
              <th>주문 개정</th>
              <th>출력 결과</th>
              <th>기기 결과</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((row) => {
              const original = row.original_id ? roots.get(row.original_id) : null;
              const source =
                original?.kind === row.kind ? "원본 " + original.attempt + "회차" : "원본 미확인";
              return (
                <tr key={row.id}>
                  <th scope="row">
                    {{ customer: "고객", kitchen: "주방", delivery: "배달" }[row.kind]}
                  </th>
                  <td>{row.attempt}</td>
                  <td>
                    {row.action === "original"
                      ? "원본"
                      : (row.action === "correction" ? "정정" : "재출력") + " · " + source}
                  </td>
                  <td>{row.version}</td>
                  <td>{{ unknown: "미확인", failed: "실패", printed: "출력됨" }[row.status]}</td>
                  <td>{row.device_status == null ? "조회 불가" : devices[row.device_status]}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </>
  );
}

function Waiting({ desk }: { desk: Desk }) {
  const [selected, choose] = useState<Queue["items"][number]>();
  const [data, set] = useState<Queue | null>();
  const [reload, retry] = useState(0);
  useEffect(() => {
    if (selected) return;
    const controller = new AbortController();
    const { signal } = controller;
    void desk
      .queue(signal)
      .then((result) => {
        if (!signal.aborted) set(result);
      })
      .catch(() => {
        if (!signal.aborted) set(null);
      });
    return () => controller.abort();
  }, [desk, selected, reload]);
  if (selected)
    return (
      <>
        <ActionButton size="medium" variant="neutralWeak" onClick={() => choose(undefined)}>
          목록으로
        </ActionButton>
        <h3>#{selected.number} 예약 관리</h3>
        <Panel desk={desk} order={selected.reservation.ref} mode="예약 관리" />
      </>
    );
  if (data === undefined) return <p role="status">알림 대기 조회 중…</p>;
  return (
    <>
      <p>전체 영업일 · 알림이 이른 순서 · 한국 시간</p>
      {!data ? (
        <p role="alert">예약 대기를 조회할 수 없습니다.</p>
      ) : !data.items.length ? (
        <p>알림 등록을 기다리는 예약이 없습니다.</p>
      ) : (
        <>
          <table>
            <thead>
              <tr>
                <th>주문</th>
                <th>예약 시각</th>
                <th>알림 시각</th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((item) => (
                <tr key={item.reservation.ref}>
                  <td>
                    <ActionButton
                      size="medium"
                      variant="neutralWeak"
                      onClick={() => {
                        set(undefined);
                        choose(item);
                      }}
                    >
                      {item.number}번 예약
                    </ActionButton>
                    {item.cancelled && "주문 취소됨"}
                  </td>
                  <td>{kst(item.reservation.at).replace("T", " ")}</td>
                  <td>{kst(item.reservation.due!).replace("T", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.more && <p>먼저 알릴 50건만 표시합니다. 다른 예약은 주문 상세에서 확인하세요.</p>}
        </>
      )}
      <ActionButton
        size="medium"
        variant="neutralWeak"
        onClick={() => {
          set(undefined);
          retry((n) => n + 1);
        }}
      >
        다시 조회
      </ActionButton>
    </>
  );
}

function Panel({ desk, order, mode }: { desk: Desk; order: string; mode: Mode }) {
  const [state, set] = useState<Booking | History | Evidence | Trail | string>();
  const [reload, retry] = useState(0);
  const life = useRef<AbortController | null>(null);
  const writing = useRef(false);
  useEffect(() => {
    const controller = new AbortController();
    life.current = controller;
    const { signal } = controller;
    set(undefined);
    const read =
      mode === "변경 이력"
        ? desk.trail
        : mode === "수금·알림"
          ? desk.evidence
          : mode === "예약 관리"
            ? desk.reservation
            : desk.history;
    void read(order, signal)
      .then((data) => {
        if (!signal.aborted) set(data);
      })
      .catch(() => {
        if (!signal.aborted) set("조회할 수 없습니다. 권한과 등록 상태를 확인하세요.");
      });
    return () => controller.abort();
  }, [desk, order, mode, reload]);
  async function save(command: RequestBooking) {
    const signal = life.current?.signal;
    if (!signal || signal.aborted || writing.current) return;
    writing.current = true;
    set(undefined);
    try {
      const data = await desk.save(order, signal, command);
      if (!signal.aborted) set(data);
    } catch {
      if (!signal.aborted) set("저장 결과를 확인할 수 없습니다. 변경 전에 다시 조회하세요.");
    } finally {
      writing.current = false;
    }
  }
  if (state === undefined) return <p role="status">최신 상태 확인 중…</p>;
  return (
    <>
      {typeof state === "string" ? (
        <p role="alert">{state}</p>
      ) : mode === "변경 이력" && "items" in state ? (
        <OrderTrail data={state} />
      ) : mode === "수금·알림" && "collection" in state ? (
        <OrderEvidence data={state} />
      ) : mode === "전표 이력" && "entries" in state ? (
        <Slips {...state} />
      ) : mode === "예약 관리" && "reservation" in state ? (
        <Editor item={state} save={save} />
      ) : (
        <p role="alert">조회한 정보가 올바르지 않습니다.</p>
      )}
      <ActionButton size="medium" variant="neutralWeak" onClick={() => retry((n) => n + 1)}>
        다시 조회
      </ActionButton>
    </>
  );
}

export function RegisteredOrder({ desk, order, number }: Props) {
  const [mode, open] = useState<Mode>();
  const [closed, lock] = useState(false);
  useEffect(() => {
    const end = () => lock(true);
    const timer = window.setTimeout(end, Math.min(2147483647, desk.expiresAt - Date.now()));
    desk.logout.addEventListener("abort", end);
    window.addEventListener("pagehide", end);
    return () => {
      clearTimeout(timer);
      desk.logout.removeEventListener("abort", end);
      window.removeEventListener("pagehide", end);
    };
  }, [desk]);
  if (closed || !desk.active()) return null;
  const actions: Mode[] = order ? ["예약 관리"] : ["예약 대기"];
  if (order && desk.showEvidence) actions.push("수금·알림");
  if (order && desk.showTrail) actions.push("변경 이력");
  if (order && desk.showSlips) actions.push("전표 이력");
  return (
    <>
      {!order && desk.showReminders && <ReminderBoard key={desk.session} desk={desk} />}
      {actions.map((name) => (
        <ActionButton
          key={name}
          className="registered-action"
          variant="neutralWeak"
          size="medium"
          onClick={() => open(name)}
        >
          {name}
        </ActionButton>
      ))}
      {mode && actions.includes(mode) && (
        <DialogRoot
          open
          onOpenChange={(next: boolean) => {
            if (!next) open(undefined);
          }}
        >
          <DialogBackdrop />
          <DialogPositioner>
            <DialogContent className="sheet registered-order" aria-labelledby="registered-title">
              <DialogHeader className="sheet__header">
                <DialogTitle id="registered-title">
                  {number ? "#" + number + " " : ""}
                  {mode}
                </DialogTitle>
                <ActionButton size="medium" variant="neutralWeak" onClick={() => open(undefined)}>
                  닫기
                </ActionButton>
              </DialogHeader>
              <DialogBody className="sheet__body">
                {order ? (
                  <Panel key={desk.session + order + mode} desk={desk} order={order} mode={mode} />
                ) : (
                  <Waiting desk={desk} />
                )}
              </DialogBody>
            </DialogContent>
          </DialogPositioner>
        </DialogRoot>
      )}
    </>
  );
}
