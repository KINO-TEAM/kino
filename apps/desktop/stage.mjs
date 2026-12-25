// 승인된 전용 VM에서만 서명 전 디렉터리를 준비한다. 서명·배포하지 않는다.
import { cpSync, readFileSync, existsSync, rmSync, renameSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";
import {
  flipFuses,
  getCurrentFuseWire,
  FuseVersion,
  FuseState,
  FuseV1Options as F,
} from "@electron/fuses";
assert.equal(process.platform, "win32");
assert.equal(process.arch, "x64");
assert.equal(process.versions.node, "24.19.0");
const [zip, reviewDate] = process.argv.slice(2);
const today = new Date(Date.now() + 9 * 3600000).toISOString().slice(0, 10);
assert.equal(today, reviewDate);
assert.ok(today < "2027-04-27");
assert.equal(
  createHash("sha256").update(readFileSync(zip)).digest("hex"),
  "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3",
);
const out = "dist/unsigned";
assert.ok(!existsSync(out));
execFileSync(
  "powershell.exe",
  [
    "-NoProfile",
    "-NonInteractive",
    "-Command",
    "Expand-Archive -LiteralPath $env:KINO_ZIP -DestinationPath dist/unsigned",
  ],
  { env: { ...process.env, KINO_ZIP: zip } },
);
assert.equal(readFileSync(out + "/version", "utf8").trim(), "45.8.2");
rmSync(out + "/resources/default_app.asar");
for (const file of [
  "main.cjs",
  "preload.cjs",
  "session.mjs",
  "package.json",
  "dist/catalog.json",
  "dist/shift.json",
  "dist/ui",
]) {
  cpSync(file, out + "/resources/app/" + file, { recursive: true });
}
const exe = out + "/KinoPractice.exe";
renameSync(out + "/electron.exe", exe);
const disabled = [
  F.RunAsNode,
  F.EnableNodeOptionsEnvironmentVariable,
  F.EnableNodeCliInspectArguments,
  F.GrantFileProtocolExtraPrivileges,
];
await flipFuses(exe, {
  version: FuseVersion.V1,
  ...Object.fromEntries(disabled.map((k) => [k, false])),
});
const wire = await getCurrentFuseWire(exe);
for (const k of disabled) assert.equal(wire[k], FuseState.DISABLE);
console.log("Unsigned practice only", wire);
