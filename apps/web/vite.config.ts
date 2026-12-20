import react from "@vitejs/plugin-react";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

const slot = loadEnv("development", "../..", "KINO_PARALLEL_SLOT").KINO_PARALLEL_SLOT;
const offset = slot === "1" || slot === "2" ? Number(slot) : 0;

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173 + offset,
    strictPort: offset !== 0,
    proxy: {
      "^/__kino_core/v1/stores/": {
        target: `http://127.0.0.1:${8000 + offset}`,
        rewrite: (path) => path.slice("/__kino_core".length),
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // SEED 부품이 자기 CSS를 import한다. 테스트에서는 Vite가 처리하도록 묶어 둔다.
    server: { deps: { inline: [/@seed-design\//] } },
  },
});
