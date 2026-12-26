// @vitest-environment node
import { test, expect, onTestFinished } from "vitest";
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createVault } from "./drafts.cjs";

function setup() {
  const dir = mkdtempSync(join(tmpdir(), "kino-draft-"));
  onTestFinished(() => rmSync(dir, { recursive: true, force: true }));
  let time = 1000;
  const identity = { client: "desktop", actor: crypto.randomUUID(), store: crypto.randomUUID() };
  const data = {
    id: crypto.randomUUID(),
    created: time,
    revision: 1,
    key: null,
    body: { items: [{ menu_item_id: crypto.randomUUID(), quantity: 1 }] },
  };
  const safe = {
    isEncryptionAvailable: () => true,
    encryptString: (s) => Buffer.from(s.split("").reverse().join("")),
    decryptString: (b) => b.toString().split("").reverse().join(""),
  };
  const open = (who = identity) => {
    const vault = createVault(dir, safe, () => time);
    onTestFinished(() => vault.close());
    return (command) => vault(who, command);
  };
  return { dir, safe, open, identity, data, advance: (ms) => (time += ms) };
}

test("재시작 후 원래 계정에만 암호화 초안을 복원하고 다른 창의 뒤늦은 변경을 거부한다", () => {
  const { open, identity, dir, data, safe } = setup();
  const put = open();
  put({ op: "put", ...data });
  const next = { ...data, revision: 2, key: crypto.randomUUID() };
  open()({ op: "put", ...next });
  expect(() => put({ op: "put", ...next, key: crypto.randomUUID() })).toThrow();
  for (const k of ["actor", "store", "client"])
    expect(open({ ...identity, [k]: crypto.randomUUID() })({ op: "list" })).toEqual([]);
  expect(open()({ op: "list" })).toEqual([next]);
  const files = readdirSync(dir);
  expect(files).toHaveLength(1);
  const bytes = readFileSync(join(dir, files[0]));
  for (const v of [next.key, next.body.items[0].menu_item_id, identity.actor, identity.store])
    expect(bytes.includes(v)).toBe(false);
  safe.isEncryptionAvailable = () => false;
  expect(() => open()({ op: "list" })).toThrow();
});

test("기기 시간 역행과 최초 저장 24시간 경계에서 지우며 금지 필드를 저장하지 않는다", () => {
  const { open, data, advance } = setup();
  const put = open();
  expect(() => put({ ...data, op: "put", body: { ...data.body, memo: "private" } })).toThrow();
  put({ op: "put", ...data });
  advance(100);
  expect(open()({ op: "list" })).toHaveLength(1);
  advance(-1);
  expect(open()({ op: "list" })).toEqual([]);
  advance(1);
  put({ op: "put", ...data, id: crypto.randomUUID(), created: 1100 });
  advance(86400000 - 1);
  expect(open()({ op: "list" })).toHaveLength(1);
  advance(1);
  expect(open()({ op: "list" })).toEqual([]);
});

test("임시 브라우저를 다시 만들어도 기기에 남은 첫 키만 조회하고 확정 뒤 삭제한다", async () => {
  const { createDraftBook } = await import("../src/pos/deviceDraft");
  const { open, identity, data, dir } = setup();
  const { actor, store } = identity;
  const original = globalThis.fetch;
  onTestFinished(() => {
    globalThis.fetch = original;
  });
  const restart = () => {
    const apply = open();
    globalThis.fetch = async (url, init) => {
      expect(url).toBe("/drafts");
      expect(init.credentials).toBe("omit");
      expect(init.cache).toBe("no-store");
      const args = JSON.parse(init.body);
      expect(args).toMatchObject({ store, actor });
      return Response.json(apply(args));
    };
    return createDraftBook(store, actor, undefined, () => data.created, true);
  };
  const first = restart().sheet();
  const key = crypto.randomUUID();
  await first.edit(data.body);
  await first.begin(data.body, key);
  const second = restart();
  const [row] = await second.list();
  const restored = second.sheet(row);
  await expect(restored.begin(data.body, crypto.randomUUID())).rejects.toThrow();
  expect(await restored.pending()).toEqual({ key, body: data.body });
  await restored.confirm();
  expect(await restart().list()).toEqual([]);
  await expect(first.pending()).rejects.toThrow();
  expect(readdirSync(dir)).toEqual([]);
});

test("시간이 최초 저장보다 앞서도 미확인 키는 조회와 명시적 삭제에만 쓴다", () => {
  const { open, data, advance } = setup();
  const vault = open();
  vault({ ...data, op: "put" });
  const pending = { ...data, revision: 2, key: crypto.randomUUID() };
  vault({ ...pending, op: "put" });
  advance(-1);
  expect(open()({ op: "list" })).toEqual([{ ...pending, clockSkew: true }]);
  expect(() => vault({ ...data, revision: 3, op: "put" })).toThrow();
  vault({ ...data, revision: 3, op: "remove" });
  expect(open()({ op: "list" })).toEqual([]);
});

test("키체인이 일시 중단돼도 쓰기를 차단하고 최초 키를 복원한다", () => {
  const { open, data, dir, safe } = setup();
  const pending = { ...data, revision: 2, key: crypto.randomUUID() };
  const original = open();
  original({ ...data, op: "put" });
  original({ ...pending, op: "put" });
  const encrypted = readFileSync(join(dir, "takeout-v1"));
  const decrypt = safe.decryptString;
  safe.decryptString = () => {
    throw Error("keychain");
  };
  const vault = open();
  expect(() => vault({ op: "list" })).toThrow();
  expect(() => vault({ ...data, revision: 3, op: "put" })).toThrow();
  expect(readFileSync(join(dir, "takeout-v1"))).toEqual(encrypted);
  safe.decryptString = decrypt;
  expect(vault({ op: "list" })).toEqual([pending]);
});

test("구조가 손상되면 그 쓰기는 막고 다음 초안은 저장한다", () => {
  const { open, data, dir } = setup();
  const vault = open();
  vault({ ...data, op: "put" });
  writeFileSync(join(dir, "takeout-v1"), "{");
  expect(vault({ ...data, revision: 2, op: "put" })).toEqual({ corrupt: true });
  vault({ ...data, op: "put" });
  expect(vault({ op: "list" })).toEqual([data]);
});
