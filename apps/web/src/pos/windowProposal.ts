// Synthetic editor boundary only. No new wire action or write capability.
export type ReviewSession = { store: string; user: string; device: string; session: string };
export type WindowProposal = {
  window: string;
  sheet: string;
  revision: number;
  request: string;
  expiresAt: number;
  quantity: number;
};
