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

function setup({ socketPath, drafts, verify, subject = () => "a", now = () => 1000 } = {}) {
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
        return Response.json({ AuthenticationResult: { AccessToken: "example", ExpiresIn: 900 } });
      case "GetUser":
        return Response.json({ UserAttributes: [{ Name: "sub", Value: subject() }] });
      default:
        throw new Error("unexpected request");
    }
  };
  return createSession({ client: "desktop", store, socketPath, drafts, fetch: fake, now });
}

test("인증 전, 비허용 경로, 매장 교차 요청, 로그아웃 뒤에는 Core를 호출하지 않는다", async () => {
  const { handle } = setup();
  assert.equal((await handle(request(orders))).status, 401);
  assert.equal((await handle(finish())).status, 401);
  assert.deepEqual(await (await handle(begin())).json(), { challenge: true });
  assert.equal((await handle(request(orders))).status, 401);
  assert.deepEqual(await (await handle(finish())).json(), { store, expiresAt: 901000, actor: "a" });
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
    status = 200;
    const check = request(orders + "/recover", { items: [] });
    check.headers.set("Idempotency-Key", "repeat-orders");
    const recovered = await handle(check);
    assert.equal(recovered.status, 200);
    assert.equal(recovered.headers.get("Cache-Control"), "no-store");
    assert.deepEqual(seen.at(-1), ["POST", orders + "/recover", "Bearer example", "repeat-orders"]);
    assert.equal((await handle(request(orders + "/recover?key=x", {}))).status, 403);
    status = 503;
    assert.equal((await handle(request(orders))).status, 503);
    status = 200;
    assert.equal((await handle(request(orders))).status, 200);
    status = 401;
    assert.equal((await handle(request(orders))).status, 401);
    status = 200;
    assert.equal((await handle(request(orders))).status, 401);
    assert.equal(seen.length, 8);
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  }
});

test("만료와 재인증 실패는 주문서 주인을 바꾸지 않고 명시적인 로그아웃만 초기화한다", async () => {
  let now = 1000,
    user = "original";
  const { handle } = setup({ now: () => now, subject: () => user });
  const signIn = async () => {
    await handle(begin());
    return (await handle(finish())).status;
  };
  assert.equal(await signIn(), 200);
  now += 900000;
  assert.equal((await handle(request(orders + "/cancel", {}))).status, 401);
  user = "other";
  assert.equal(await signIn(), 403);
  assert.equal(await signIn(), 403);
  user = "original";
  assert.equal(await signIn(), 200);
  await handle(request("/logout", {}));
  user = "other";
  assert.equal(await signIn(), 200);
});

test("잠금 전에 보낸 견적은 재조회할 수 있고 저장 결과는 불확실한 상태로 남는다", async () => {
  const dir = mkdtempSync("/tmp/kino-test-");
  const socketPath = dir + "/api";
  const started = Promise.withResolvers();
  const responses = [];
  const server = createServer((req, res) => {
    req.resume();
    responses.push(res);
    if (responses.length === 2) started.resolve();
  });
  try {
    server.listen(socketPath);
    await once(server, "listening");
    const { handle } = setup({ socketPath });
    await handle(begin());
    await handle(finish());
    const quote = handle(request(orders + "/quote", {}));
    const save = handle(request(orders, {}));
    await started.promise;
    await handle(request("/lock", {}));
    for (const res of responses) res.end("{}");
    assert.equal((await quote).status, 401);
    assert.equal((await save).type, "error");
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  }
});

test("기기 초안은 주문 조회 권한이 확인된 세션에만 열리고 로그아웃·지연 요청을 차단한다", async () => {
  const dir = mkdtempSync("/tmp/kino-test-");
  const socketPath = dir + "/api";
  let status = 200;
  let code;
  const server = createServer((_req, res) => {
    res.writeHead(status);
    res.end(JSON.stringify({ items: [], code }));
  });
  const calls = [];
  const actor = crypto.randomUUID();
  const drafts = (identity, data) => {
    calls.push([identity, data]);
    return [];
  };
  try {
    server.listen(socketPath);
    await once(server, "listening");
    const { handle } = setup({ socketPath, subject: () => actor, drafts });
    const read = () => request("/drafts", { op: "list", store, actor });
    await handle(begin());
    await handle(finish());
    assert.equal((await handle(read())).ok, false);
    await handle(request(orders + "?limit=1"));
    const result = await handle(read());
    assert.equal(result.status, 200);
    assert.equal(result.headers.get("cache-control"), "no-store");
    assert.deepEqual(calls[0][0], { client: "desktop", store, actor });
    assert.equal(
      (await handle(request("/drafts", { op: "list", store, actor: crypto.randomUUID() }))).ok,
      false,
    );
    status = 503;
    await handle(request(orders));
    assert.equal((await handle(read())).status, 200);
    status = 404;
    code = "HTTP_404";
    await handle(request(orders + "/recover", {}));
    assert.equal((await handle(read())).status, 200);
    code = "STORE_NOT_FOUND";
    await handle(request(orders + "/recover", {}));
    assert.equal((await handle(read())).status, 403);
    await handle(begin());
    await handle(finish());
    status = 200;
    await handle(request(orders));
    const delayed = read();
    const gate = Promise.withResolvers();
    delayed.json = () => gate.promise;
    const pending = handle(delayed);
    await handle(request("/logout", {}));
    gate.resolve({ op: "list", store, actor });
    assert.equal((await pending).ok, false);
    assert.equal((await handle(read())).ok, false);
    assert.equal(calls.length, 3);
  } finally {
    server.closeAllConnections();
    await new Promise((resolve) => server.close(resolve));
    rmSync(dir, { recursive: true, force: true });
  }
});
