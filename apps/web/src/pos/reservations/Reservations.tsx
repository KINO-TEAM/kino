import { ActionButton } from "@seed-design/react";
import type { Draft } from "../OrderScreen";
import { OrderWindow } from "../OrderWindow";
import "./reservations.css";
export type Reservation = { id: number; date: string; draft: Draft; summary: string };
export function Reservations({
  rows,
  now,
  close,
  open,
  cancel,
  busy,
}: {
  rows: Reservation[];
  now: Date;
  close: () => void;
  open: (r: Reservation, convert: boolean) => void;
  cancel: (id: number) => void;
  busy: (id: number) => boolean;
}) {
  return (
    <OrderWindow
      title="예약 주문 · Mock"
      geometryKey="reservations"
      controls={
        <button type="button" className="owin__btn" onClick={close}>
          예약 목록 닫기
        </button>
      }
    >
      <section className="reservations">
        <p>새 주문서에서 연습 예약을 선택하세요. 새로고침하면 예약이 사라집니다.</p>
        {!rows.length && <p>예약이 없습니다.</p>}
        {[...rows]
          .sort((a, b) => a.date.localeCompare(b.date))
          .map((r) => (
            <article key={r.id}>
              <div>
                <strong>
                  {Date.parse(r.date) <= now.getTime() ? "시간 도래 · " : ""}
                  {r.date.replace("T", " ")} · #{r.id}
                </strong>
                <div>{r.summary}</div>
              </div>
              {busy(r.id) ? (
                <ActionButton size="small" onClick={() => open(r, false)}>
                  작성 중인 주문서 보기
                </ActionButton>
              ) : (
                <>
                  <ActionButton size="small" variant="neutralWeak" onClick={() => open(r, false)}>
                    수정
                  </ActionButton>
                  <ActionButton
                    size="small"
                    variant="neutralWeak"
                    onClick={() => {
                      if (
                        window.confirm(
                          r.date.replace("T", " ") + " 예약 #" + r.id + "을 취소할까요?",
                        )
                      )
                        cancel(r.id);
                    }}
                  >
                    예약 취소
                  </ActionButton>
                  <ActionButton size="small" onClick={() => open(r, true)}>
                    주문 전환
                  </ActionButton>
                </>
              )}
            </article>
          ))}
      </section>
    </OrderWindow>
  );
}
