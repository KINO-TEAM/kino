import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => cleanup());

// SEED Dialog 본문이 넘침 감지에 ResizeObserver를 쓴다. jsdom에는 없어서 빈 구현을 둔다.
if (!("ResizeObserver" in globalThis)) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
}

// jsdom은 Web Crypto의 digest를 제공하지 않는다.
if (!crypto.subtle) {
  const { webcrypto } = await vi.importActual<{ webcrypto: Crypto }>("node:crypto");
  vi.stubGlobal("crypto", webcrypto);
}
