import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    // SEED 부품이 자기 CSS를 import한다. 테스트에서는 Vite가 처리하도록 묶어 둔다.
    server: { deps: { inline: [/@seed-design\//] } },
  },
});
