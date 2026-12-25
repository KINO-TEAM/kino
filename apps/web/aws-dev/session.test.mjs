import { test } from "vitest";
import assert from "node:assert/strict";
import { createSession } from "./session.cjs";
const store = "00000000-0000-0000-0000-000000000001";
const request = (route, data) =>
  new Request("kinoaws://pos" + route, data ? { method: "POST", body: JSON.stringify(data) } : {});
const orders = "/v1/stores/" + store + "/orders";
const begin = () => request("/login", { email: "user@example.invalid", password: "sample" });
const finish = () => request("/verify", { otp: "123456" });

function setup() {
  const fake = async (_url, req) => {
    switch (req.headers["X-Amz-Target"].split(".").pop()) {
      case "InitiateAuth":
        return Response.json({
          ChallengeName: "SOFTWARE_TOKEN_MFA",
          Session: "challenge",
          ChallengeParameters: {},
        });
      case "RespondToAuthChallenge":
        return Response.json({ AuthenticationResult: { AccessToken: "example" } });
      default:
        throw new Error("unexpected request");
    }
  };
  return createSession({ client: "desktop", store, fetch: fake });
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
  const { handle, clear } = setup();
  await handle(begin());
  const pending = handle(finish());
  clear();
  assert.equal((await pending).status, 401);
  assert.equal((await handle(request(orders))).status, 401);
});
