import samples from "../../../fixtures/kitchen-recovery.json";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { App } from "../src/App";
import { createApiClient } from "../src/shared/api/client";
import { ApiProvider } from "../src/shared/api/context";
import { createMockServer, MOCK_STORE_ID } from "../src/shared/api/mock/server";
import { PracticeContext } from "../src/shared/practice";
import { KitchenRehearsal, type Notice, type Snapshot } from "./KitchenRehearsal";

vi.mock("./KitchenRehearsal", { spy: true });

function source() {
  const handlers = new Set<(notice: Notice) => void>();
  const subscribe = vi.fn((fn: (notice: Notice) => void) => {
    handlers.add(fn);
    return () => {
      handlers.delete(fn);
    };
  });
  const load = vi.fn(async (): Promise<Snapshot> => initial);
  return {
    load,
    subscribe,
    now: vi.fn(() => "2026-12-20T03:10:00Z"),
    handlers,
    send(notice: Notice) {
      act(() => handlers.forEach((fn) => fn(notice)));
    },
  };
}

const { initial, newer } = samples;

it("누락된 두 순번은 다시 연결하면서 목록을 읽어 복구한다", async () => {
  const feed = source();
  const user = userEvent.setup();
  const { unmount } = render(<KitchenRehearsal source={feed} store="A" />);
  await screen.findByText("45번 · 순번 1");
  feed.send({ store: "A", online: false });
  expect(feed.handlers.size).toBe(0);
  expect(screen.getByRole("status")).toHaveTextContent("연결 끊김");
  feed.load.mockResolvedValue(newer);
  feed.send({ store: "A", online: true, id: "missed" });
  expect(feed.load).toHaveBeenCalledTimes(1);
  await user.click(screen.getByRole("button", { name: "다시 연결" }));
  await screen.findByText("45번 · 순번 3");
  expect(feed.handlers.size).toBe(1);
  expect(screen.getByText("46번 · 순번 1")).toBeVisible();
  expect(screen.queryByText("45번 · 순번 1")).not.toBeInTheDocument();
  expect(feed.load).toHaveBeenCalledTimes(2);
  unmount();
  expect(feed.handlers.size).toBe(0);
});

it("알림은 변경 힌트로만 쓰고 같은 알림과 타 매장은 무시한다", async () => {
  const feed = source();
  render(<KitchenRehearsal source={feed} store="A" />);
  await screen.findByText("45번 · 순번 1");
  feed.send({ store: "B", online: true, id: "shared" });
  feed.send({ store: "B", online: false });
  expect(feed.load).toHaveBeenCalledTimes(1);
  feed.load.mockResolvedValue(newer);
  const notice = { store: "A", online: true as const, id: "shared" };
  feed.send(notice);
  feed.send(notice);
  await screen.findByText("45번 · 순번 3");
  feed.send(notice);
  expect(feed.load).toHaveBeenCalledTimes(2);
  expect(screen.getAllByRole("listitem")).toHaveLength(2);
});

it("늦게 도착한 응답은 새 목록을 덮지 않는다", async () => {
  const feed = source();
  let resolve!: (value: Snapshot) => void;
  feed.load.mockImplementationOnce(
    () =>
      new Promise((done) => {
        resolve = done;
      }),
  );
  render(<KitchenRehearsal source={feed} store="A" />);
  feed.load.mockResolvedValue(newer);
  feed.send({ store: "A", online: true, id: "fast" });
  await screen.findByText("45번 · 순번 3");
  await act(async () => resolve(initial));
  expect(screen.getByText("45번 · 순번 3")).toBeVisible();
});

it("끊긴 상태와 다른 매장의 응답은 최신으로 표시하지 않는다", async () => {
  const feed = source();
  const user = userEvent.setup();
  const { rerender } = render(<KitchenRehearsal source={feed} store="A" />);
  await screen.findByText("45번 · 순번 1");
  feed.load.mockRejectedValueOnce(new Error("synthetic"));
  feed.send({ store: "A", online: true, id: "loss" });
  await screen.findByText("연결 끊김 · 마지막 조회 12:10");
  expect(feed.handlers.size).toBe(0);
  feed.load.mockResolvedValue(newer);
  rerender(<KitchenRehearsal source={feed} store="B" />);
  expect(screen.queryAllByRole("listitem")).toHaveLength(0);
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("연결 끊김"));
  expect(feed.handlers.size).toBe(0);
  feed.load.mockResolvedValue({ store: "B", tickets: [{ order: 51, seq: 1 }] });
  await user.click(screen.getByRole("button", { name: "다시 연결" }));
  await screen.findByText("51번 · 순번 1");
  expect(feed.handlers.size).toBe(1);
  expect(screen.queryByText("45번 · 순번 3")).not.toBeInTheDocument();
  const previous = [...feed.handlers][0]!;
  feed.load.mockResolvedValue(initial);
  rerender(<KitchenRehearsal source={feed} store="A" />);
  await screen.findByText("45번 · 순번 1");
  expect(feed.handlers.has(previous)).toBe(false);
  expect(feed.handlers.size).toBe(1);
});

it("기존 POS 연습 앱은 모의 주방 구독을 사용하지 않는다", async () => {
  vi.mocked(KitchenRehearsal).mockClear();
  const mock = createMockServer();
  const api = createApiClient({
    baseUrl: "",
    storeId: MOCK_STORE_ID,
    token: "dev",
    fetch: mock.fetch,
  });
  render(
    <ApiProvider value={api}>
      <PracticeContext.Provider value={mock}>
        <App />
      </PracticeContext.Provider>
    </ApiProvider>,
  );
  await screen.findByRole("button", { name: "새 주문" });
  expect(screen.queryByRole("region", { name: "주방 티켓 예행" })).not.toBeInTheDocument();
  expect(KitchenRehearsal).not.toHaveBeenCalled();
});

it("빈 목록도 마지막 수신 시각을 보존한다", async () => {
  const feed = source();
  feed.load.mockResolvedValue({ store: "A", tickets: [] });
  render(<KitchenRehearsal source={feed} store="A" />);
  await screen.findByText("표시할 티켓이 없습니다");
  feed.now.mockReturnValue("2026-12-20T03:15:00Z");
  feed.send({ store: "A", online: false });
  expect(screen.getByRole("status")).toHaveTextContent("연결 끊김 · 마지막 조회 12:10");
});
