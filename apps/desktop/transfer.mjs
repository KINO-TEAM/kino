// 전달본과 별도 채널로 승인한 검증 스크립트만 VM에서 실행한다.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
const [mode, dir, commit, tarHash, listHash] = process.argv.slice(2);
assert.match(commit, /^[a-f0-9]{40}$/);
const tar = join(dir, "source.tar"),
  list = join(dir, "files.json");
const hash = (bytes) => createHash("sha256").update(bytes).digest("hex");
const digest = (path) => hash(readFileSync(path));
const run = (exe, ...args) =>
  execFileSync(exe, args, { encoding: "utf8", maxBuffer: 32000000 }).trim();
const paths = [
  "apps/desktop",
  "apps/web",
  "packages/api-client",
  "fixtures/mvp/shift.json",
  "fixtures/seed",
  "package.json",
  "pnpm-workspace.yaml",
  "pnpm-lock.yaml",
  ".gitattributes",
];
if (mode === "export") {
  assert.equal(run("git", "rev-parse", "HEAD"), commit);
  assert.equal(run("git", "status", "--porcelain"), "");
  mkdirSync(dir);
  const files = run("git", "ls-tree", "-r", "--name-only", commit, "--", ...paths).split("\n");
  run("git", "archive", "--format=tar", "-o", tar, commit, "--", ...paths);
  const records = files.map((name) => {
    const bytes = readFileSync(name);
    assert.ok(!/\.(ts|tsx|mjs|cjs|css|html|json|yaml)$/.test(name) || !bytes.includes(13), name);
    return { name, sha256: hash(bytes) };
  });
  writeFileSync(list, JSON.stringify({ commit, files: records }, null, 2) + "\n");
  console.log({
    commit,
    tarHash: digest(tar),
    listHash: digest(list),
    verifier: digest(import.meta.filename),
  });
} else {
  assert.equal(mode, "verify");
  assert.equal(digest(tar), tarHash);
  assert.equal(digest(list), listHash);
  const manifest = JSON.parse(readFileSync(list, "utf8"));
  assert.equal(manifest.commit, commit);
  const names = run("tar", "-tf", tar)
    .split(/\r?\n/)
    .filter((n) => !n.endsWith("/"));
  assert.deepEqual(names.sort(), manifest.files.map((r) => r.name).sort());
  for (const name of names)
    assert.ok(!name.startsWith("/") && !name.includes("..") && !/[\\:]/.test(name));
  const out = join(dir, "source");
  assert.ok(!existsSync(out));
  mkdirSync(out);
  run("tar", "-xf", tar, "-C", out);
  for (const { name, sha256 } of manifest.files)
    assert.equal(digest(join(out, name)), sha256, name);
  console.log(commit, names.length, "files verified");
}
