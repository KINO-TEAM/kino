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
