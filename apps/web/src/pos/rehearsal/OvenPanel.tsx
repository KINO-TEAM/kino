import { useReducer, useState } from "react";
import { ActionButton } from "@seed-design/react";
import { Oven, type Route } from "./oven";

const routes: Record<Route, string> = {
  platform: "플랫폼 배달 · 앱",
  agency: "가게배달 · 지원 대행사",
  internal: "전화 포장·홀 · 내부",
  app_pickup: "앱 픽업 · 승인 앱",
  unsupported: "배달 책임 미확인",
};
const state = {
  idle: "통지 전",
  sent: "모의 수신 확인",
  unknown: "응답 유실 · 대조 필요",
  waiting: "재시도 대기",
  manual: "전송 중지 · 직원 확인 필요",
  internal: "내부 준비 표시",
};
const stamp = (time: number | null) =>
  time === null ? "—" : new Date(18 * 3600000 + time * 1000).toISOString().slice(11, 19);
const sample = (route: Route, number: "42" | "43" = "42") =>
  new Oven(
    "synthetic-A",
    "00000000-0000-4000-8000-0000000000" + number,
    number === "42" ? 2 : 0,
    route,
    () => 0.5,
  );

export function OvenPanel() {
  const [o, set] = useState(() => sample("platform"));
  const [, draw] = useReducer((x) => x + 1, 0);
  const run = (op: () => void) => () => {
    op();
    draw();
  };
  const ticket = o.ticket();
  const stopped = o.cancelled || o.needsReview;
  const disabled = stopped || o.actual !== null;
  const sampleLocked = disabled || o.inserted !== null || o.now !== 0;
  const number = o.pies === 0 ? "43" : "42";
  return (
    <div className="rh-layout">
      <section className="rh-card">
        <label>
          합성 주문
          <select
            value={number}
            disabled={sampleLocked}
            onChange={(e) => set(sample(o.route, e.target.value === "43" ? "43" : "42"))}
          >
            <option value="42">42번 · 피자 2판</option>
            <option value="43">43번 · 피자 없는 주문</option>
          </select>
        </label>
        <p>합성 시계 {stamp(o.now)} · 외부 발송 없음</p>
        <label>
          배달 책임과 목적지
          <select
            value={o.route}
            disabled={sampleLocked}
            onChange={(e) => set(sample(e.target.value as Route, number))}
          >
            {Object.entries(routes).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <ActionButton
          disabled={disabled || o.inserted !== null || !o.pies}
          onClick={run(() => o.insert())}
        >
          마지막 판 투입
        </ActionButton>
        <ActionButton
          disabled={disabled || o.due === null || o.now >= o.due || o.lastExtension === o.now}
          onClick={run(() => o.extend(String(o.now), ticket, 120))}
        >
          2분 연장
        </ActionButton>
        <ActionButton disabled={!o.canComplete()} onClick={run(() => o.staff())}>
          직원 완료
        </ActionButton>
        <ActionButton disabled={disabled} onClick={run(() => o.cancel())}>
          합성 주문 취소
        </ActionButton>
        <ActionButton onClick={() => set(sample(o.route, number))}>시연 초기화</ActionButton>
      </section>
      <section className="rh-card">
        <h3>주방 부하 · 주문 단위 추정</h3>
        {["제조 대기", "오븐", "포장 대기", "완료 추정·확인 없음"].map((name, i) => (
          <div className="rh-row" key={name}>
            <span>{name}</span>
            <b>{o.load()[i]}판</b>
          </div>
        ))}
        {o.pies ? (
          <p>투입 {stamp(o.inserted)} · 예상 출구는 투입 4분 30초 뒤</p>
        ) : (
          <p>오븐 타이머 없이 직원이 완료합니다.</p>
        )}
        <p>
          통지 예정 {disabled ? "—" : stamp(o.due)} · 만료 {stamp(o.elapsedAt)}
        </p>
        <p>직원 실측 {stamp(o.actual)}</p>
        {[1, 5].map((n) => (
          <ActionButton key={n} onClick={run(() => o.advance(n * 60))}>
            {n}분 진행
          </ActionButton>
        ))}
      </section>
      <section className="rh-card">
        <h3>모의 준비 통지</h3>
        <label>
          모의 채널 결과
          <select
            value={o.outcome}
            onChange={(e) => {
              o.outcome = e.target.value as Oven["outcome"];
              draw();
            }}
          >
            <option value="ok">수신 확인</option>
            <option value="temporary">일시 실패</option>
            <option value="lost">응답 유실</option>
            <option value="denied">권한 거부</option>
          </select>
        </label>
        <strong role={o.status === "manual" ? "alert" : "status"}>
          {o.cancelled ? "취소됨 · " : ""}
          {state[o.status]}
        </strong>
        <p>
          시도 {o.attempts.length}회 · 다음 재시도 {stamp(o.retryAt)}
        </p>
        {o.status === "unknown" && (
          <>
            <ActionButton onClick={run(() => o.reconcile("confirmed"))}>
              상대 수신 확인
            </ActionButton>
            <ActionButton onClick={run(() => o.reconcile("unavailable"))}>대조 불가</ActionButton>
          </>
        )}
      </section>
    </div>
  );
}
