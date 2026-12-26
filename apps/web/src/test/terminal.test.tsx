import { fireEvent, render, screen } from "@testing-library/react";
import { it, expect, vi } from "vitest";
import { createPracticeSession, PracticeApp } from "../PracticeApp";
import { SettingsProvider } from "../shared/settings";
import { terminalBus } from "./fixtures/terminalBus";
import { MOCK_STORE_ID } from "../shared/api/mock/server";

const other = "00000000-0000-4000-8000-00000000d002";
const ticket = { id: "00000000-0000-4000-8000-000000000042", version: 1 };
const at = Date.parse("2026-12-26T09:00:00Z");

it("SIM-01 isolates the same ticket on two devices and stores, coalesces revisions and reopens", () => {
  const bus = terminalBus(() => at);
  const a = bus.bind(MOCK_STORE_ID, "one"),
    second = bus.bind(MOCK_STORE_ID, "two"),
    b = bus.bind(other, "one");
  const ledger = vi.fn(),
    queue = vi.fn(),
    editor = vi.fn(),
    foreign = vi.fn();
  const close = a.connect("ledger", ledger);
  second.connect("queue", queue);
  a.connect("editor:1", editor);
  b.connect("ledger", foreign);
  a.publish(ticket);
  second.publish(ticket);
  expect(ledger).toHaveBeenCalledTimes(1);
  expect(queue).toHaveBeenCalledTimes(1);
  expect(editor).toHaveBeenCalledWith({ ...ticket, at });
  expect(foreign).not.toHaveBeenCalled();
  b.publish(ticket);
  expect(foreign).toHaveBeenCalledTimes(1);
  close();
  close();
  a.publish({ ...ticket, version: 2 });
  a.publish(ticket);
  expect(ledger).toHaveBeenCalledTimes(1);
  const reopened = vi.fn();
  a.connect("ledger", reopened);
  close();
  expect(reopened).toHaveBeenCalledWith({ ...ticket, version: 2, at });
  expect(ledger).toHaveBeenCalledTimes(1);
  expect(bus.count()).toBe(4);
});
it("rejects spoofed store fields and isolates a failing listener", () => {
  const bus = terminalBus(() => at);
  const a = bus.bind(MOCK_STORE_ID, "one");
  const update = vi.fn();
  a.connect("queue", () => {
    throw Error("offline");
  });
  a.connect("editor:2", update);
  expect(a.publish({ ...ticket, ...{ store: other } })).toBe(false);
  expect(a.publish({ ...ticket, version: 0 })).toBe(false);
  expect(update).not.toHaveBeenCalled();
  a.publish(ticket);
  expect(update).toHaveBeenCalledTimes(1);
});
it("detaches the mounted practice windows without a desktop runtime", () => {
  const bus = terminalBus(() => at);
  const port = bus.bind(MOCK_STORE_ID, "one");
  const session = createPracticeSession();
  const view = render(
    <SettingsProvider>
      <PracticeApp session={session} terminal={port} />
    </SettingsProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /주문·판매/ }));
  expect(bus.count()).toBe(1);
  fireEvent.click(screen.getByRole("button", { name: "새 주문" }));
  expect(bus.count()).toBe(2);
  view.unmount();
  expect(bus.count()).toBe(0);
});
