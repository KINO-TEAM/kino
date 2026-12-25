import { build } from "vite";
import { copyFileSync, renameSync } from "node:fs";
const outDir = "../desktop/dist/ui";
await build({
  configFile: false,
  mode: "practice",
  publicDir: false,
  build: { outDir, emptyOutDir: true, rolldownOptions: { input: "desktop.html" } },
});
renameSync(outDir + "/desktop.html", outDir + "/index.html");
copyFileSync("../../fixtures/mvp/shift.json", "../desktop/dist/shift.json");
copyFileSync("public/buddies/pizza-body.png", outDir + "/assets/pizza-body.png");
copyFileSync("public/buddies/kino-pizza.png", outDir + "/assets/kino-pizza.png");
import { writeFileSync } from "node:fs";
await build({
  configFile: false,
  publicDir: false,
  build: {
    ssr: "desktop-catalog.ts",
    outDir: "../desktop/dist/quote",
    rolldownOptions: { output: { entryFileNames: "catalog.mjs" } },
  },
});
const { choices } = await import("../desktop/dist/quote/catalog.mjs");
writeFileSync("../desktop/dist/catalog.json", JSON.stringify(choices));
