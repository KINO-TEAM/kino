const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

function createSession({
  client,
  store,
  socketPath,
  drafts,
  fetch = globalThis.fetch,
  now = Date.now,
}) {
  let auth,
    owner,
    challenge,
    epoch = 0;
  function clear() {
    owner = undefined;
    invalidate();
  }
  function invalidate() {
    epoch++;
    challenge = undefined;
    revoke(auth);
    auth = undefined;
  }
  function revoke(prev) {
    if (prev?.RefreshToken)
      void cognito("RevokeToken", { Token: prev.RefreshToken, ClientId: client }).catch(() => {});
  }
  async function cognito(action, body) {
    const r = await fetch("https://cognito-idp.ap-northeast-2.amazonaws.com/", {
      method: "POST",
      headers: {
        "Content-Type": "application/x-amz-json-1.1",
        "X-Amz-Target": "AWSCognitoIdentityProviderService." + action,
      },
      body: JSON.stringify(body),
      redirect: "error",
      signal: AbortSignal.timeout(10000),
    });
    if (!r.ok) throw Error("Auth unavailable");
    return r.json();
  }
  const json = (status, body = {}) =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json", "cache-control": "no-store" },
    });
  async function login(req, route) {
    const before = epoch;
    const values = await req.json();
    if (before !== epoch) return json(401);
    if (route === "/login") {
      invalidate();
      const attempt = epoch;
      const result = await cognito("InitiateAuth", {
        AuthFlow: "USER_PASSWORD_AUTH",
        ClientId: client,
        AuthParameters: { USERNAME: values.email, PASSWORD: values.password },
      });
      if (epoch !== attempt || result.ChallengeName !== "SOFTWARE_TOKEN_MFA" || !result.Session)
        return json(401);
      challenge = {
        Session: result.Session,
        username:
          result.ChallengeParameters.USER_ID_FOR_SRP ||
          result.ChallengeParameters.USERNAME ||
          values.email,
      };
      return json(200, { challenge: true });
    }
    const step = challenge;
    challenge = undefined;
    if (!step || typeof values.otp !== "string" || !/^\d{6}$/.test(values.otp)) return json(401);
    const attempt = epoch;
    const result = await cognito("RespondToAuthChallenge", {
      ClientId: client,
      Session: step.Session,
      ChallengeName: "SOFTWARE_TOKEN_MFA",
      ChallengeResponses: { USERNAME: step.username, SOFTWARE_TOKEN_MFA_CODE: values.otp },
    });
    const next = result.AuthenticationResult;
    if (!next?.AccessToken) return json(401);
    if (attempt !== epoch) {
      revoke(next);
      return json(401);
    }
    const expiresAt = now() + next.ExpiresIn * 1000;
    try {
      const user = await cognito("GetUser", { AccessToken: next.AccessToken });
      const subject = user.UserAttributes.find((a) => a.Name === "sub")?.Value;
      if (attempt !== epoch || !subject || !Number.isFinite(expiresAt) || expiresAt <= now())
        return json(401);
      // The store is fixed for this window. Never unlock an existing draft by email alone.
      if (owner && owner !== subject) return json(403);
      owner = subject;
      auth = { ...next, expiresAt };
      return json(200, { store, expiresAt, actor: subject });
    } finally {
      if (auth?.AccessToken !== next.AccessToken) revoke(next);
    }
  }
  async function api(req, url) {
    if (auth && now() >= auth.expiresAt) invalidate();
    if (!auth) return json(401);
    const root = "/v1/stores/" + store + "/";
    if (!url.pathname.startsWith(root)) return json(404);
    const op = url.pathname.slice(root.length);
    const write = req.method === "POST";
    if (op === "orders/recover" && url.search) return json(403);
    if (
      write
        ? !/^(menu-items|menu-groups|orders|orders\/(?:quote|recover))$/.test(op)
        : req.method !== "GET" ||
          !/^(menu-groups|(?:menu-items|orders|option-groups)(?:\/[0-9a-f-]{36})?)$/.test(op)
    )
      return json(403);
    const attempt = epoch;
    const headers = { authorization: "Bearer " + auth.AccessToken, accept: "application/json" };
    const body = write ? await req.text() : undefined;
    if (write) {
      headers["content-type"] = "application/json";
      const id = req.headers.get("idempotency-key");
      if (id) headers["idempotency-key"] = id;
    }
    if (attempt !== epoch) return json(401);
    return new Promise((resolve, reject) => {
      const q = http.request(
        {
          socketPath,
          method: req.method,
          headers,
          path: url.pathname + url.search,
          signal: AbortSignal.timeout(14000),
        },
        (r) => {
          const chunks = [];
          r.on("data", (b) => chunks.push(b));
          r.on("error", reject);
          r.on("end", () => {
            if (attempt !== epoch)
              return resolve(write && op !== "orders/quote" ? Response.error() : json(401));
            const bytes = Buffer.concat(chunks);
            const listing = op === "orders" && req.method === "GET";
            let denied = [403, 404].includes(r.statusCode);
            if (op === "orders/recover" && r.statusCode === 404) {
              try {
                denied = JSON.parse(bytes.toString())?.code !== "HTTP_404";
              } catch {
                // Unrecognized denials stay locked.
              }
            }
            if (r.statusCode === 401) invalidate();
            else if ((listing || op === "orders/recover") && denied) auth.canRead = false;
            else if (listing && r.statusCode === 200 && auth.canRead !== false) auth.canRead = true;
            resolve(
              new Response([204, 205, 304].includes(r.statusCode) ? null : bytes, {
                status: r.statusCode,
                headers: {
                  "content-type": "application/json",
                  "cache-control": "no-store",
                  "idempotent-replayed": r.headers["idempotent-replayed"] || "false",
                },
              }),
            );
          });
        },
      );
      q.on("error", reject);
      q.end(body);
    });
  }
  async function handle(req) {
    const url = new URL(req.url);
    if (url.protocol !== "kinoaws:" || url.host !== "pos") return json(403);
    const route = url.pathname;
    if (req.method === "POST" && route === "/lock") {
      invalidate();
      return json(200);
    }
    if (req.method === "POST" && route === "/logout") {
      clear();
      return json(200);
    }
    if (req.method === "POST" && ["/login", "/verify"].includes(route)) {
      try {
        return await login(req, route);
      } catch {
        return json(401);
      }
    }
    if (route === "/drafts" && req.method === "POST" && !url.search && drafts) {
      const attempt = epoch;
      const allowed = () => attempt === epoch && auth?.canRead && now() < auth.expiresAt;
      if (!allowed()) return json(403);
      try {
        const data = await req.json();
        if (!allowed() || data.store !== store || data.actor !== owner) return json(403);
        return json(200, drafts({ client, store, actor: owner }, data));
      } catch {
        return json(409);
      }
    }
    if (route.startsWith("/v1/")) {
      try {
        return await api(req, url);
      } catch {
        return Response.error();
      }
    }
    if (req.method !== "GET") return json(403);
    const file = route === "/" ? "/aws-dev/index.html" : route;
    if (route !== "/" && !/^\/assets\/[\w.-]+\.(css|js|woff2|png|svg)$/.test(file))
      return json(404);
    const type = {
      html: "text/html; charset=utf-8",
      js: "text/javascript",
      css: "text/css",
      woff2: "font/woff2",
      png: "image/png",
      svg: "image/svg+xml",
    }[file.split(".").pop()];
    try {
      const buf = await fs.promises.readFile(path.join(__dirname, "../dist/aws-pos", file));
      return new Response(buf, {
        headers: {
          "content-type": type,
          "Content-Security-Policy":
            "default-src 'none'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        },
      });
    } catch {
      return json(404);
    }
  }
  return { handle, clear };
}
module.exports = { createSession };
