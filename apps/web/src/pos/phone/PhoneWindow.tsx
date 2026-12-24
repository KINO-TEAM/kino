import { useRef, useState } from "react";
import { ActionButton } from "@seed-design/react";
import { useApi } from "../../shared/api/context";
import { formatPhone, formatTime } from "../../shared/format";
import { OrderWindow } from "../OrderWindow";
import "./phone.css";

type Call = {
  id: number;
  phone: string;
  time: string;
  name: string;
  status: string;
  sheet?: number;
};
export function useCalls() {
  const api = useApi();
  const next = useRef(0);
  const [calls, setCalls] = useState<Call[]>([]);
  const [visible, show] = useState(false);
  const [selected, select] = useState<number | null>(null);
  function update(id: number, patch: Partial<Call>) {
    setCalls((rows) => rows.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  }
  function receive(number: string) {
    const phone = number.replace(/\D/g, "");
    const id = ++next.current;
    const call = { id, phone, time: new Date().toISOString(), name: "조회 중", status: "수신" };
    setCalls((rows) => [call, ...rows]);
    api.searchCustomers(phone).then(
      (list) => {
        const customer = list.find((c) => c.phone === phone);
        update(id, { name: customer ? customer.name || "이름 없음" : "미등록" });
      },
      () => update(id, { name: "조회 실패" }),
    );
    return id;
  }
  return { calls, visible, show, selected, select, receive, update, clear: () => setCalls([]) };
}

export function PhoneWindow({
  queue,
  ring,
  onOpen,
}: {
  queue: ReturnType<typeof useCalls>;
  ring: () => string;
  onOpen: (call: Call) => void;
}) {
  return (
    <OrderWindow
      title="전화 대기창"
      geometryKey="phone"
      controls={
        <button
          type="button"
          className="owin__btn"
          aria-label="전화 대기창 닫기"
          onClick={() => queue.show(false)}
        >
          닫기
        </button>
      }
    >
      <PhoneList queue={queue} ring={ring} onOpen={onOpen} />
    </OrderWindow>
  );
}
export function PhoneList({
  queue,
  ring,
  onOpen,
}: {
  queue: ReturnType<typeof useCalls>;
  ring: () => string;
  onOpen: (call: Call) => void;
}) {
  return (
    <div className="phone-list">
      <header>
        <strong>Mock · 연습 전화 {queue.calls.length}건</strong>
        <ActionButton size="large" variant="brandSolid" onClick={() => queue.receive(ring())}>
          가상 전화 수신
        </ActionButton>
      </header>
      <div className="phone-scroll">
        <table>
          <thead>
            <tr>
              <th>수신 시각</th>
              <th>발신번호</th>
              <th>고객명</th>
              <th>처리상태 (수동)</th>
            </tr>
          </thead>
          <tbody>
            {queue.calls.map((call) => (
              <tr key={call.id}>
                <td colSpan={3}>
                  <button type="button" onClick={() => onOpen(call)}>
                    <time dateTime={call.time}>{formatTime(call.time)}</time>
                    <strong>{formatPhone(call.phone)}</strong>
                    <span>{call.name}</span>
                  </button>
                </td>
                <td>
                  <select
                    aria-label={`전화 ${call.id} 처리상태`}
                    value={call.status}
                    onChange={(e) => queue.update(call.id, { status: e.target.value })}
                  >
                    <option>수신</option>
                    <option>부재중</option>
                    <option>처리완료</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!queue.calls.length && <p>수신 내역 없음</p>}
      </div>
    </div>
  );
}
