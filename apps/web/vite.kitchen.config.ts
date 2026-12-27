import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// An explicit artifact, never included in the public verification or practice bundle.
export default defineConfig({
  plugins: [react()],
  publicDir: false,
  build: { outDir: "dist/kitchen", rollupOptions: { input: "kitchen.html" } },
});
