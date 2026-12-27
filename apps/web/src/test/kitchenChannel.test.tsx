// @vitest-environment-options {"url":"https://kds.invalid/"}
import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { KitchenRecovery } from "../companions/KitchenRecovery";

const store = "00000000-0000-0000-0000-000000000001";
const order = "00000000-0000-0000-0000-000000000005";
const row = { store, order, number: 42, channel: "pos", version: 1, status: "accepted" };
const requests = vi.fn();
class Socket extends EventTarget {
  static all: Socket[] = [];
  close = vi.fn();
  constructor(readonly url: string) {
    super();
    Socket.all.push(this);
  }
  signal(version: number, id = order) {
    this.dispatchEvent(
      new MessageEvent("message", {
        data: JSON.stringify({
          schema_version: "1.0",
          message_id: order,
          type: "kitchen.changed",
          payload: { event_id: order, entity_id: id, version, occurred_at: "2026-01-01T00:00:00Z" },
        }),
      }),
    );
  }
}
function config() {
  return {
    enabled: true as const,
    store,
    epoch: 7,
    origin: "https://kds.invalid",
    pollMs: 500,
    reconnectMs: 100,
    timeoutMs: 50,
    logout: new AbortController().signal,
  };
}
const response = (rows: unknown) => ({ status: 200, json: async () => rows });
beforeEach(() => {
  vi.useFakeTimers();
  Socket.all = [];
  vi.stubGlobal("WebSocket", Socket);
  vi.stubGlobal("fetch", requests.mockReset().mockResolvedValue(response([row])));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("opens the authenticated channel first, then replaces the board from the full HTTPS read", async () => {
  render(<KitchenRecovery channel={config()} />);
  expect(requests).not.toHaveBeenCalled();
  const socket = Socket.all[0]!;
  expect(socket.url).toBe("wss://kds.invalid/v1/stores/" + store + "/kitchen/7");
  await act(async () => {
    socket.dispatchEvent(new Event("open"));
  });
  expect(requests).toHaveBeenCalledWith(
    "https://kds.invalid/v1/stores/" + store + "/kitchen/7",
    expect.objectContaining({ cache: "no-store", credentials: "same-origin", redirect: "error" }),
  );
  expect(screen.getByText(/42번/)).toBeVisible();
});

const updated = { ...row, status: "cooking", version: 4 };
const added = { ...row, order: "00000000-0000-0000-0000-000000000006", number: 83 };
async function event(socket: Socket, name: string) {
  await act(async () => {
    socket.dispatchEvent(new Event(name));
  });
}
async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

it("ignores duplicate and reversed hints, refuses a gap and recovers on an authoritative read", async () => {
  render(<KitchenRecovery channel={config()} />);
  const socket = Socket.all[0]!;
  await event(socket, "open");
  await act(async () => {
    socket.signal(4);
    socket.signal(3);
    socket.signal(4);
  });
  expect(screen.queryByText(/42번/)).toBeNull();
  expect(screen.getByRole("status")).toHaveTextContent("미확인");
  requests.mockResolvedValue(response([updated]));
  await advance(500);
  expect(screen.getByText(/조리 중/)).toBeVisible();
  const n = requests.mock.calls.length;
  await act(async () => {
    socket.signal(1);
    socket.signal(4);
  });
  expect(requests).toHaveBeenCalledTimes(n);
  requests.mockResolvedValue(response([{ ...updated, status: "cancelled" }]));
  await advance(500);
  expect(screen.queryByText(/42번/)).toBeNull();
});

it("uses HTTP while disconnected and re-reads after open, catching an order added during recovery", async () => {
  render(<KitchenRecovery channel={config()} />);
  const socket = Socket.all[0]!;
  await event(socket, "error");
  expect(screen.getByText(/42번/)).toBeVisible();
  expect(screen.getByRole("status")).toHaveTextContent("주기 조회");
  await advance(100);
  const second = Socket.all[1]!;
  let resolve!: (value: unknown) => void;
  requests
    .mockReturnValueOnce(
      new Promise((done) => {
        resolve = done;
      }),
    )
    .mockResolvedValue(response([added]));
  await event(second, "open");
  expect(screen.queryByText(/42번/)).toBeNull();
  await act(async () => {
    second.signal(1, added.order);
    resolve(response([]));
  });
  expect(screen.getByText(/83번/)).toBeVisible();
  expect(screen.queryByText(/42번/)).toBeNull();
  const n = requests.mock.calls.length;
  await act(async () => {
    socket.signal(9);
  });
  expect(requests).toHaveBeenCalledTimes(n);
});

it("discards a late read on logout and never reopens a retired channel", async () => {
  const logout = new AbortController();
  let resolve!: (value: unknown) => void;
  requests.mockReturnValueOnce(
    new Promise((done) => {
      resolve = done;
    }),
  );
  render(<KitchenRecovery channel={{ ...config(), logout: logout.signal }} />);
  const socket = Socket.all[0]!;
  await event(socket, "open");
  await act(async () => {
    logout.abort();
    resolve(response([row]));
  });
  expect(requests.mock.calls[0]![1].signal.aborted).toBe(true);
  expect(socket.close).toHaveBeenCalled();
  await advance(1000);
  expect(screen.queryByText(/42번/)).toBeNull();
  expect(Socket.all).toHaveLength(1);
});

it("blocks disabled or foreign origins without starting a request", async () => {
  const view = render(<KitchenRecovery channel={undefined} />);
  view.rerender(<KitchenRecovery channel={{ ...config(), origin: "http://kds.invalid" }} />);
  view.rerender(<KitchenRecovery channel={{ ...config(), origin: "https://other.invalid" }} />);
  await advance(1000);
  expect(Socket.all).toHaveLength(0);
  expect(requests).not.toHaveBeenCalled();
});

it("bounds the handshake, rejects a foreign snapshot and stops polling on HTTP denial", async () => {
  requests
    .mockResolvedValueOnce(response([{ ...row, store: order }]))
    .mockResolvedValue({ status: 403 });
  render(<KitchenRecovery channel={config()} />);
  await advance(50);
  expect(requests).toHaveBeenCalledOnce();
  expect(screen.queryByText(/42번/)).toBeNull();
  await advance(1000);
  expect(requests).toHaveBeenCalledTimes(2);
  expect(screen.queryByText(/42번/)).toBeNull();
  expect(Socket.all.length).toBeLessThanOrEqual(2);
});

it("keeps confirmed versions when reconnecting with new settings for the same session", async () => {
  const session = config();
  requests.mockResolvedValue(response([updated]));
  const view = render(<KitchenRecovery channel={session} />);
  await event(Socket.all[0]!, "open");
  expect(screen.getByText(/조리 중/)).toBeVisible();
  requests.mockResolvedValue(response([row]));
  view.rerender(<KitchenRecovery channel={{ ...session, pollMs: 700 }} />);
  await event(Socket.all[1]!, "open");
  expect(screen.queryByText(/42번/)).toBeNull();
  view.rerender(<KitchenRecovery channel={{ ...config(), epoch: 8 }} />);
  await event(Socket.all[2]!, "open");
  expect(screen.getByText(/42번/)).toBeVisible();
});

it("never retries a policy close and ignores invalid wire frames", async () => {
  render(<KitchenRecovery channel={config()} />);
  const socket = Socket.all[0]!;
  await event(socket, "open");
  await act(async () => {
    socket.dispatchEvent(
      new MessageEvent("message", {
        data: '{"type":"kitchen.changed","payload":{"status":"cooking"}}',
      }),
    );
    socket.signal(-1);
    socket.signal(42, "invalid");
  });
  expect(requests).toHaveBeenCalledOnce();
  await act(async () => {
    socket.dispatchEvent(new CloseEvent("close", { code: 1008 }));
  });
  expect(screen.queryByText(/42번/)).toBeNull();
  await advance(1000);
  expect(requests).toHaveBeenCalledOnce();
  expect(Socket.all).toHaveLength(1);
});

it("recovers on a repeated hint if its first full scan was still behind", async () => {
  render(<KitchenRecovery channel={config()} />);
  const socket = Socket.all[0]!;
  await event(socket, "open");
  await act(async () => {
    socket.signal(4);
  });
  expect(screen.queryByText(/42번/)).toBeNull();
  requests.mockResolvedValue(response([updated]));
  await act(async () => {
    socket.signal(4);
  });
  expect(screen.getByText(/조리 중/)).toBeVisible();
});

it("drops the previous store's in-flight scan even if it resolves after the new board", async () => {
  let resolve!: (value: unknown) => void;
  requests.mockReturnValueOnce(
    new Promise((done) => {
      resolve = done;
    }),
  );
  const view = render(<KitchenRecovery channel={config()} />);
  await event(Socket.all[0]!, "open");
  const foreign = { ...config(), store: added.order };
  requests.mockResolvedValue(response([{ ...added, store: foreign.store }]));
  view.rerender(<KitchenRecovery channel={foreign} />);
  await event(Socket.all[1]!, "open");
  await act(async () => {
    resolve(response([row]));
  });
  expect(screen.getByText(/83번/)).toBeVisible();
  expect(screen.queryByText(/42번/)).toBeNull();
  expect(Socket.all[0]?.close).toHaveBeenCalledOnce();
});
