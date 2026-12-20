import { createApiClient, type FetchLike } from "./client";

export const localStores = {
  A: "00000000-0000-4000-8000-00000000d001",
  B: "00000000-0000-4000-8000-00000000d002",
} as const;
export type StoreName = keyof typeof localStores;

export function localApi(store: StoreName, token: string, transport: FetchLike) {
  const storeId = localStores[store];
  if (!storeId || !token.trim()) throw new Error("개발용 매장과 토큰을 확인해 주세요.");
  return createApiClient({
    local: true,
    storeId,
    token: token.trim(),
    baseUrl: "/__kino_core",
    fetch: (url, init) =>
      transport(url, { ...init, redirect: "error", credentials: "omit", cache: "no-store" }),
  });
}
