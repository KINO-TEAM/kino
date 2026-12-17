import { useEffect, useState } from "react";

/** 화면 표시용 현재 시각(시계·경과 시간). 업무 기록에는 서버 시각만 쓴다(ADR-005). */
export function useNow(intervalMs = 30_000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
  return now;
}
