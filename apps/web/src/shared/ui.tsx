import { CalloutContent, CalloutDescription, CalloutRoot } from "@seed-design/react";
import type { ReactNode } from "react";
import { ApiError, NetworkError } from "./api/client";

const ICONS = {
  move: "M12 2v20M2 12h20M8 6l4-4 4 4M8 18l4 4 4-4M6 8l-4 4 4 4M18 8l4 4-4 4",
  grid: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  pizza: "M3 3a18 18 0 0 1 18 18L3 3Zm0 0v18h18M3 7a14 14 0 0 1 14 14M7 15h1m3 3h1",
  arrow: "M6 18 18 6M6 6h12v12",
  send: "M12 20V4m-7 7 7-7 7 7",
  chart: "M4 20h16M6 16v-5m6 5V4m6 12V8",
  bike: "M7 17a3 3 0 1 1-6 0 3 3 0 1 1 6 0m16 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0M4 17l5-8h8M6 6h4m-2 3 5 8h-3m10 0L15 4h-3",
  bag: "M4 8h16l1 13H3zM9 10V6a3 3 0 0 1 6 0v4",
  expand: "M4 4h16v16H4z",
  restore: "M4 8h12v12H4zM8 8V4h12v12h-4",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7",
  alert:
    "M12 8v5M12 16.5v.5M10.3 3.9L2.4 18a2 2 0 001.7 3h15.8a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
  close: "M6 6l12 12M18 6L6 18",
  refresh: "M20 11a8 8 0 10-2.3 5.7M20 5v6h-6",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  left: "M15 5l-7 7 7 7",
  down: "M6 9l6 6 6-6",
  gear: "M12 15.5a3.5 3.5 0 100-7 3.5 3.5 0 000 7zM19.4 13a7.6 7.6 0 000-2l2-1.6-2-3.4-2.4 1a7.4 7.4 0 00-1.7-1L15 3.5h-4l-.4 2.5a7.4 7.4 0 00-1.7 1l-2.4-1-2 3.4L6.6 11a7.6 7.6 0 000 2l-2 1.6 2 3.4 2.4-1a7.4 7.4 0 001.7 1l.4 2.5h4l.4-2.5a7.4 7.4 0 001.7-1l2.4 1 2-3.4z",
  right: "M9 5l7 7-7 7",
  phone: "M5 4h4l2 5-2.5 1.5a11 11 0 005 5L15 13l5 2v4a2 2 0 01-2 2A16 16 0 013 6a2 2 0 012-2",
  user: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21a8 8 0 0116 0",
  search: "M11 18a7 7 0 100-14 7 7 0 000 14zM20 20l-4-4",
  back: "M9 6h11a1 1 0 011 1v10a1 1 0 01-1 1H9l-6-6zM12 10l4 4M16 10l-4 4",
  pin: "M12 21s7-6.2 7-12a7 7 0 10-14 0c0 5.8 7 12 7 12zM12 11.5a2.5 2.5 0 100-5 2.5 2.5 0 000 5z",
} as const;

export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={ICONS[name]} />
    </svg>
  );
}

export function Stepper({
  value,
  onChange,
  min = 0,
  max = 99,
  label,
  size = "md",
  disabled = false,
}: {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  label: string;
  size?: "sm" | "md";
  disabled?: boolean;
}) {
  return (
    <div className={`stepper stepper--${size}`} role="group" aria-label={`${label} 수량`}>
      <button
        type="button"
        className="stepper__btn"
        aria-label={`${label} 하나 빼기`}
        disabled={disabled || value <= min}
        onClick={() => onChange(value - 1)}
      >
        <Icon name="minus" />
      </button>
      <span className="stepper__value" aria-live="polite">
        {value}
      </span>
      <button
        type="button"
        className="stepper__btn"
        aria-label={`${label} 하나 더하기`}
        disabled={disabled || value >= max}
        onClick={() => onChange(value + 1)}
      >
        <Icon name="plus" />
      </button>
    </div>
  );
}

/** 오류를 "무엇이 안 됐고 어떻게 하면 되는지"로 보여 준다. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.problem.detail;
  if (error instanceof NetworkError)
    return "서버에 연결하지 못했어요. 연결을 확인하고 다시 시도해 주세요.";
  return "알 수 없는 오류가 났어요. 다시 시도해 주세요.";
}

/** 안내·오류 한 줄. SEED Callout 위에 글자를 얹는다. 색만으로 구분하지 않게 아이콘을 함께 쓴다. */
export function Notice({
  tone,
  children,
  action,
}: {
  tone: "error" | "warn" | "done";
  children: ReactNode;
  action?: ReactNode;
}) {
  const icon: IconName = tone === "done" ? "check" : "alert";
  const seedTone = tone === "done" ? "positive" : tone === "warn" ? "warning" : "critical";
  return (
    <CalloutRoot tone={seedTone} className="notice" role={tone === "done" ? "status" : "alert"}>
      <Icon name={icon} size={18} />
      <CalloutContent>
        <CalloutDescription>{children}</CalloutDescription>
      </CalloutContent>
      {action}
    </CalloutRoot>
  );
}
