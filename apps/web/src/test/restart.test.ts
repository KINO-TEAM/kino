import { expect, it } from "vitest";
import { restartDrill } from "./fixtures/restartDrill";

it.each([
  ["basic", 1],
  ["five", 5],
  ["delayed", 5],
] as const)("restarts %s without accumulating listeners or replaying work", (mode, count) => {
  const report = restartDrill(mode);
  expect(report.foreign).toBe(0);
  expect(report.live).toEqual([count, count, count, 0]);
  expect(report.resubscriptions).toBe(2 * count);
  expect(report.processed).toBe(100);
  expect(report.deliveries).toBe(300 * count);
  expect(report.discarded).toBe(mode === "delayed" ? 200 * count : 0);
  expect(report.windows).toEqual({ cpu: null, memory: null, latency: null, hours: null });
  expect(restartDrill(mode)).toEqual(report);
  console.table([{ ...report, ...report.windows }]);
});
