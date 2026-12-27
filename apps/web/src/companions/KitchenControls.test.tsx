// @vitest-environment-options { "url": "https://kitchen.invalid/" }
import { render, screen, fireEvent } from "@testing-library/react";
import { it, expect, vi, afterEach } from "vitest";
import { KitchenControls } from "./KitchenControls";

const session = {
  enabled: true,
  controls: true,
  epoch: 7,
  origin: location.origin,
  store: crypto.randomUUID(),
  logout: new AbortController().signal,
  pollMs: 5000,
  timeoutMs: 500,
  reconnectMs: 3000,
};
const row = { id: crypto.randomUUID(), channel: "pos", number: 5, status: "baking", version: 4 };
afterEach(() => vi.unstubAllGlobals());
it("응답을 못 받으면 재시도해도 같은 요청만 전송한다", async () => {
  const call = vi.fn().mockRejectedValueOnce(new Error()).mockResolvedValue({ status: 204 });
  vi.stubGlobal("fetch", call);
  render(<KitchenControls channel={session} row={row} />);
  fireEvent.click(screen.getByRole("button", { name: "1분 연장" }));
  fireEvent.click(await screen.findByRole("button", { name: "같은 요청 다시 확인" }));
  await screen.findByText("반영됨 · 목록 갱신 중");
  expect(call).toHaveBeenCalledTimes(2);
  const req = call.mock.calls[0]![1];
  expect(JSON.parse(req.body)).toEqual({ action: "extend", version: 4, seconds: 60 });
  expect(req.headers["Idempotency-Key"]).toBe(call.mock.calls[1]![1].headers["Idempotency-Key"]);
});
it("포장 대기는 직원 완료만 보이고 읽기 전용에서는 조작할 수 없다", () => {
  const { rerender } = render(
    <KitchenControls channel={session} row={{ ...row, status: "packing" }} />,
  );
  expect(screen.getAllByRole("button")).toHaveLength(1);
  expect(screen.getByRole("button", { name: "조리 완료" })).toBeEnabled();
  rerender(<KitchenControls channel={{ ...session, controls: false }} row={row} />);
  expect(screen.queryByRole("button")).toBeNull();
});
