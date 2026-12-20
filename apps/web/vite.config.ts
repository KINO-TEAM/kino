import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: {
      "^/__kino_core/v1/stores/": {
        target: "http://127.0.0.1:8000",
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
