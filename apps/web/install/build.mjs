import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { build } from "vite";
import { origin, output, roles, types } from "./files.mjs";

const read = (name) => readFileSync(new URL(name, import.meta.url));
const hash = (data) => createHash("sha256").update(data).digest();
const bundle = await build({
  root: fileURLToPath(new URL(".", import.meta.url)),
  configFile: false,
  logLevel: "error",
  publicDir: false,
  envFile: false,
  base: "./",
  build: {
    write: false,
    assetsInlineLimit: () => true,
    rolldownOptions: {
      input: fileURLToPath(new URL("entry.mjs", import.meta.url)),
      output: { entryFileNames: "app.js", assetFileNames: "app[extname]" },
    },
  },
});
const assets = { "favicon.svg": read("../public/favicon.svg") };
for (const file of bundle.output) {
  if (!["app.js", "app.css"].includes(file.fileName)) throw Error(file.fileName);
  assets[file.fileName] = file.type === "chunk" ? file.code : file.source;
}
const icons = [192, 512].map((size) => {
  const src = "kino-" + size + ".png";
  assets[src] = read(src);
  return { src, sizes: size + "x" + size, type: "image/png" };
});
const worker = read("worker.txt").toString();
for (const [role, label] of Object.entries(roles)) {
  const path = "/" + role + "/";
  const name = "KINO " + label + " 연습";
  const files = {
    ...assets,
    "app.webmanifest": JSON.stringify({
      id: path,
      name,
      short_name: name,
      start_url: path,
      scope: path,
      display: "standalone",
      orientation: "any",
      icons,
      theme_color: "#182535",
      background_color: "#ffffff",
      lang: "ko",
    }),
    "": `<!doctype html>
<html lang="ko" data-seed-color-mode="light-only">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>${name}</title>
<link rel="manifest" href="./app.webmanifest">
<link rel="icon" href="./kino-192.png">
<link rel="apple-touch-icon" href="./kino-192.png">
<link rel="stylesheet" href="./app.css">
</head>
<body><div id="root">전용 로컬 주소에서 합성 연습을 열어 주세요.</div>
<script type="module" src="./app.js"></script></body></html>`,
  };
  const digests = Object.fromEntries(
    Object.entries(files).map(([key, data]) => [key, [...hash(data)].join()]),
  );
  const config =
    "const expected=" +
    JSON.stringify(origin + path) +
    ", digests=" +
    JSON.stringify(digests) +
    ";";
  files["worker.js"] =
    config + "const version='" + hash(config + worker).toString("hex") + "';\n" + worker;
  mkdirSync(new URL(".", output(role, "")), { recursive: true });
  for (const key of Object.keys(types)) writeFileSync(output(role, key), files[key]);
}
