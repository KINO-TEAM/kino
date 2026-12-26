import { createContext, useContext, useLayoutEffect, useState } from "react";
import type { ClosingResult } from "../shared/api/types";

type Disclosure = "totals" | "orders";
type OwnerCheck = Readonly<{
  store: string;
  actor: string;
  epoch: number;
  day: string;
  verified: boolean;
  expiresAt: number;
}>;

// Only the synthetic test wrapper supplies access transitions. No credentials.
export type ClosingSession = Readonly<{
  store: string;
  actor: string;
  status: "challenge" | "expired" | "verified" | "revoked";
  epoch: number;
  disclosure?: Disclosure;
  confirm: () => void;
  source?: Readonly<{
    day: string;
    pin: OwnerCheck | null;
    read: (limit: Disclosure) => Promise<ClosingResult>;
  }>;
}>;
export const PracticeAccess = createContext<ClosingSession | null>(null);

export function locked(session: ClosingSession | null, store: string) {
  if (!session) return false;
  if (session.status !== "verified" || session.store !== store) return true;
  if (!session.source) return false;
  const { day, pin } = session.source;
  return (
    pin?.verified !== true ||
    !session.actor ||
    pin.actor !== session.actor ||
    pin.store !== store ||
    pin.epoch !== session.epoch ||
    day !== "2026-01-02" ||
    pin.day !== day ||
    !Number.isSafeInteger(pin.expiresAt) ||
    pin.expiresAt <= Date.now()
  );
}

const closed: ClosingSession = {
  store: "",
  actor: "",
  epoch: 0,
  status: "revoked",
  confirm: () => {},
};

export function useClosingSession() {
  const value = useContext(PracticeAccess);
  const session = import.meta.env.MODE === "test" ? value : null;
  // Losing a bound source must not switch the dialog or sales header to the unguarded demo.
  const [bound, setBound] = useState(!!session?.source);
  if (session?.source && !bound) setBound(true);
  const expires = session?.source?.pin?.expiresAt;
  const [, refresh] = useState(0);
  useLayoutEffect(() => {
    if (expires === undefined || !Number.isSafeInteger(expires)) return;
    let timer: ReturnType<typeof setTimeout>;
    const schedule = () => {
      const remaining = expires - Date.now();
      if (remaining <= 0) refresh((n) => n + 1);
      else timer = setTimeout(schedule, Math.min(remaining, 2147483647));
    };
    schedule();
    return () => clearTimeout(timer);
  }, [expires]);
  return bound && !session?.source ? closed : session;
}
