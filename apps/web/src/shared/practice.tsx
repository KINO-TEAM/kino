import { createContext, useContext } from "react";

import type { Order, OrderPage, OrderListQuery, Uuid } from "./api/types";

type Size = "R" | "L" | "F";
export interface PizzaSets {
  flavorGroupId: Uuid;
  sizes: Record<Size, { toppingGroupId: Uuid; setIds: Uuid[] }>;
  flavors: ({ optionId: Uuid } & Record<Size, Uuid>)[];
}

// 연결표만 제공해도 실제 API로 세트 구성을 조회할 수 있다. 연습용 쓰기 기능과 분리한다.
export const PizzaSetLinks = createContext<PizzaSets | undefined>(undefined);

/** 연습 모드(가짜 백엔드)에서만 있는 도구. 실제 서버에서는 null이다. */
export interface Practice {
  cancellation?: Cancellation;
  ledger?: (query: LedgerQuery) => OrderPage;
  pizzaSets: PizzaSets;
  loadDemoOrders: () => number;
  clearOrders: () => void;
  /** 전화가 온 것처럼 가짜 번호 하나를 준다(CID 연동 전 연습용). */
  demoIncomingCall: () => string;
}

export const PracticeContext = createContext<Practice | null>(null);

export function usePractice(): Practice | null {
  return useContext(PracticeContext);
}

export interface LedgerQuery extends Pick<OrderListQuery, "fulfillment_type" | "payment_status"> {
  start: string;
  end: string;
  text: string;
  channel: string;
  method: string;
  /** 합성 장부에서만 취소 기록을 별도로 필터링한다. Order.status에는 전송하지 않는다. */
  status: string;
}

export interface Cancellation {
  has(id: Uuid): boolean;
  get(id: Uuid): { reason: string; at: string; history: Order[] } | undefined;
  cancel(id: Uuid, version: number, reason: string, approved: boolean): void;
}
