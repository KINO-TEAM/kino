import type { Money } from "./api/types";

const wonFormat = new Intl.NumberFormat("ko-KR");
const timeFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** 서버가 준 금액을 그대로 "21,900원"으로 쓴다. 계산하지 않는다. */
export function formatWon(money: Money): string {
  return `${wonFormat.format(money.amount)}원`;
}

/** 서버가 준 추가 금액 표시. 0원이면 빈 문자열. */
export function formatDelta(money: Money): string {
  return money.amount === 0 ? "" : `+${formatWon(money)}`;
}

/** 서버 시각을 한국 시간 "13:05"로 쓴다(ADR-005: 화면은 한국 시간). */
export function formatTime(timestamp: string): string {
  return timeFormat.format(new Date(timestamp));
}

export function formatBusinessDate(date: string): string {
  const [, month, day] = date.split("-");
  return `${Number(month)}월 ${Number(day)}일`;
}

/** 주문 후 지난 시간 "방금", "12분 전", "1시간 5분 전". 보여 주기만 하고 기록에 쓰지 않는다. */
export function formatElapsed(timestamp: string, now: Date): string {
  const minutes = Math.max(0, Math.floor((now.getTime() - new Date(timestamp).getTime()) / 60000));
  if (minutes < 1) return "방금";
  if (minutes < 60) return `${minutes}분 전`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest ? `${hours}시간 ${rest}분 전` : `${hours}시간 전`;
}
