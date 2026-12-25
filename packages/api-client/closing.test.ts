import type { components } from "./schema";

type Api = components["schemas"];
declare const input: Api["ClosingRequest"];
const won: "KRW" = input.base.currency;
// @ts-expect-error Unknown columns must not become part of the wire contract.
input.other.rows[0].memo = "x";
// @ts-expect-error Amounts are numbers, never formatted text.
input.other.rows[0].total = "24,900";

declare const response: Api["ClosingResult"];
if (response.scope === "unavailable") {
  // @ts-expect-error Incompatible sources must not expose amounts.
  response.base_total;
} else if (response.scope === "totals") {
  const signed: number = response.delta;
  // @ts-expect-error Without common keys, only totals are available.
  response.differences;
} else {
  const rows: Api["ClosingDifference"][] = response.differences;
  const other: number | null = rows[0].other;
}
