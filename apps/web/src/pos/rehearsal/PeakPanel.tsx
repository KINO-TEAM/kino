import { ActionButton } from "@seed-design/react";
import { loadAt, notice, stages } from "./peak";

const start = 18 * 60 + 30;
function clock(minutes: number) {
  return [Math.floor(minutes / 60), minutes % 60].map((n) => String(n).padStart(2, "0")).join(":");
}
const validFor = 3;
const snapshot = (observed: number) =>
  loadAt("A", observed, [
    { store: "A", order: "40", version: 1, stage: "제조", pies: 3, since: observed - 12 },
    { store: "A", order: "41", version: 2, stage: "오븐", pies: 2, since: observed - 3 },
    { store: "A", order: "42", version: 3, stage: "포장", pies: 1, since: observed - 1 },
  ]);

const required = ["44번 미접수", "43번 배차 실패", "45번 예약 임박"];
type Practice = {
  threshold: number | null;
  declined: boolean;
  elapsed: number;
  continuous: number;
};
export const startPeak: Practice = { threshold: null, declined: false, elapsed: 0, continuous: 0 };

export function PeakPanel({
  practice,
  update,
}: {
  practice: Practice;
  update: (next: Practice) => void;
}) {
  const { elapsed, threshold, declined, continuous } = practice;
  const observed = start + continuous;
  const load = snapshot(observed);
  const total = stages.reduce((n, stage) => n + load[stage].pies, 0);
  const level = total < 3 ? "여유" : total < 6 ? "보통" : "혼잡";
  const expired = elapsed >= validFor;
  const { suggest, alerts } = notice({
    load,
    observed,
    validFor,
    required,
    peak: true,
    ordinary: ["메뉴 정리 제안"],
    threshold,
    declined,
    now: observed + elapsed,
  });
  return (
    <div className="rh-layout">
      <section className="rh-card">
        <h3>미완료 피자</h3>
        <div className="rh-row">
          <strong className="rh-total">{total}판</strong>
          <span>{clock(observed)} 기준</span>
        </div>
        <table aria-label="단계별 피자 대기">
          <thead>
            <tr>
              <th>단계</th>
              <th>판수</th>
              <th>최장 대기</th>
            </tr>
          </thead>
          <tbody>
            {stages.map((stage) => (
              <tr key={stage}>
                <th scope="row">{stage}</th>
                <td>{load[stage].pies}판</td>
                <td>{load[stage].wait}분</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          합성 매장 A · {level} {continuous}분 · 포장은 직원 확인 전 추정치예요.
        </p>
      </section>
      <section className="rh-card">
        <h3>필수 알림</h3>
        {alerts.map((alert) => (
          <strong className="rh-reminder" key={alert}>
            {alert}
          </strong>
        ))}
        <p>피크 시간에는 일반 제안을 보류해요.</p>
      </section>
      <section className="rh-card">
        <h3>혼잡 대응 연습</h3>
        <label>
          혼잡 제안 기준
          <select
            value={threshold ?? ""}
            onChange={(e) => update({ ...practice, threshold: Number(e.target.value) || null })}
          >
            <option value="">꺼짐</option>
            <option value="6">미완료 6판 이상</option>
          </select>
        </label>
        <div role="status" aria-label="혼잡 대응">
          {expired
            ? `${clock(observed + elapsed)} · 근거 만료`
            : declined
              ? "이번 제안을 거절했어요."
              : suggest
                ? continuous >= 10
                  ? "혼잡이 10분 이상 이어졌어요. 접수 일시중지를 검토해 주세요."
                  : "조리시간 연장을 검토해 주세요."
                : threshold === null
                  ? "제안 꺼짐"
                  : "제안 기준 미달"}
        </div>
        {suggest && (
          <ActionButton onClick={() => update({ ...practice, declined: true })}>
            이번 제안 거절
          </ActionButton>
        )}
        <p>연습 기준은 {validFor}분간 유효해요. 실제 영업 상태는 바뀌지 않아요.</p>
        <div className="rh-row">
          <ActionButton
            variant="neutralWeak"
            disabled={expired || continuous >= 10}
            onClick={() => update({ ...practice, continuous: continuous + 2 })}
          >
            2분 뒤 같은 대기량 확인
          </ActionButton>
          <ActionButton
            variant="neutralWeak"
            disabled={expired}
            onClick={() => update({ ...practice, elapsed: validFor })}
          >
            {validFor}분 진행
          </ActionButton>
          <ActionButton variant="neutralWeak" onClick={() => update(startPeak)}>
            처음부터 연습
          </ActionButton>
        </div>
      </section>
    </div>
  );
}
