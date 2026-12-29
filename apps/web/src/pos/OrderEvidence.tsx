import type { Evidence } from "../shared/api/desk";
import { formatWonAmount } from "../shared/format";

const labels = {
  none: "통지 기록 없음",
  waiting: "알림 시각 대기",
  cancelled: "예약 취소",
  unavailable: "기기 수신 기록 조회 불가",
  queued: "발송 대기",
  sending: "처리 중",
  retry: "재시도 대기",
  unknown: "전송 결과 미확인",
  manual: "수동 확인 필요",
  confirmed: "전송 확인",
};
const status = {
  app_prepaid: "앱 선결제",
  confirmed: "수금 완료",
  partial: "부분 수금",
  unpaid: "미수금",
};
function guide(state: keyof typeof labels) {
  if (state === "manual")
    return (
      <p role="status">직원이 원래 채널의 기록과 직접 대조하세요. 여기서는 재전송하지 않습니다.</p>
    );
  if (state === "unknown")
    return <p role="status">재전송하지 말고 먼저 ‘다시 조회’로 기록을 확인하세요.</p>;
  return null;
}
export function OrderEvidence({ data }: { data: Evidence }) {
  const { ready, reminder } = data;
  return (
    <>
      <h3>{status[data.collection]}</h3>
      <p>
        주문 영업일 {data.order_day} · 주문 개정 {data.version} · 수금 개정{" "}
        {data.collection_version}
      </p>
      <p>
        주문 합계 {formatWonAmount(data.total)} · 미수 잔액 {formatWonAmount(data.outstanding)}
      </p>
      {data.collection === "app_prepaid" ? (
        <p>앱 선결제는 매장 직접 수금에 포함되지 않습니다.</p>
      ) : !data.history.length ? (
        <p>직접 수금 기록이 없습니다.</p>
      ) : (
        <>
          <table aria-label="수금 이력">
            <thead>
              <tr>
                <th>수금일</th>
                <th>수단</th>
                <th>금액</th>
                <th>상태</th>
              </tr>
            </thead>
            <tbody>
              {data.history.map((line, index) => (
                <tr key={index}>
                  <td>{line.collected}</td>
                  <td>{line.method === "cash" ? "현금" : "외부 카드"}</td>
                  <td>
                    {line.effective ? (
                      formatWonAmount(line.amount)
                    ) : (
                      <s>{formatWonAmount(line.amount)}</s>
                    )}
                  </td>
                  <td>{!line.effective ? "정정 전" : line.corrected ? "정정 반영" : "반영"}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>정정 전 금액은 제외합니다. 외부 카드 기록은 매장에서 확인한 금액입니다.</p>
        </>
      )}
      <h3>준비 통지</h3>
      <p>
        {labels[ready.state]} · 제조 개정 {ready.version} · 전송 시도 {ready.attempts}회
      </p>
      {guide(ready.state)}
      <h3>예약 알림</h3>
      {!reminder ? (
        <p>예약 기록 없음</p>
      ) : (
        <>
          <p>
            {labels[reminder.state]} · 예약 개정 {reminder.version}
          </p>
          {guide(reminder.state)}
          {reminder.received_at ? (
            <p>
              기기 수신{" "}
              {new Date(Date.parse(reminder.received_at) + 32400000)
                .toISOString()
                .slice(0, 16)
                .replace("T", " ")}{" "}
              (한국 시간)
            </p>
          ) : (
            !["waiting", "cancelled", "unavailable"].includes(reminder.state) && (
              <p>기기 수신 미확인</p>
            )
          )}
        </>
      )}
      <p>저장된 기록만 조회합니다. 전송 확인은 배차나 고객 수신을 뜻하지 않습니다.</p>
    </>
  );
}
