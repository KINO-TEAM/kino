import { closingSample } from "../closing";
import type { ClosingRequest, ClosingResult } from "../types";

// Match only the rehearsal fixtures. The Core comparator owns general ledger logic.
export function mockClosing(input: unknown, store: string): ClosingResult {
  const data = input as Partial<ClosingRequest> | null;
  const base = data?.base?.rows?.[0]?.total;
  const other = data?.other?.rows?.[0]?.total;
  const matches = (sample: ClosingRequest) => JSON.stringify(input) === JSON.stringify(sample);
  if (matches(closingSample(store)))
    return {
      scope: "orders",
      base_total: 50200,
      other_total: 50200,
      delta: 0,
      differences: [
        { common_key: "synthetic-S01", base: 24900, other: 25300, delta: 400 },
        { common_key: "synthetic-S02", base: 25300, other: 24900, delta: -400 },
      ],
    };
  if (
    base !== undefined &&
    other !== undefined &&
    [base, other].every((n) => Number.isSafeInteger(n) && n >= 0) &&
    matches(closingSample(store, [base, other]))
  )
    return { scope: "totals", base_total: base, other_total: other, delta: other - base };
  return { scope: "unavailable", reason: "unverified" };
}
