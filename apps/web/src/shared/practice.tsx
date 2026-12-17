import { createContext, useContext } from "react";

/** 연습 모드(가짜 백엔드)에서만 있는 도구. 실제 서버에서는 null이다. */
export interface Practice {
  loadDemoOrders: () => number;
  clearOrders: () => void;
}

export const PracticeContext = createContext<Practice | null>(null);

export function usePractice(): Practice | null {
  return useContext(PracticeContext);
}
