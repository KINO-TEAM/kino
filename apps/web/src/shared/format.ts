import type { Money } from "./api/types";

const wonFormat = new Intl.NumberFormat("ko-KR");
const timeFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

/** 서버가 준 금액을 그대로 "21,900원"으로 쓴다. 계산하지 않는다. */
export function formatWonAmount(amount: number): string {
  return `${wonFormat.format(amount)}원`;
}

export function formatWon(money: Money): string {
  return formatWonAmount(money.amount);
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

/** 숫자만 있는 번호를 "010-0000-1234", "0500-0000-1234"처럼 끊어 쓴다. 표시만 한다. */
export function formatPhone(digits: string): string {
  const d = digits.replace(/\D/g, "");
  if (d.length === 11) return `${d.slice(0, 3)}-${d.slice(3, 7)}-${d.slice(7)}`;
  if (d.length === 12) return `${d.slice(0, 4)}-${d.slice(4, 8)}-${d.slice(8)}`;
  if (d.length === 10 && d.startsWith("02")) return `02-${d.slice(2, 6)}-${d.slice(6)}`;
  if (d.length === 10) return `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}`;
  if (d.length > 7) return `${d.slice(0, 3)}-${d.slice(3, 7)}-${d.slice(7)}`;
  if (d.length > 3) return `${d.slice(0, 3)}-${d.slice(3)}`;
  return d;
}

const dayFormat = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  month: "numeric",
  day: "numeric",
});

/** "12. 15." 대신 "12/15"로 짧게. */
export function formatDay(timestamp: string): string {
  const parts = dayFormat.formatToParts(new Date(timestamp));
  const month = parts.find((p) => p.type === "month")?.value;
  const day = parts.find((p) => p.type === "day")?.value;
  return `${month}/${day}`;
}

export const FULFILLMENT_LABEL = { delivery: "배달", takeout: "포장", dine_in: "홀" } as const;

/** ⚠️ 결제 방식 값 목록은 임시(계약 3-3절). */
export const PAYMENT_LABEL = {
  card: "카드",
  cash: "현금",
  transfer: "이체",
  platform_prepaid: "선결제",
  other: "기타",
} as const;
