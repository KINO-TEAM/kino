import { createApiClient, type FetchLike } from "../src/shared/api/client";

// The renderer never receives a Cognito token.
const send: FetchLike = (url, init) => {
  const headers = new Headers(init?.headers);
  headers.delete("Authorization");
  return fetch(url, {
    ...init,
    headers,
    cache: "no-store",
    redirect: "error",
    credentials: "omit",
  });
};

export function checkAccess(storeId: string) {
  return createApiClient({ local: true, storeId, baseUrl: "", token: "", fetch: send }).listOrders({
    limit: 1,
  });
}

export function createWorkspace(
  storeId: string,
  onLock: () => void,
  actor = "",
  expires = Infinity,
) {
  let closed = false;
  let generation = 0;
  let waiting: Promise<void> | undefined;
  let release: (() => void) | undefined;
  function lock() {
    if (closed || waiting) return;
    waiting = new Promise<void>((resolve) => {
      release = resolve;
    });
    onLock();
  }
  function resume(nextExpiry = Infinity) {
    expires = nextExpiry;
    generation++;
    release?.();
    release = undefined;
    waiting = undefined;
  }

  const transport: FetchLike = async (url, init) => {
    const read = !init?.method || init.method === "GET" || url.endsWith("/orders/quote");
    while (!closed) {
      if (waiting) {
        if (!read) break;
        await waiting;
        continue;
      }
      const attempt = generation;
      const response = await send(url, init);
      if (closed) throw Error("Logged out");
      if (attempt !== generation || waiting) {
        if (!read) break;
        continue;
      }
      if (
        response.status !== 401 &&
        !([403, 404].includes(response.status) && /\/orders(?:\?|\/recover)/.test(url))
      )
        return response;
      if (attempt === generation) lock();
      if (!read) break;
    }
    // Never replay a write in the background. OrderScreen retains its retry key.
    return Response.json(
      {
        status: 401,
        code: "SESSION_EXPIRED",
        detail:
          "로그인 시간이 끝났어요. 저장 결과를 확인한 뒤 필요하면 같은 내용으로 다시 시도해 주세요.",
      },
      { status: 401 },
    );
  };
  return {
    actor,
    epoch: () => (closed || waiting || Date.now() >= expires ? null : generation),
    api: createApiClient({ local: true, storeId, baseUrl: "", token: "", fetch: transport }),
    lock,
    resume,
    close() {
      closed = true;
      release?.();
      release = undefined;
    },
  };
}
