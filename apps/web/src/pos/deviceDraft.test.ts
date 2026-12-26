import { expect, it, vi } from "vitest";
import { createDraftBook, type DraftRow, type Transaction } from "./deviceDraft";
import { localStores } from "../shared/api/local";

const actor = "00000000-0000-4000-8000-0000000000a1";
const key = "00000000-0000-4000-8000-0000000000b1";
const item = {
  menu_item_id: crypto.randomUUID(),
  quantity: 1,
  options: [{ option_id: crypto.randomUUID() }],
};
const body = { items: [item], payment_status: "unpaid" as const };
const day = 24 * 3600_000;
function setup() {
  const rows = new Map<string, DraftRow>();
  const tx: Transaction = async (change) => change(rows);
  let time = 1000;
  const open = (store: string = localStores.A, user = actor) =>
    createDraftBook(store, user, tx, () => time);
  return {
    rows,
    open,
    advance: (ms: number) => {
      time += ms;
    },
  };
}

it("같은 사용자와 매장만 최초 입력을 열고, 원문과 키는 기기에 남지 않는다", async () => {
  const { open, rows } = setup();
  const sheet = open().sheet();
  await sheet.edit(body);
  await sheet.begin(body, key);
  const row = [...rows.values()][0]!;
  for (const privateValue of [
    actor,
    localStores.A,
    key,
    item.menu_item_id,
    item.options[0]!.option_id,
  ])
    expect(JSON.stringify(row)).not.toContain(privateValue);
  expect(row.key.extractable).toBe(false);
  expect(row.key.algorithm.name).toBe("AES-GCM");
  expect(await open(localStores.B).list()).toEqual([]);
  expect(await open(localStores.A, crypto.randomUUID()).list()).toEqual([]);
  const [saved] = await open().list();
  expect(saved).toMatchObject({ body, key });
  await open().sheet(saved).confirm();
  expect(rows.size).toBe(0);
});

it("편집과 접수 시도 후에도 최초 보관 24시간 경계에서 읽기와 갱신을 거절하고 정리한다", async () => {
  const { open, rows, advance } = setup();
  const sheet = open().sheet();
  await sheet.edit(body);
  advance(day - 1);
  await sheet.edit(body);
  await sheet.begin(body, key);
  expect(await open().list()).toHaveLength(1);
  advance(1);
  await expect(sheet.pending()).rejects.toThrow();
  expect(await open().list()).toEqual([]);
  expect(rows.size).toBe(0);
  await expect(sheet.reject()).rejects.toThrow();
});

it("동시에 연 창은 한 쪽만 전송하고, 확정 후 늦은 편집이나 응답으로 되살리지 않는다", async () => {
  const { open } = setup();
  await open().sheet().edit(body);
  const [saved] = await open().list();
  const a = open().sheet(saved),
    b = open().sheet(saved);
  const result = await Promise.allSettled([a.begin(body, key), b.begin(body, crypto.randomUUID())]);
  expect(result.filter((r) => r.status === "fulfilled")).toHaveLength(1);
  const [pending] = await open().list();
  const winner = open().sheet(pending);
  const late = open().sheet(pending);
  await winner.confirm();
  await expect(winner.edit(body)).rejects.toThrow();
  await expect(late.confirm()).rejects.toThrow();
  await expect(late.reject()).rejects.toThrow();
  await expect(open().sheet(saved).edit(body)).rejects.toThrow();
  expect(await open().list()).toEqual([]);
});

it("같은 창의 빠른 편집을 순서대로 저장하고 다른 창의 삭제와 섞지 않는다", async () => {
  const { open } = setup();
  const first = open().sheet(),
    second = open().sheet();
  const newer = { items: [{ ...item, quantity: 3 }] };
  await Promise.all([first.edit(body), first.edit(newer), second.edit(body)]);
  await second.edit(null);
  expect(await open().list()).toMatchObject([{ body: newer }]);
});

it("개인정보, 알 수 없는 옵션 필드, 훼손된 암호문은 복원하지 않는다", async () => {
  const { open, rows } = setup();
  for (const input of [
    { ...body, memo: "fixture" },
    { items: [{ ...item, options: [{ option_id: actor, token: "fixture" }] }] },
  ])
    await expect(open().sheet().edit(input)).rejects.toThrow();
  expect(rows.size).toBe(0);
  await open().sheet().edit(body);
  const row = [...rows.values()][0]!;
  new Uint8Array(row.cipher).fill(0);
  await expect(open().list()).rejects.toThrow();
});

it("최초 24시간 전이라도 다른 매장이나 작업자는 저장된 개정으로 대체·삭제할 수 없다", async () => {
  const { open } = setup();
  const mine = open().sheet();
  await mine.edit(body);
  await mine.begin(body, key);
  const [saved] = await open().list();
  for (const other of [open(localStores.B), open(localStores.A, crypto.randomUUID())]) {
    const wrong = other.sheet(saved);
    await expect(wrong.pending()).rejects.toThrow();
    await expect(wrong.reject()).rejects.toThrow();
    await expect(wrong.confirm()).rejects.toThrow();
  }
  expect(await mine.pending()).toEqual({ body, key });
});

it("다른 창에서 접수를 확정한 뒤 늦게 복호화한 결과를 반환하지 않는다", async () => {
  const { open } = setup();
  const mine = open().sheet();
  await mine.edit(body);
  await mine.begin(body, key);
  const original = crypto.subtle.decrypt.bind(crypto.subtle);
  const spy = vi.spyOn(crypto.subtle, "decrypt").mockImplementationOnce(async (...args) => {
    const result = await original(...args);
    await mine.confirm();
    return result;
  });
  try {
    expect(await open().list()).toEqual([]);
  } finally {
    spy.mockRestore();
  }
});

it("시계가 역행하면 일반 초안만 지우고 최초 키는 조회와 명시적 삭제만 허용한다", async () => {
  const { open, advance, rows } = setup();
  const sheet = open().sheet();
  await sheet.edit(body);
  advance(100);
  await sheet.begin(body, key);
  advance(100);
  expect(await open().list()).toHaveLength(1);
  await open().sheet().edit(body);
  advance(-1);
  expect(await open().list()).toMatchObject([{ body, key, clockSkew: true }]);
  advance(-300);
  const [saved] = await open().list();
  const restored = open().sheet(saved);
  expect(await restored.pending()).toEqual({ body, key });
  await expect(restored.reject()).rejects.toThrow();
  await expect(restored.edit(null)).rejects.toThrow();
  await restored.confirm();
  expect(rows.size).toBe(0);
});

it("결과 조회 전 보관된 키의 암호문이 훼손되면 메모리의 키를 대신 쓰지 않는다", async () => {
  const { open, rows } = setup();
  const sheet = open().sheet();
  await sheet.edit(body);
  await sheet.begin(body, key);
  new Uint8Array([...rows.values()][0]!.cipher).fill(0);
  await expect(sheet.pending()).rejects.toThrow();
});
