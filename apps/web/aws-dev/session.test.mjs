import { createServer } from "node:http";
import { once } from "node:events";
import { mkdtempSync, rmSync } from "node:fs";
import { test } from "vitest";
import assert from "node:assert/strict";
import { createSession } from "./session.cjs";
const store = "00000000-0000-0000-0000-000000000001";
const request = (route, data) =>
  new Request("kinoaws://pos" + route, data ? { method: "POST", body: JSON.stringify(data) } : {});
const orders = "/v1/stores/" + store + "/orders";
const begin = () => request("/login", { email: "user@example.invalid", password: "sample" });
const finish = () => request("/verify", { otp: "123456" });

function setup({ socketPath, verify } = {}) {
  const fake = async (_url, req) => {
    switch (req.headers["X-Amz-Target"].split(".").pop()) {
      case "InitiateAuth":
        return Response.json({
          ChallengeName: "SOFTWARE_TOKEN_MFA",
          Session: "challenge",
          ChallengeParameters: {},
        });
      case "RespondToAuthChallenge":
        await verify?.();
        return Response.json({ AuthenticationResult: { AccessToken: "example" } });
      default:
        throw new Error("unexpected request");
    }
  };
  return createSession({ client: "desktop", store, socketPath, fetch: fake });
}

test("인증 전, 비허용 경로, 매장 교차 요청, 로그아웃 뒤에는 Core를 호출하지 않는다", async () => {
  const { handle } = setup();
  assert.equal((await handle(request(orders))).status, 401);
  assert.equal((await handle(finish())).status, 401);
  assert.deepEqual(await (await handle(begin())).json(), { challenge: true });
  assert.equal((await handle(request(orders))).status, 401);
  assert.deepEqual(await (await handle(finish())).json(), { store });
  assert.equal((await handle(request(orders.replace("1/orders", "2/orders")))).status, 404);
  assert.equal((await handle(request(orders + "/cancel", {}))).status, 403);
  assert.equal((await handle(request(orders + "/../customers"))).status, 403);
  assert.equal((await handle(request("/logout", {}))).status, 200);
  assert.equal((await handle(request(orders))).status, 401);
});

test("로그아웃으로 진행 중인 인증이 끝나도 이전 세션이 되살아나지 않는다", async () => {
  const started = Promise.withResolvers();
  const response = Promise.withResolvers();
  const { handle, clear } = setup({
    verify: () => {
      started.resolve();
      return response.promise;
    },
  });
  await handle(begin());
  const pending = handle(finish());
  await started.promise;
  clear();
  response.resolve();
  assert.equal((await pending).status, 401);
  assert.equal((await handle(request(orders))).status, 401);
});

test("Core 소켓에서 메뉴 등록과 주문 재시도 키를 전달하고 401에서만 연결을 종료한다", async () => {
  const dir = mkdtempSync("/tmp/kino-test-");
  const socketPath = dir + "/api";
  const seen = [];
  let status = 201;
  const server = createServer((req, res) => {
    seen.push([req.method, req.url, req.headers.authorization, req.headers["idempotency-key"]]);
    req.resume();
    res.writeHead(status, { "idempotent-replayed": "true" });
    res.end("{}");
  });
  try {
    server.listen(socketPath);
    await once(server, "listening");
    const { handle } = setup({ socketPath });
    await handle(begin());
    await handle(finish());
    const root = "/v1/stores/" + store + "/";
    for (const path of ["menu-groups", "menu-items", "orders", "orders"]) {
      const req = request(root + path, {});
      req.headers.set("Idempotency-Key", "repeat-" + path);
      req.headers.set("Authorization", "ignored");
      const response = await handle(req);
      assert.equal(response.status, 201);
      assert.equal(response.headers.get("Idempotent-Replayed"), "true");
      assert.deepEqual(seen.at(-1), ["POST", root + path, "Bearer example", "repeat-" + path]);
    }
    status = 503;
    assert.equal((await handle(request(orders))).status, 503);
    status = 200;
    assert.equal((await handle(request(orders))).status, 200);
    status = 401;
    assert.equal((await handle(request(orders))).status, 401);
    status = 200;
    assert.equal((await handle(request(orders))).status, 401);
    assert.equal(seen.length, 7);
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  }
});
