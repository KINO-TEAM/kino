import { CalloutContent, CalloutDescription, CalloutRoot } from "@seed-design/react";
import type { ReactNode } from "react";
import { ApiError, NetworkError } from "./api/client";

const ICONS = {
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  check: "M5 12.5l4.5 4.5L19 7",
  alert:
    "M12 8v5M12 16.5v.5M10.3 3.9L2.4 18a2 2 0 001.7 3h15.8a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z",
  close: "M6 6l12 12M18 6L6 18",
  refresh: "M20 11a8 8 0 10-2.3 5.7M20 5v6h-6",
  receipt: "M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6",
  cart: "M3 4h2l2.4 11.2a1 1 0 001 .8h9.2a1 1 0 001-.8L20 8H6.2M9 20h.01M17 20h.01",
  left: "M15 5l-7 7 7 7",
  right: "M9 5l7 7-7 7",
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
