import { build } from "vite";
import react from "@vitejs/plugin-react";
await build({
  configFile: false,
  publicDir: false,
  plugins: [react()],
  build: {
    outDir: "dist/aws-pos",
    emptyOutDir: true,
    rolldownOptions: { input: "aws-dev/index.html" },
  },
});
