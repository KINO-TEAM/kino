import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { roles, origin, output, types } from "./files.mjs";

const routes = new Map();
for (const role of Object.keys(roles)) {
  for (const [name, type] of Object.entries(types)) {
    routes.set("/" + role + "/" + name, { type, body: readFileSync(output(role, name)) });
  }
}
createServer((req, res) => {
  const file = routes.get(req.url);
  if (req.method !== "GET" || req.headers.host !== new URL(origin).host || !file) {
    res.writeHead(404, { "Content-Type": "text/plain" }).end("Not found");
    return;
  }
  res
    .writeHead(200, {
      "Content-Type": file.type,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy":
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src data:; img-src 'self' data:; connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    })
    .end(file.body);
}).listen(Number(new URL(origin).port), "127.0.0.1", () => {
  for (const role of Object.keys(roles)) console.log(origin + "/" + role + "/");
});
