import react from "@vitejs/plugin-react";
import { loadEnv, type Plugin } from "vite";
import { defineConfig } from "vitest/config";

// 인증 계약이 생기기 전에는 HTML과 인라인 스타일 외에 어떤 모듈도 배포하지 않는다.
const staticOnly: Plugin = {
  name: "kino-static-verification",
  apply: "build",
  enforce: "post",
  generateBundle(_, bundle) {
    for (const id of this.getModuleIds()) {
      if (!/\/verification\/index\.html(?:\?|$)/.test(id))
        this.error("검증 빌드에 허용되지 않은 모듈: " + id);
    }
    for (const file of Object.values(bundle)) {
      if (
        file.type !== "asset" ||
        file.fileName !== "index.html" ||
        /<script|<iframe|<object|<embed|<link|https?:|mock|practice|companion|__kino_core|synthetic-|\.invalid/i.test(
          String(file.source),
        )
      )
        this.error("검증 빌드에 허용되지 않은 파일: " + file.fileName);
    }
  },
};
const practiceOnly: Plugin = {
  name: "kino-offline-practice",
  apply: "build",
  transformIndexHtml() {
    return [
      {
        tag: "meta",
        attrs: {
          "http-equiv": "Content-Security-Policy",
          content: "connect-src 'none'; form-action 'none'",
        },
        injectTo: "head-prepend",
      },
    ];
  },
};

const slot = loadEnv("development", "../..", "KINO_PARALLEL_SLOT").KINO_PARALLEL_SLOT;
const offset = slot === "1" || slot === "2" ? Number(slot) : 0;

export default defineConfig(({ command, mode, isPreview }) => {
  const artifact = command === "build" || isPreview;
  if (artifact && !["production", "verification", "practice"].includes(mode)) {
    throw new Error("지원하지 않는 빌드 대상");
  }
  if (!artifact && mode === "verification")
    throw new Error("검증은 빌드 후 preview로만 실행하세요.");
  const locked = artifact && mode !== "practice";
  return {
    root: locked ? "verification" : ".",
    publicDir: locked ? false : "public",
    build: {
      outDir: locked ? "../dist/verification" : "dist/practice",
      emptyOutDir: true,
      modulePreload: locked ? false : undefined,
      cssMinify: locked ? false : undefined,
      // 연습 화면은 처음에 함께 로드하고, 외부 라이브러리만 별도로 캐시한다.
      rolldownOptions:
        mode === "practice"
          ? {
              output: {
                codeSplitting: {
                  groups: [{ name: "vendor", test: /[\\/]node_modules[\\/]/ }],
                },
              },
            }
          : undefined,
    },
    preview: { proxy: {} },
    plugins: locked ? [staticOnly] : [react(), practiceOnly],
    server: {
      host: "127.0.0.1",
      port: 5173 + offset,
      strictPort: offset !== 0,
      proxy:
        artifact || mode !== "development"
          ? undefined
          : {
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
  };
});
