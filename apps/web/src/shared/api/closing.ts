import type { ClosingRequest } from "./types";

// Only two rehearsal shapes. No import or persistence of actual sales.
export function closingSample(store: string, totals?: [number, number]): ClosingRequest {
  function sheet(side: 0 | 1): ClosingRequest["base"] {
    return {
      store_id: store,
      source: side === 0 ? "synthetic-pos" : "synthetic-channel",
      business_date: "2026-12-21",
      cutoff: "03:00",
      channel: "baemin",
      currency: "KRW",
      basis: "order_total",
      discounts: "after_store_discount",
      cancellations: "partial_on_order_day",
      row_unit: "order",
      rows: totals
        ? [{ local_id: 1, total: totals[side] }]
        : [
            { local_id: 1, common_key: "synthetic-S01", total: side === 0 ? 24900 : 25300 },
            { local_id: 2, common_key: "synthetic-S02", total: side === 0 ? 25300 : 24900 },
          ],
    };
  }
  return { base: sheet(0), other: sheet(1) };
}

// The synthetic sample has one row per order. Never aggregate repeated item rows here.
export function closingPreviewInput(
  store: string,
  totals: [number, number] | undefined,
  totalsOnly: boolean,
) {
  const sample = closingSample(store, totals);
  if (!totalsOnly || totals) return sample;
  const sum = (sheet: ClosingRequest["base"]) =>
    sheet.rows.reduce((total, row) => total + row.total, 0);
  return closingSample(store, [sum(sample.base), sum(sample.other)]);
}
