// Practice port: a hint can invalidate a read but can never overwrite a draft.
export type WindowKey = "ledger" | "queue" | `editor:${number}`;
export type TicketHint = Readonly<{ id: string; version: number }>;
export interface PracticeTerminal {
  readonly store: string;
  readonly device: string;
  connect(
    window: WindowKey,
    receive: (hint: TicketHint & { readonly at: number }) => void,
  ): () => void;
  publish(hint: TicketHint): boolean;
}
