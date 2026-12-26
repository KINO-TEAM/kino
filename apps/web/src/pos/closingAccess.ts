import { createContext, useContext } from "react";

// Only the synthetic test wrapper supplies access transitions. No credentials.
export type ClosingSession = Readonly<{
  store: string;
  actor: string;
  status: "challenge" | "expired" | "verified" | "revoked";
  epoch: number;
  disclosure?: "totals" | "orders";
  confirm: () => void;
}>;
export const PracticeAccess = createContext<ClosingSession | null>(null);
export function useClosingSession() {
  const session = useContext(PracticeAccess);
  return import.meta.env.MODE === "test" ? session : null;
}
export function locked(session: ClosingSession | null, store: string) {
  return session !== null && (session.status !== "verified" || session.store !== store);
}
