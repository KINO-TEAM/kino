import "@seed-design/css/all.css";
import "pretendard/dist/web/variable/pretendardvariable-dynamic-subset.css";
import "../shared/styles/tokens.css";
import { ActionButton as Button } from "@seed-design/react";
import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Ticket, count, numberOf, channel } from "./Ticket";
import { reasons, type Action, type State } from "./model";
import { practice, type PracticePort } from "./store";
import "./screen.css";

const time = (ms: number) => new Date(ms).toLocaleTimeString("ko-KR", { hour12: false });
const labels = { queued: "대기", started: "조리 중", ready: "완료", cancelled: "취소" };
type View = "현재 주문" | "예약" | "처리 이력";

export function Screen({
  kitchen,
  port,
  mirror,
}: {
  kitchen: boolean;
  port: PracticePort;
  mirror?: State;
}) {
  const [local, setState] = useState<State | null>(null);
  const state = mirror ?? local;
  const [now, tick] = useState(Date.now);
  const [view, show] = useState<View>("현재 주문");
  const [error, warn] = useState("");
  const [pending, lock] = useState(false);
  const [selected, select] = useState("");
  const [synced, sync] = useState(0);
  function loaded(data: State) {
    setState(data);
    sync(Date.now());
    tick(Date.now());
  }
  async function refresh(manual = false) {
    try {
      loaded(await port.read());
      if (manual) warn("");
    } catch {
      setState(null);
      warn("연습 데이터를 읽지 못했습니다. 저장 권한을 확인하고 재동기화하거나 초기화하세요.");
    }
  }
  useEffect(() => {
    if (!mirror) void refresh();
    const off = mirror ? undefined : port.subscribe(() => void refresh());
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => {
      off?.();
      clearInterval(timer);
    };
  }, [port, mirror]);
  async function send(action: Action | "reset", question?: string) {
    if (mirror || pending || (question && !window.confirm(question))) return;
    lock(true);
    try {
      loaded(await port.commit(state, action));
      warn("");
      if (action === "reset") {
        show("현재 주문");
        select("");
      }
    } catch {
      await refresh();
      warn("저장하지 못했습니다. 다른 창의 변경 또는 저장 오류입니다. 재동기화 후 확인하세요.");
    } finally {
      lock(false);
    }
  }
  const orders = state?.orders ?? [];
  const active = orders.filter((o) => o.status === "queued" || o.status === "started");
  const cooking = active.filter((o) => o.status === "started").length;
  const queue = active.length - cooking;
  const pies = active.reduce((n, o) => n + count(o.id), 0);
  const bookings = state?.bookings ?? [];
  const due = bookings.filter((b) => !b.cancelled && !b.read && b.at <= now);
  const visible = view === "현재 주문" ? active : orders.filter((o) => !active.includes(o));
  const views: View[] = kitchen ? ["현재 주문", "처리 이력"] : ["현재 주문", "예약", "처리 이력"];
  return (
    <main className={kitchen ? "kds" : "owner"}>
      <header>
        <h1>
          <img src="./favicon.svg" alt="" />
          피자 KINO · {kitchen ? "주방" : "점주"}
        </h1>
        <strong>합성 연습용</strong>
      </header>
      {error && <p role="alert">{error}</p>}
      {state ? (
        <section>
          <div className="summary">
            <div>
              <small>미완료 피자</small>
              <b>{pies}판</b>
            </div>
            <div>
              <small>조리 대기</small>
              <b>{queue}건</b>
            </div>
            <div>
              <small>조리 중</small>
              <b>{cooking}건</b>
            </div>
          </div>
          {!kitchen && (
            <div role="status">
              {due.length > 0 && (
                <Button variant="brandSolid" onClick={() => show("예약")}>
                  예약 알림 {due.length}건 · {due.map((b) => numberOf(b.id)).join(" / ")} 확인하기
                </Button>
              )}
            </div>
          )}
          <nav>
            {views.map((v) => (
              <Button
                key={v}
                aria-pressed={view === v}
                variant={view === v ? "neutralSolid" : "neutralWeak"}
                onClick={() => show(v)}
              >
                {v}{" "}
                {v === "예약"
                  ? bookings.filter((b) => !b.cancelled).length
                  : v === "현재 주문"
                    ? active.length
                    : orders.length - active.length}
              </Button>
            ))}
          </nav>
          {view === "예약" ? (
            <>
              <p>
                예약 시각에 이 화면에서만 알립니다. 예약 변경은 주방 주문에 영향을 주지 않습니다.
              </p>
              {bookings.map(({ id, at, cancelled, read }) => (
                <article className="booking" key={id}>
                  <h2>
                    {numberOf(id)} {channel(id)} · {time(at)}
                  </h2>
                  <p>
                    {cancelled
                      ? "예약 취소됨"
                      : read
                        ? "읽음"
                        : at <= now
                          ? "● 예약 시간입니다"
                          : Math.ceil((at - now) / 1000) + "초 후 알림"}
                  </p>
                  {!cancelled && (
                    <>
                      {!read && at <= now && (
                        <Button
                          variant="brandSolid"
                          disabled={pending}
                          onClick={() => send({ type: "read", id })}
                        >
                          읽음 처리
                        </Button>
                      )}
                      <div className="controls">
                        {[1, 10].map((m) => (
                          <Button
                            key={m}
                            variant="neutralWeak"
                            disabled={pending}
                            onClick={() =>
                              send({ type: "reschedule", id, at: Date.now() + m * 60000 })
                            }
                          >
                            {m}분 뒤로 변경
                          </Button>
                        ))}
                        <Button
                          variant="neutralWeak"
                          disabled={pending}
                          onClick={() =>
                            send(
                              { type: "cancelBooking", id },
                              numberOf(id) + " 예약 알림을 취소할까요?",
                            )
                          }
                        >
                          예약 취소
                        </Button>
                      </div>
                    </>
                  )}
                </article>
              ))}
            </>
          ) : (
            <div className="board">
              {!visible.length && <p>남은 주문이 없습니다. 처리 이력에서 전표를 확인하세요.</p>}
              {visible.map((order) => {
                const { id, status } = order;
                const open = selected === id;
                return (
                  <div className="slot" key={id}>
                    {!kitchen && (
                      <Button
                        variant="neutralWeak"
                        aria-expanded={open}
                        onClick={() => select(open ? "" : id)}
                      >
                        <span>
                          {numberOf(id)} {channel(id)}
                        </span>
                        <span>
                          {count(id)}판 · {labels[status]} {open ? "−" : "＋"}
                        </span>
                      </Button>
                    )}
                    {(kitchen || open) && (
                      <Ticket order={order} now={now}>
                        {mirror ? null : kitchen && view === "현재 주문" ? (
                          <div className="controls">
                            {status === "queued" ? (
                              <Button
                                variant="brandSolid"
                                disabled={pending}
                                onClick={() => send({ type: "start", id })}
                              >
                                조리 시작
                              </Button>
                            ) : (
                              <Button
                                variant="neutralSolid"
                                disabled={pending}
                                onClick={() =>
                                  send({ type: "finish", id }, numberOf(id) + " 조리를 완료할까요?")
                                }
                              >
                                조리 완료
                              </Button>
                            )}
                          </div>
                        ) : status === "queued" ? (
                          <div>
                            <p>주문 취소 · 사유 선택 후 점주 확인</p>
                            <div className="controls">
                              {reasons.map((reason) => (
                                <Button
                                  key={reason}
                                  variant="neutralWeak"
                                  disabled={pending}
                                  onClick={() =>
                                    send(
                                      { type: "cancel", id, reason },
                                      numberOf(id) +
                                        " 주문을 ‘" +
                                        reason +
                                        "’ 사유로 취소할까요? 연습용 점주 확인이며 외부 앱에는 전송되지 않습니다.",
                                    )
                                  }
                                >
                                  {reason}
                                </Button>
                              ))}
                            </div>
                          </div>
                        ) : (
                          <p>
                            {order.reason && "취소 사유 · " + order.reason + " / "}
                            {view === "처리 이력"
                              ? "처리 종료 · 다시 조리할 수 없습니다"
                              : "조리를 시작해 연습 화면에서 취소할 수 없습니다"}
                          </p>
                        )}
                      </Ticket>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </section>
      ) : (
        !error && <p>연습 주문을 불러오는 중…</p>
      )}
      {!mirror && (
        <footer>
          <p>이 브라우저에만 저장 · 실주문 및 외부 전송 없음</p>
          <p>
            {synced ? "마지막 조회 " + time(synced) : "조회 전"} ·{" "}
            <a
              href={kitchen ? "?practice=owner" : "?practice=kitchen"}
              target="_blank"
              rel="noreferrer"
            >
              {kitchen ? "점주" : "주방"} 새 창 ↗
            </a>
          </p>
          <div className="controls">
            <Button variant="neutralWeak" disabled={pending} onClick={() => refresh(true)}>
              재동기화
            </Button>
            <Button
              variant="neutralWeak"
              disabled={pending}
              onClick={() => send("reset", "두 화면의 연습 기록을 모두 초기화할까요?")}
            >
              연습 초기화
            </Button>
          </div>
        </footer>
      )}
    </main>
  );
}
export function mount(kitchen: boolean) {
  document.title = kitchen ? "주방 연습 · 피자 KINO" : "점주 연습 · 피자 KINO";
  createRoot(document.getElementById("root")!).render(<Screen kitchen={kitchen} port={practice} />);
}
